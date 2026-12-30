"""Restart a chapter in the same queue slot and reuse its original images."""
import json
from pathlib import Path

from . import formats
from .exports import LEGACY_PDF, chapter_filename
from .jobs import Queue, encode, media_lock
from .replay import REPLAY_STAGES, _restore_rendered_draft, page_selection
from .safe_unlink import UnsafePath, file_stamp, safe_directory, unlink_verified
from .staged_chapter import original_location
from .workflow import replay_scope, work_directory, workspace_for


def request_restart(queue_path, identifier, step, pages, current, correction=None):
    if step not in REPLAY_STAGES:
        raise ValueError("Dieser Verarbeitungsschritt kann nicht wiederholt werden.")
    with Queue(queue_path) as queue, queue.db:
        queue.db.execute("BEGIN IMMEDIATE")
        job = queue.get(identifier)
        settings = json.loads(job["settings"])
        if queue.archived(identifier):
            raise ValueError("Stelle den Auftrag zuerst aus dem Verlauf wieder her.")
        if settings.get("passthrough") and step in {"ocr", "translate"}:
            raise ValueError("Dieses Kapitel ist bereits auf Deutsch.")
        if not (source := original_location(job, settings)).exists():
            raise ValueError("Die Originalseiten fehlen oder wurden noch nicht heruntergeladen.")
        if settings.get("remote") and not job["fingerprint"] and (
                (plan := queue.workflow(identifier)) is None or plan["stage"] == "download"):
            # Never interrupt an in-flight download or reuse incomplete originals.
            raise ValueError("Warte, bis die Originalseiten vollständig heruntergeladen sind.")
        if (count := len(queue.pages(identifier))) and pages.strip():
            page_selection(pages, count)
        preferences = {"ocr": ("comic_detector", "koharu_detector", "ocr_exhaustive", "ocr_use_gpu", "force_text_at_edge"),
                       "translate": ("chatgpt_model", "ollama_model", "desktop_ollama", "ollama_url", "force_text_at_edge"),
                       "render": ("force_text_at_edge",)}.get(step, ())
        settings["restart_request"] = {"step": step, "pages": pages,
                                       "preferences": {key: current[key] for key in preferences if key in current}}
        if correction is not None:
            if (step != "render" or not pages.isdecimal() or settings.get("passthrough")
                    or job["status"] not in {"completed", "completed_with_warnings", "waiting"}):
                raise ValueError("Nur fertig übersetzte, ruhende Aufträge lassen sich bearbeiten.")
            number = int(pages)
            row = next((r for r in queue.pages(identifier) if r["number"] == number), None)
            from .corrections import revision
            if not row or revision(job, row, queue.drafts(identifier).get(number)) != correction["revision"]:
                raise ValueError("Seitenstand geändert. Bitte die Kapitelkontrolle neu öffnen.")
            settings["restart_request"].update(correction=correction, preferences={})
        # There is only one worker. A running stage sees queued and stops at
        # its next checkpoint; only the next invocation invalidates its data.
        queue.db.execute("UPDATE jobs SET status='queued', settings=?, error=NULL WHERE id=?",
                         (encode(settings), identifier))
    return identifier


def _owned_metadata(directory, job, settings):
    report = directory / "report.json"
    try:
        report_stamp = file_stamp(report)
    except FileNotFoundError:
        # A fresh work directory may not have been exported yet.
        candidates = [directory / name for name in {LEGACY_PDF, chapter_filename(settings, job["source"])}]
        if any(path.exists() or path.is_symlink() for path in candidates):
            raise UnsafePath("PDF ohne passenden Auftragsbericht. Sie wird nicht gelöscht.")
        return []
    value = json.loads(report.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or file_stamp(report) != report_stamp:
        raise UnsafePath("Der PDF-Bericht wurde verändert oder ist ungültig.")
    pdf = value.get("pdf", LEGACY_PDF)
    if not isinstance(pdf, str) or value.get("job_token") != job["token"] or pdf not in {
            LEGACY_PDF, chapter_filename(settings, job["source"])}:
        raise UnsafePath("Der PDF-Bericht lässt sich nicht diesem Auftrag zuordnen.")
    path = directory / pdf
    try:
        stamped = [(path, file_stamp(path))]
    except FileNotFoundError:
        stamped = []
    return stamped + [(report, report_stamp)]


def _clear_generated(root, page_root, numbers, required, rows, job, settings, *, check_only=False):
    # Preflight all paths before deleting anything. Never enumerate or clear
    # the originals, and never delete unrelated downloads or user files.
    metadata = _owned_metadata(root, job, settings)
    safe_directory(page_root)
    targets = []
    for number in required:
        path = page_root / f"{number:04d}.png"
        try:
            stamp = file_stamp(path)
        except FileNotFoundError:
            continue
        if not (rows.get(number) and rows[number]["result"]):
            raise UnsafePath(f"Seitendatei ohne passenden Auftragsstand: {path.name}. Sie wird nicht überschrieben.")
        if number in numbers:
            targets.append((path, stamp))
    if not check_only:
        for path, stamp in targets + metadata:
            unlink_verified(path, stamp)


def prepare_restart(queue, job, settings):
    """Apply a saved request in the worker after the previous run stops."""
    with media_lock(queue.path), queue.db:
        queue.db.execute("BEGIN IMMEDIATE")
        latest = queue.get(job["id"])
        if latest["status"] != "running" or latest["settings"] != job["settings"]:
            return None
        return _prepare(queue, job, settings)


def _prepare(queue, job, settings):
    identifier = job["id"]
    request = settings["restart_request"]
    step = request["step"]
    original = original_location(job, settings)
    output = Path(job["output"])
    work = work_directory(job)
    directory = work / "result"
    published = safe_directory(output)
    if published and safe_directory(directory):
        raise UnsafePath("Ziel- und Arbeitsordner sind beide belegt. Es wurde nichts ersetzt.")
    if published:
        if not _owned_metadata(output, job, settings):
            raise UnsafePath("Der bestehende Kapitelordner hat keinen passenden Auftragsbericht.")
        if not settings.get("remote") and (original == output or output in original.parents):
            raise UnsafePath("Die Originaldatei liegt im Ausgabeordner. Es wurde nichts verschoben.")
    if settings.get("remote"):
        safe_directory(original)
    with formats.chapter_pages(original) as descriptors:
        names = [name for name, _ in descriptors]
    if not names:
        raise ValueError("Das Original enthält keine Seiten.")
    fingerprint = formats.fingerprint(original)
    if job["fingerprint"] and job["fingerprint"] != fingerprint:
        raise ValueError("Die Originalseiten haben sich seit der letzten Verarbeitung verändert.")
    previous_scope = replay_scope(settings)
    required = previous_scope or set(range(1, len(names) + 1))
    selected = (set(page_selection(request["pages"], len(names))) if request["pages"].strip() else set(required))
    if not selected <= required:
        raise ValueError("Diese Seiten gehören nicht zum vorhandenen Kapitelauftrag.")
    rows = {row["number"]: row for row in queue.pages(identifier)}
    drafts = queue.drafts(identifier)
    drafts_to_restore = {}
    keep_pages = settings.get("keep_pages", True)
    page_root = (output if published else directory) / "pages" if keep_pages else work / "pages"
    if step != "ocr":
        for number in sorted(required):
            row = rows.get(number)
            if (not row or not row["analysis"]) and not (settings.get("passthrough") and row and row["result"]):
                raise ValueError(f"Texterkennung fehlt auf Seite {number}. Starte zuerst ab Texterkennung.")
    start = step
    if step in {"render", "export"}:
        for number in sorted(required):
            row = rows[number]
            valid = row["result"] and (page_root / f"{number:04d}.png").is_file()
            if step == "export" and not valid:
                start = "render"
            if valid and not (step == "render" and number in selected):
                continue
            if number in drafts or settings.get("passthrough"):
                continue
            if restored := _restore_rendered_draft(row, settings):
                drafts_to_restore[number] = restored
            else:
                raise ValueError(f"Deutsche Fassung fehlt auf Seite {number}. Starte zuerst ab Übersetzen.")

    if change := request.get("correction"):
        from .corrections import corrected
        number, = selected
        with formats.chapter_pages(original) as descriptors:
            size = descriptors[number-1][1]().size
        drafts_to_restore[number] = corrected(job, rows[number], drafts.get(number), change, size)

    elif step == "render":
        # Explicit "Text ersetzen" uses the current preference again.
        for number in selected:
            if "force_text_at_edge" in drafts.get(number, {}):
                restored = dict(drafts[number])
                restored.pop("force_text_at_edge")
                drafts_to_restore[number] = restored

    discard = selected if step != "export" else ()
    if published:
        _clear_generated(output, page_root, discard, required, rows, job, settings, check_only=True)
    else:
        _clear_generated(directory, page_root, discard, required, rows, job, settings, check_only=True)

    modern = workspace_for(output)
    if work != modern and safe_directory(work):
        # Old test copies may still point at an earlier workspace for their originals.
        shared = any(any(Path(source).is_relative_to(work)
                         for source in json.loads(row["settings"]).get("replay_sources", ()))
                     for row in queue.list())
        if not shared:
            safe_directory(modern.parent)
            modern.parent.mkdir(exist_ok=True)
            safe_directory(modern.parent)
            if safe_directory(modern):
                raise UnsafePath("Alter und neuer Arbeitsordner sind beide belegt.")
            work.rename(modern)
            work, directory = modern, modern / "result"
    if published:
        safe_directory(work)
        work.mkdir(parents=True, exist_ok=True)
        safe_directory(work)
        output.rename(directory)
    safe_directory(directory)
    page_root = (directory if keep_pages else work) / "pages"
    # If old translated pixels were already discarded after publication,
    # other pages are re-rendered from their saved drafts, not re-translated.
    _clear_generated(directory, page_root, discard, required, rows, job, settings)
    if step != "export":
        queue.db.executemany("UPDATE pages SET result=NULL, error=NULL WHERE job=? AND number=?",
                             ((identifier, number) for number in selected))
    if step in {"ocr", "translate"}:
        queue.db.executemany("DELETE FROM translated_pages WHERE job=? AND number=?",
                             ((identifier, number) for number in selected))
    if step == "ocr":
        queue.db.executemany("UPDATE pages SET analysis=NULL WHERE job=? AND number=?",
                             ((identifier, number) for number in selected))
    queue.db.executemany("INSERT OR REPLACE INTO translated_pages VALUES (?,?,?)",
                         ((identifier, number, encode(draft)) for number, draft in drafts_to_restore.items()))
    settings = {**settings, **request["preferences"]}
    settings.pop("restart_request")
    if request.get("correction"):
        settings["local_correction"] = True
    else:
        settings.pop("local_correction", None)
    queue.db.execute("UPDATE jobs SET settings=? WHERE id=?", (encode(settings), identifier))
    queue.db.execute("INSERT OR REPLACE INTO workflow VALUES (?, ?, 'full')", (identifier, start))
    queue.db.execute("DELETE FROM activity WHERE job=?", (identifier,))
    queue.db.execute("DELETE FROM activity_backend WHERE job=?", (identifier,))
    return settings

"""Non-destructive test copies for rerunning processing on individual pages."""

import json
import re
import shutil
from pathlib import Path
from uuid import uuid4

from . import formats
from .chapter import work_directory
from .jobs import Queue
from .staged_chapter import original_location
from .workflow import STAGES


REPLAY_STAGES = ("ocr", "translate", "render", "export")


def page_selection(value, total):
    """Parse 1-based inclusive ranges without expanding inputs outside the chapter."""
    if not value.strip():
        return list(range(1, total + 1))
    result = set()
    for part in value.split(","):
        match = re.fullmatch(r"\s*([0-9]{1,6})(?:\s*[-–]\s*([0-9]{1,6}))?\s*", part)
        if not match:
            raise ValueError("Seiten als Zahlen oder Bereiche eingeben, z. B. 2, 4–6.")
        first, last = int(match[1]), int(match[2] or match[1])
        if not 1 <= first <= last <= total:
            raise ValueError(f"Seiten müssen zwischen 1 und {total} liegen.")
        result.update(range(first, last + 1))
    return sorted(result)


def _paths(job, settings):
    if reference := settings.get("replay_sources"):
        return reference
    if not settings.get("remote"):
        return [str(Path(job["source"]))]
    output = Path(job["output"])
    work = work_directory(job)
    return list(map(str, (output / "Originalseiten", work / "result" / "Originalseiten", work / "original")))


def rendered_directory(job, settings):
    output = Path(job["output"])
    published = output / "pages"
    if output.is_dir():
        return published
    work = work_directory(job)
    return (work / "result" if settings.get("keep_pages", True) else work) / "pages"


def create_test(queue_path, identifier, step, pages, current):
    if step not in REPLAY_STAGES:
        raise ValueError("Dieser Schritt kann nicht als Seitentest wiederholt werden.")
    with Queue(queue_path) as queue:
        job = queue.get(identifier)
        if job["status"] in {"queued", "running"}:
            raise ValueError("Warte, bis das Kapitel fertig ist oder pausiert wurde.")
        existing = json.loads(job["settings"])
        if step in {"ocr", "translate"} and existing.get("passthrough"):
            raise ValueError("Das Kapitel ist bereits auf Deutsch und wird unverändert übernommen.")
        if existing.get("remote") and not job["fingerprint"] and (
                (plan := queue.workflow(identifier)) is None or plan["stage"] == "download"):
            raise ValueError("Lade zuerst die Originalseiten vollständig herunter.")

        source = original_location(job, existing)
        if not source.exists():
            raise ValueError("Originalseiten fehlen. Öffne oder lade zuerst das Originalkapitel.")
        with formats.chapter_pages(source) as descriptors:
            names = [name for name, _ in descriptors]
        if not names:
            raise ValueError("Das Original enthält keine Seiten.")
        selected = page_selection(pages, len(names))
        chosen = set(selected)
        if step == "export" and len(selected) != len(names):
            raise ValueError("PDF-Export umfasst das ganze Kapitel. Für einen Seitentest nutze Text ersetzen.")

        analyses = {row["number"]: row for row in queue.pages(identifier)}
        drafts = queue.drafts(identifier)
        if step in {"translate", "render"} and not existing.get("passthrough"):
            missing = [n for n in selected if not analyses.get(n) or not analyses[n]["analysis"]]
            if missing:
                raise ValueError(f"Texterkennung fehlt ab Seite {missing[0]}. Starte zuerst Texterkennung.")
            if step == "render" and (missing := [n for n in selected if n not in drafts]):
                raise ValueError(f"Gespeicherte Übersetzung fehlt auf Seite {missing[0]}. Starte zuerst Übersetzen.")

        # Inherit settings unrelated to this operation; only a translation test
        # deliberately changes the engine to the user's current saved choice.
        settings = {**existing, "replay_sources": _paths(job, existing),
                    "replay_step": step, "replay_pages": selected,
                    "replay_origin": existing.get("replay_origin", identifier),
                    "auto_steps": list(STAGES)}
        settings.pop("remote", None)
        if step == "translate":
            for key in ("ollama_model", "desktop_ollama", "chatgpt_model", "ollama_url"):
                settings[key] = current[key]
        if step == "ocr":
            # Use current detector choices for the selected pages, not for the retained OCR.
            for key in ("comic_detector", "koharu_detector", "ocr_exhaustive"):
                settings[key] = current.get(key, False)

        output = Path(job["output"])
        original_rendered = rendered_directory(job, existing)
        files = {n: original_rendered / f"{n:04d}.png" for n in range(1, len(names) + 1)}
        keep_result = {n for n, file in files.items() if file.is_file() and analyses.get(n)
                       and analyses[n]["result"] and (n not in chosen or step == "export")}
        if step == "export" and len(keep_result) != len(names):
            raise ValueError("Nicht alle gerenderten Seiten wurden gespeichert. Teste zuerst Text ersetzen.")
        # Validate source identity before reusing prior geometry or text.
        fingerprint = formats.fingerprint(source)
        if job["fingerprint"] and job["fingerprint"] != fingerprint:
            raise ValueError("Die Originalseiten haben sich seit der letzten Verarbeitung verändert.")

        # Reserve a different destination, but do not expose a half-seeded test to a worker.
        root_output = Path(existing.get("replay_base_output", str(output)))
        settings["replay_base_output"] = str(root_output)
        base = root_output.with_name(root_output.name[:65] + " (Test)")
        candidate, sequence = base, 2
        reserved = {row["output"] for row in queue.list()}
        while str(candidate) in reserved or candidate.exists():
            candidate = base.with_name(f"{base.name} {sequence}")
            sequence += 1
        catalog = dict(settings.get("catalog") or {})
        caption = existing.get("replay_caption") or catalog.get("chapter") or root_output.name
        settings["replay_caption"] = caption
        catalog["chapter"] = f"{caption} · Test {sequence - 1}"
        settings["catalog"] = catalog
        token = uuid4().hex
        variation = {"token": token, "output": str(candidate)}
        destination = rendered_directory(variation, settings)
        checkpoints, retained_drafts = [], {}
        try:
            if keep_result:
                destination.mkdir(parents=True, exist_ok=True)
            for n, name in enumerate(names, 1):
                saved = analyses.get(n)
                analysis = saved["analysis"] if saved and not (n in chosen and step == "ocr") else None
                if n in drafts and not (n in chosen and step in {"ocr", "translate"}):
                    retained_drafts[n] = drafts[n]
                if n in keep_result:
                    shutil.copy2(files[n], destination / files[n].name)
                checkpoints.append((n, name, analysis, saved["result"] if n in keep_result else None))
            return queue.add_replay(source, candidate, settings, token, fingerprint, checkpoints, retained_drafts, step)
        except Exception:
            shutil.rmtree(work_directory(variation), ignore_errors=True)
            raise

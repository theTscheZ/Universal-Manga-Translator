"""Read-only inventory and guarded removal of exact application-owned chapter files."""

import json
import re
import sqlite3
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path

from .exports import LEGACY_PDF, chapter_filename
from .jobs import Queue, media_lock, worker_lock
from .providers import MangaDex
from .safe_unlink import UnsafePath, file_stamp, safe_directory, unlink_verified
from .workflow import work_directory


KINDS = ("pdf", "originals", "rendered")
ACTIVE = frozenset({"queued", "running"})
REMOVED_ERROR = "Bibliotheksdateien entfernt. Bei Bedarf neu einreihen."
ORIGINAL_NAME = re.compile(r"[0-9]{4,}\.(?:jpg|jpeg|png|webp|gif)")


@dataclass(frozen=True)
class LibraryMedia:
    token: str
    pdf: Path | None = None
    originals: Path | None = None
    rendered: Path | None = None
    local_source: Path | None = None

    @property
    def has_files(self):
        return bool(self.pdf or self.originals or self.rendered)


@dataclass(frozen=True)
class MediaFile:
    job_id: int
    kind: str
    path: Path
    stamp: tuple

    @property
    def size(self):
        return self.stamp[-3]


@dataclass(frozen=True)
class MediaIssue:
    job_id: int
    kind: str
    path: Path | None
    reason: str


@dataclass(frozen=True)
class DeletionPlan:
    queue: Path
    identifiers: tuple
    tokens: tuple
    kinds: tuple
    files: tuple
    skipped: tuple

    @property
    def file_count(self):
        return len(self.files)

    @property
    def byte_count(self):
        return sum(item.size for item in self.files)


@dataclass(frozen=True)
class DeletionResult:
    deleted: tuple
    skipped: tuple
    failed: tuple


def _app_paths(job, options):
    output = Path(job["output"])
    if (not output.is_absolute() or ".." in output.parts or output == output.parent
            or not re.fullmatch(r"[a-fA-F0-9]{32}", job["token"])):
        raise UnsafePath("Kein eindeutig verwalteter Kapitelordner.")
    work = work_directory(job)
    originals = ((output / "Originalseiten", work / "result" / "Originalseiten", work / "original")
                 if options.get("remote") and not options.get("replay_sources") else ())
    rendered = (output / "pages", work / "result" / "pages", work / "pages")
    return output, work, originals, rendered


def _json_file(path):
    try:
        file_stamp(path)
        with path.open(encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return None


def _pdf(job, options, output):
    if not safe_directory(output):
        return None
    report_path = output / "report.json"
    report = _json_file(report_path)
    if report is None:
        # Legacy unlabelled exports are recognized only for an already published job.
        try:
            report_path.lstat()
        except FileNotFoundError:
            pass
        else:
            raise UnsafePath("PDF-Bericht ist nicht regulär oder konnte nicht gelesen werden.")
        if job["status"] not in {"completed", "completed_with_warnings"}:
            return None
        name = LEGACY_PDF
    elif isinstance(report, dict) and report.get("job_token", job["token"]) == job["token"]:
        name = report.get("pdf", LEGACY_PDF)
        if not isinstance(name, str) or name not in {LEGACY_PDF, chapter_filename(options, job["source"])}:
            raise UnsafePath("Der PDF-Name im Bericht gehört nicht zu diesem Kapitel.")
    else:
        raise UnsafePath("Der PDF-Bericht gehört nicht zu diesem Auftrag.")
    return output / name


def _manifest_names(directory):
    saved = _json_file(directory / ".mangadex-pages.json")
    if (not isinstance(saved, list) or len(saved) != 2 or not isinstance(saved[0], str)
            or not re.fullmatch(r"[a-fA-F0-9]+", saved[0]) or not isinstance(saved[1], list)
            or not all(isinstance(item, str) for item in saved[1])):
        return ()
    try:
        return tuple(path.name for path, _ in MangaDex._page_paths(directory, saved[1]))
    except RuntimeError:
        return ()


def _paths(queue, job, options, kinds, issues=None):
    """Yield only paths backed by a known app directory AND an app media record."""
    try:
        output, _, originals, rendered = _app_paths(job, options)
        if "pdf" in kinds:
            try:
                if pdf := _pdf(job, options, output):
                    yield "pdf", pdf
            except (OSError, UnsafePath) as error:
                if issues is not None:
                    issues.append(MediaIssue(job["id"], "pdf", output, str(error)))
    except UnsafePath as error:
        if issues is not None:
            issues.append(MediaIssue(job["id"], "", None, str(error)))
        return

    pages = None
    for kind, roots in (("originals", originals), ("rendered", rendered)):
        if kind not in kinds:
            continue
        for directory in roots:
            try:
                if not safe_directory(directory):
                    continue
            except (OSError, UnsafePath) as error:
                if issues is not None:
                    issues.append(MediaIssue(job["id"], kind, directory, str(error)))
                continue
            if kind == "originals" and (names := _manifest_names(directory)):
                yield from ((kind, directory / name) for name in names)
                continue
            if pages is None:
                pages = queue.checkpoints(job["id"])
            if kind == "originals":
                names = (row["name"] for row in pages if ORIGINAL_NAME.fullmatch(row["name"]))
            else:
                names = (f"{row['number']:04d}.png" for row in pages if row["result"])
            yield from ((kind, directory / name) for name in names)


def _local_source(job, options):
    if options.get("remote") or options.get("replay_sources"):
        return None
    source = Path(job["source"])
    return source if source.is_absolute() else None


def library_inventory(queue_path):
    """Index locally present app media by queue ID; only one safe sample per kind."""
    with Queue(queue_path) as queue:
        inventory = {}
        for job in queue.list():
            options = json.loads(job["settings"])
            found = {}
            for kind, path in _paths(queue, job, options, KINDS):
                if kind in found:
                    continue
                try:
                    file_stamp(path)
                except (OSError, UnsafePath):
                    continue
                found[kind] = path if kind == "pdf" else path.parent
            media = LibraryMedia(job["token"], **found, local_source=_local_source(job, options))
            if media.has_files:
                inventory[job["id"]] = media
        return inventory


def _with_aliases(path):
    path = Path(path)
    if not path.is_absolute():
        return ()
    try:
        resolved = path.resolve()
    except (OSError, RuntimeError):
        return (path,)
    return (path,) if resolved == path else (path, resolved)


def _protected(rows, selected):
    paths = {}
    selected_originals = set()
    for job, options in rows:
        try:
            output, work, originals, _ = _app_paths(job, options)
        except UnsafePath:
            continue
        if job["id"] in selected:
            selected_originals.update(originals)
        else:
            for path in (output, work):
                for alias in _with_aliases(path):
                    paths[alias] = "Gehört zu einem anderen Auftrag."
    for job, options in rows:
        if source := _local_source(job, options):
            for alias in _with_aliases(source):
                paths[alias] = "Lokale Importquelle bleibt erhalten."
        for source in options.get("replay_sources") or ():
            path = Path(source)
            if job["id"] not in selected or path not in selected_originals:
                for alias in _with_aliases(path):
                    paths[alias] = "Wird als Original einer Testkopie verwendet."
    return paths


def _make_plan(queue, identifiers, kinds, expected_tokens):
    rows = [(job, json.loads(job["settings"])) for job in queue.list()]
    available = {job["id"]: (job, options) for job, options in rows}
    jobs, tokens, skipped = [], [], []
    for identifier in identifiers:
        job, options = available.get(identifier, (None, None))
        if job is None or (expected_tokens is not None and job["token"] != expected_tokens.get(identifier)):
            skipped.append(MediaIssue(identifier, "", None, "Auftrag nicht mehr verfügbar oder geändert."))
            continue
        if job["status"] in ACTIVE:
            skipped.append(MediaIssue(identifier, "", None, "Auftrag ist eingereiht oder läuft. Zuerst pausieren."))
            continue
        tokens.append((identifier, job["token"]))
        jobs.append((job, options))
    protected = _protected(rows, frozenset(job["id"] for job, _ in jobs))
    files = []
    for job, options in jobs:
        if "originals" in kinds and (source := _local_source(job, options)):
            skipped.append(MediaIssue(job["id"], "originals", source, "Lokale Importquelle bleibt erhalten."))
        for kind, path in dict.fromkeys(_paths(queue, job, options, kinds, skipped)):
            try:
                stamp = file_stamp(path)
                reason = next((protected[root] for root in (path, *path.parents) if root in protected), None)
                if reason:
                    skipped.append(MediaIssue(job["id"], kind, path, reason))
                    continue
                files.append(MediaFile(job["id"], kind, path, stamp))
            except FileNotFoundError:
                continue
            except (UnsafePath, OSError) as error:
                skipped.append(MediaIssue(job["id"], kind, path, str(error)))
    return DeletionPlan(queue.path, identifiers, tuple(tokens), kinds, tuple(files), tuple(skipped))


def plan_library_deletion(queue_path, identifiers, *, kinds=KINDS, expected_tokens=None):
    identifiers = tuple(dict.fromkeys(int(identifier) for identifier in identifiers))
    kinds = tuple(dict.fromkeys(kinds))
    if set(kinds) - set(KINDS):
        raise ValueError("Unbekannte Dateikategorie.")
    with Queue(queue_path) as queue:
        return _make_plan(queue, identifiers, kinds, expected_tokens)


def delete_library_files(queue_path, plan):
    if not isinstance(plan, DeletionPlan) or plan.queue != queue_path.resolve():
        raise ValueError("Dieser Löschplan gehört nicht zu dieser Bibliothek.")
    if not plan.files:
        return DeletionResult((), plan.skipped, ())
    deleted, skipped, failed = [], list(plan.skipped), []
    try:
        with ExitStack() as stack:
            try:
                stack.enter_context(worker_lock(queue_path))
                stack.enter_context(media_lock(queue_path))
            except RuntimeError:
                skipped.extend(MediaIssue(item.job_id, item.kind, item.path,
                                          "Ein Kapitel oder eine Testkopie wird gerade verarbeitet. Versuche es danach erneut.")
                               for item in plan.files)
                return DeletionResult((), tuple(skipped), ())
            queue = stack.enter_context(Queue(queue_path))
            stack.enter_context(queue.db)
            queue.db.execute("BEGIN IMMEDIATE")
            fresh = _make_plan(queue, tuple(dict(plan.tokens)), plan.kinds, dict(plan.tokens))
            current = {(item.job_id, item.kind, item.path): item.stamp for item in fresh.files}
            blocked = {(issue.job_id, issue.kind, issue.path): issue.reason for issue in fresh.skipped}
            for item in plan.files:
                key = (item.job_id, item.kind, item.path)
                if current.get(key) != item.stamp:
                    reason = blocked.get(key) or blocked.get((item.job_id, "", None))
                    skipped.append(MediaIssue(*key, reason or "Datei fehlt, wurde geändert oder ist nicht mehr sicher zuordenbar."))
                    continue
                try:
                    unlink_verified(item.path, item.stamp)
                except (UnsafePath, FileNotFoundError) as error:
                    skipped.append(MediaIssue(*key, str(error)))
                except OSError as error:
                    failed.append(MediaIssue(*key, str(error)))
                else:
                    deleted.append(item)
            # Do not silently resume an unfinished task with missing inputs or output checkpoints.
            # Finished records keep their history; effective_status already detects a missing PDF.
            affected = {item.job_id for item in deleted}
            original_dirs = {item.path.parent for item in deleted if item.kind == "originals"}
            if original_dirs:
                selected = set(dict(plan.tokens))
                for job in queue.list():
                    if job["id"] in selected and any(Path(path) in original_dirs for path in
                                                      json.loads(job["settings"]).get("replay_sources", ())):
                        affected.add(job["id"])
            queue.db.executemany("""UPDATE jobs SET status='cancelled', error=?
                WHERE id=? AND status IN ('waiting','paused','failed')""",
                                 ((REMOVED_ERROR, identifier) for identifier in affected))
    except (OSError, sqlite3.Error) as error:
        done = set(deleted)
        failed.extend(MediaIssue(item.job_id, item.kind, item.path, str(error))
                      for item in plan.files if item not in done)
    return DeletionResult(tuple(deleted), tuple(skipped), tuple(failed))

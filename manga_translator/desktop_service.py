"""Bridge desktop actions to the durable chapter queue."""

import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import chatgpt, formats, library_files, models
from .exports import chapter_filename, local_metadata, published_pdf, safe_name
from .jobs import Queue, default_queue, effective_status, job_settings, local_series
from .providers import MangaDex, OCR_LANGUAGES, chapter_number
from .replay import create_test
from .workflow import (STAGES, first_stage, output_reserved, replay_next_stage, replay_scope,
                       work_directory, workspace_for)
from .render import plain_text


STATUSES = {"queued": "Eingereiht", "running": "Läuft", "paused": "Pausiert",
            "waiting": "Wartet auf Schritt", "failed": "Fehlgeschlagen", "cancelled": "Abgebrochen", "completed": "Fertig",
            "completed_with_warnings": "Fertig mit Hinweisen", "missing": "PDF fehlt"}
PHASES = {"download": "Lade Mangaseiten", "ocr": "Texterkennung", "translate": "Übersetzung", "render": "Text ersetzen",
          "import": "Lese Original", "copy": "Übernehme Original",
          "export": "PDF-Export"}
FINISHED = {"completed", "completed_with_warnings"}


def catalog_status(job, status, options):
    """The discovery list reflects active work or actual on-disk chapter files."""
    if not options.get("remote") or (status == "cancelled" and job["error"] == library_files.REMOVED_ERROR):
        return None
    if status in {"queued", "running"} | FINISHED:
        return status
    output = Path(job["output"])
    work = work_directory(job)
    if status != "missing" and published_pdf(output):
        return status
    # A report, database checkpoint, empty folder, or download manifest alone
    # is not a downloaded chapter. Search both staged and legacy layouts.
    for root in (output, work / "result", work):
        for name in ("Originalseiten", "original", "pages"):
            try:
                if any(file.suffix.casefold() in formats.IMAGE_TYPES and file.is_file()
                       for file in (root / name).iterdir()):
                    return status
            except OSError:
                continue
    return None


def text_stage_status(region, rendered, german):
    status = rendered.get("status", region.get("status"))
    if status == "manuell_beibehalten":
        return "Original manuell beibehalten"
    if status == "übersetzt":
        if rendered.get("cleanup") == "rand_erzwungen":
            return "Im Bild eingesetzt · Zeichnung am Rand lokal übermalt"
        if rendered.get("cleanup") == "lokal_uebermalt":
            return "Im Bild eingesetzt · Rand lokal übermalt"
        if "rand_geclippt" in (rendered.get("cleanup") or "").split("+"):
            return "Im Bild eingesetzt · Rand beschnitten"
        return "Im Bild eingesetzt"
    if status == "unverändert":
        return "Original beibehalten · Übersetzung identisch"
    if status == "soundeffekt":
        return "Soundeffekt beibehalten"
    if "[unleserlich]" == german.strip().casefold():
        return "Nicht eingesetzt: Modell konnte den Text nicht lesen"
    reasons = {"kurztext_unsicher": "Verdächtige Änderung eines kurzen Ausrufs",
               "bildbereich_unsicher": "Text und Zeichnung nicht sicher trennbar",
               "text_passt_nicht": "Text passt nicht lesbar in die Region",
               "tinte_am_rand": "Text und Zeichnung am Rand nicht sicher trennbar",
               "keine_tintenmaske": "keine sichere Buchstabenmaske",
               "kein_sicherer_hintergrund": "Hintergrund nicht sicher rekonstruierbar",
               "übersetzung_unplausibel": "Übersetzung nicht plausibel",
               "übersetzung_leer": "keine nutzbare Übersetzung"}
    if status in reasons:
        detail = rendered.get("replacement_warning")
        return f"Nicht eingesetzt: {reasons[status]}" + (f" · {detail}" if detail else "")
    if status == "offen":
        return "Übersetzt · noch nicht im Bild" if german else "Erkannt · noch nicht übersetzt"
    if region.get("reason") in {"Buchstabe am Rand nicht vollständig lokalisierbar",
                                "Nicht alle Textzeilen vollständig lokalisierbar"}:
        return "Original vollständig belassen · sonst bliebe ein Teil des Texts stehen"
    if region.get("position_warning"):
        return "Erkannt · nicht übersetzt: sichere Buchstabenpositionen fehlen"
    return "Nicht übernommen: " + (rendered.get("reason") or region.get("reason") or "Lesung unsicher")


def chapter_range(chapters, first, last):
    left, right = chapter_number(first), chapter_number(last)
    if (first and left is None) or (last and right is None) or (left is not None and right is not None and left > right):
        raise ValueError("Bitte einen gültigen Kapitelbereich eingeben, etwa 1 bis 12.5.")
    return [chapter for chapter in chapters if (number := chapter_number(chapter.number)) is not None
            and (left is None or number >= left) and (right is None or number <= right)]


def selectable(chapter, keep_german):
    return not chapter.external and chapter.pages > 0 and (
        chapter.language in OCR_LANGUAGES or (chapter.language == "de" and keep_german)
    )


def progress_text(activity):
    if not activity:
        return ""
    text = PHASES.get(activity["phase"], activity["phase"])
    if activity["total"] and activity["phase"] != "export":
        text += f" · {activity['done']}/{activity['total']}"
        completed = activity["done"] - activity["baseline"]
        elapsed = max(1, time.time() - activity["since"])
        if completed > 0 and activity["done"] < activity["total"]:
            if elapsed >= 2:
                text += f" · {60 * completed / elapsed:.0f} S./min"
            remaining = round((activity["total"] - activity["done"]) * elapsed / completed)
            if remaining < 86400:
                text += f" · ca. {timedelta(seconds=remaining)}"
    return text


def _python():
    executable = Path(sys.executable)
    if os.name == "nt" and executable.name.lower() == "pythonw.exe":
        return str(executable.with_name("python.exe"))
    return str(executable)


class DesktopService:
    def __init__(self, path=None, provider=None):
        self.queue = Path(path or default_queue()).resolve()
        self.settings_path = self.queue.parent / "desktop.json"
        self.log = self.queue.parent / "last-run.log"
        self.provider = provider or MangaDex()
        self.process = None

    def settings(self):
        defaults = {"library": str(Path.home() / "Manga Translator"), "model": "",
                    "keep_german": True, "preferred_language": "en", "keep_pages": False, "comic_detector": False,
                    "chatgpt_model": chatgpt.DEFAULT_MODEL, "koharu_detector": False,
                    "auto_steps": list(STAGES), "ocr_use_gpu": True, "force_text_at_edge": False}
        if self.settings_path.is_file():
            defaults.update(json.loads(self.settings_path.read_text(encoding="utf-8")))
        return defaults

    def save(self, data):
        model = data["model"].strip()
        data = {**data, "library": str(Path(data["library"]).expanduser().resolve()),
                "model": model if model == chatgpt.LABEL else models.validate_model(model),
                "chatgpt_model": data.get("chatgpt_model", "").strip() or chatgpt.DEFAULT_MODEL}
        enabled = data.get("auto_steps", STAGES)
        data["auto_steps"] = [step for step in STAGES if step in enabled]
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.settings_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.settings_path)
        return data

    def jobs(self):
        with Queue(self.queue) as queue:
            jobs = []
            for row in queue.list():
                options = json.loads(row["settings"])
                status = effective_status(row)
                stage = row["stage"] or first_stage(options)
                if scope := replay_scope(options):
                    pages = queue.checkpoints(row["id"])
                    if status in {"queued", "waiting", "paused", "failed"}:
                        stage = replay_next_stage(queue, row, options, pages)
                    picked = [item for item in pages if item["number"] in scope]
                    progress = {"pages": len(picked), "recognized": sum(bool(item["analysis"]) for item in picked),
                                "rendered": sum(bool(item["result"]) for item in picked),
                                "errors": sum(bool(item["error"]) for item in picked)}
                else:
                    progress = queue.progress(row["id"])
                jobs.append(dict(row, status=status, catalog_status=catalog_status(row, status, options),
                                 options=options, next_stage=stage,
                                 activity=queue.activity(row["id"]), progress=progress))
            return jobs

    def library_inventory(self):
        return library_files.library_inventory(self.queue)

    def plan_library_deletion(self, identifiers, *, kinds=library_files.KINDS, expected_tokens=None):
        return library_files.plan_library_deletion(self.queue, identifiers, kinds=kinds, expected_tokens=expected_tokens)

    def delete_library_files(self, plan):
        return library_files.delete_library_files(self.queue, plan)

    def schedule_stage(self, identifiers, action):
        edge_option = self.settings().get("force_text_at_edge", False) if action in {"render", "next"} else None
        with Queue(self.queue) as queue:
            return queue.schedule_stage(identifiers, action,
                                        force_text_at_edge=edge_option)

    def replay_stage(self, identifier, step, pages):
        return create_test(self.queue, identifier, step, pages, self._options(self.settings(), False))

    def restart_stage(self, identifier, step, pages, correction=None):
        from .restart import request_restart
        return request_restart(self.queue, identifier, step, pages, self._options(self.settings(), False), correction)

    def chapter_text(self, identifier, *, details=False):
        with Queue(self.queue) as queue:
            drafts = queue.drafts(identifier)
            pages = []
            scope = replay_scope(json.loads(queue.get(identifier)["settings"])) if details else None
            for item in queue.pages(identifier):
                number = item["number"]
                if not item["analysis"] or (scope is not None and number not in scope):
                    continue
                draft = drafts.get(number, {})
                from .corrections import effective
                analysis, draft = effective(json.loads(item["analysis"]), draft)
                final = json.loads(item["result"])["regions"] if item["result"] else []
                translations = iter(draft.get("translations", []))
                lines = []
                for index, region in enumerate(analysis["regions"]):
                    german = next(translations, "") if region.get("status") == "offen" else ""
                    original = region.get("original")
                    if not original:
                        continue
                    rendered = final[index] if index < len(final) else {}
                    german = plain_text(rendered.get("formatted_german") or rendered.get("german") or german or "")
                    if details:
                        lines.append((original, german, text_stage_status(region, rendered, german)))
                    else:
                        lines.append((original, german))
                if lines:
                    pages.append((number, item["name"], lines) if details else (item["name"], lines))
            return pages

    def archive_history(self, identifiers, archive):
        with Queue(self.queue) as queue:
            queue.archive_history(identifiers, archive)

    def remove_from_queue(self, identifiers, *, pause_active=False):
        with Queue(self.queue) as queue:
            return queue.remove_from_queue(identifiers, pause_active=pause_active)

    def _options(self, settings, sfx):
        model = settings["model"] or None
        cloud = model == chatgpt.LABEL
        local = None if cloud else model
        return job_settings(translate_sfx=sfx, keep_pages=settings.get("keep_pages", False),
                            auto_steps=settings.get("auto_steps", list(STAGES)),
                            force_text_at_edge=settings.get("force_text_at_edge", False),
                            ocr_exhaustive=settings.get("ocr_exhaustive", False),
                            ocr_use_gpu=settings.get("ocr_use_gpu", True),
                            comic_detector=settings.get("comic_detector", False),
                            koharu_detector=settings.get("koharu_detector", False),
                            ollama_model=local, desktop_ollama=bool(local),
                            chatgpt_model=settings.get("chatgpt_model", chatgpt.DEFAULT_MODEL) if cloud else None)

    local_series = staticmethod(local_series)

    def series_profile(self, series):
        with Queue(self.queue) as queue:
            return queue.series_profile(series)

    def save_series_profile(self, series, profile):
        with Queue(self.queue) as queue:
            queue.save_series_profile(series, profile)

    @staticmethod
    def _output_path(base, reserved):
        path = base
        index = 2
        while (str(path) in reserved or path.exists() or path.is_symlink()
               or workspace_for(path).exists() or workspace_for(path).is_symlink()):
            path = base.with_name(f"{base.name} ({index})")
            index += 1
        return path

    @staticmethod
    def _reserved(rows):
        return {row["output"] for row in rows if output_reserved(row)}

    def add_local(self, path, title, source, sfx, number="", chapter_title=None, *, right_to_left=True):
        path = Path(path).resolve(strict=True)
        inferred_number, inferred_title = local_metadata(path.stem)
        number = number.strip().replace(",", ".") or inferred_number
        order = chapter_number(number)
        if number and order is None:
            raise ValueError("Bitte eine Kapitelnummer wie 12 oder 12.5 eingeben.")
        chapter_title = inferred_title if chapter_title is None else chapter_title.strip()
        preferences = self.settings()
        library = Path(preferences["library"]) / "Lokale Kapitel" / safe_name(title, 44)
        settings = self._options(preferences, sfx)
        series = self.local_series(title)
        caption = f"Kapitel {number}" if number else path.stem
        if number and chapter_title:
            caption += f" · {chapter_title}"
        settings.update(source=source, direction="rtl" if right_to_left else "ltr",
                        series=series if order is not None else None,
                        chapter=float(order) if order is not None else None,
                        catalog={"manga": title, "chapter": caption, "chapter_number": number,
                                 "chapter_title": chapter_title, "language": source, "provider": "local"})
        with Queue(self.queue) as queue:
            settings.update(queue.series_profile(series))
            name = Path(chapter_filename(settings, path)).stem
            output = self._output_path(library / name, self._reserved(queue.list()))
            return queue.add(path, output, settings)

    def add_online(self, manga, chapters, sfx, retranslate=False, download_only=False, *, fresh=False):
        preferences = self.settings()
        options = self._options(preferences, sfx)
        library = Path(preferences["library"])
        ids, skipped = [], []
        with Queue(self.queue) as queue:
            jobs = queue.list()
            reserved = self._reserved(jobs)
            known = {}
            for job in jobs:
                options_for_job = json.loads(job["settings"])
                key = (options_for_job.get("remote") or {}).get("chapter")
                if key and (status := catalog_status(job, effective_status(job), options_for_job)):
                    known.setdefault(key, set()).add(status)
            profile = queue.series_profile(manga.id)
            for chapter in chapters:
                previous = known.get(chapter.id, set())
                busy = (previous & {"queued", "running"} if fresh else
                        previous - FINISHED - {"missing", "cancelled"})
                if (not selectable(chapter, preferences["keep_german"]) or busy
                        or (previous & FINISHED and not (retranslate or fresh))):
                    skipped.append(chapter.label)
                    continue
                volume = f"Band {safe_name(chapter.volume, 20)}" if chapter.volume else "Ohne Band"
                name = safe_name(chapter.label.replace(" · ", " – ", 1), 65)
                base = library / safe_name(manga.title, 44) / volume / name
                output = self._output_path(base, reserved)
                number = chapter_number(chapter.number)
                passthrough = chapter.language == "de"
                settings = {**options, **profile, "source": OCR_LANGUAGES.get(chapter.language, "auto"),
                            "series": manga.id if number is not None else None,
                            "chapter": float(number) if number is not None else None,
                            "passthrough": passthrough, "remote": {"provider": self.provider.id, "chapter": chapter.id},
                            "catalog": {"provider": self.provider.id, "manga": manga.title, "manga_id": manga.id,
                                        "chapter": chapter.label, "chapter_id": chapter.id, "chapter_number": chapter.number,
                                        "volume": chapter.volume, "chapter_title": chapter.title,
                                        "language": chapter.language, "cover": manga.cover}}
                identifier = queue.add(f"https://mangadex.org/chapter/{chapter.id}", output, settings,
                                       stage_mode="manual" if download_only else "full" if fresh else None)
                ids.append(identifier)
                reserved.add(str(output))
                known.setdefault(chapter.id, set()).add("queued")
        return ids, skipped

    def change(self, job, action):
        with Queue(self.queue) as queue:
            return queue.change_selection(action, job)

    def queue_paused(self):
        with Queue(self.queue) as queue:
            return queue.queue_paused()

    def queue_pause_reason(self):
        with Queue(self.queue) as queue:
            return queue.queue_pause_reason()

    def set_queue_paused(self, paused):
        with Queue(self.queue) as queue:
            queue.set_queue_paused(paused)

    def start_queue(self, job=None):
        if self.process is not None and self.process.poll() is None:
            return False
        with Queue(self.queue) as queue:
            if queue.queue_paused():
                return False
            if job is not None and queue.next(job) is None:
                return False
        self.queue.parent.mkdir(parents=True, exist_ok=True)
        environment = {**os.environ, "PYTHONUTF8": "1"}
        arguments = [_python(), "-m", "manga_translator", "queue", "--queue-file", str(self.queue), "run"]
        if job is not None:
            arguments.append(str(job))
        with self.log.open("ab") as output:
            self.process = subprocess.Popen(
                arguments, cwd=Path(__file__).resolve().parents[1], env=environment,
                stdin=subprocess.DEVNULL, stdout=output, stderr=output,
                creationflags=models.NO_WINDOW, start_new_session=os.name != "nt",
            )
        return True

    def _cloud(self):
        from .cloud_library import CloudLibrary
        return CloudLibrary(self.queue)

    def cloud_settings(self):
        return self._cloud().settings()

    def save_cloud_settings(self, values, password, app_key):
        return self._cloud().save(values, password, app_key)

    def set_cloud_auto(self, enabled):
        return self._cloud().set_auto(enabled)

    def upload_cloud(self, ids):
        uploaded, already, failed = self._cloud().upload(ids)
        return len(uploaded), len(already), failed

    def cloud_statuses(self, jobs):
        return self._cloud().statuses(jobs)

    def cover(self, manga):
        folder = self.queue.parent / "covers"
        if not manga.cover:
            return None
        key = hashlib.sha256(f"{manga.id}:{manga.cover}".encode()).hexdigest()
        file = folder / f"{key}.jpg"
        if file.is_file():
            return file.read_bytes()
        body = self.provider.cover(manga)
        if body:
            folder.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=folder, delete=False) as temporary:
                temporary.write(body)
            Path(temporary.name).replace(file)
        return body

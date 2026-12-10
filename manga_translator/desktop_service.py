"""Bridge desktop actions to the durable chapter queue."""

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from . import models
from .jobs import Queue, default_queue, job_settings
from .providers import MangaDex, OCR_LANGUAGES, chapter_number


STATUSES = {"queued": "Eingereiht", "running": "Läuft", "paused": "Pausiert",
            "failed": "Fehlgeschlagen", "cancelled": "Abgebrochen", "completed": "Fertig",
            "completed_with_warnings": "Fertig mit Hinweisen"}
PHASES = {"download": "Lade Mangaseiten", "ocr": "Texterkennung", "render": "Übersetzung und Satz",
          "import": "Lese Original", "copy": "Übernehme Original",
          "export": "PDF-Export"}
FINISHED = {"completed", "completed_with_warnings"}


def safe_name(label, limit=58):
    label = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", label).strip(" .")
    return label[:limit].rstrip(" .") or "Manga"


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
                    "keep_german": True, "preferred_language": "en"}
        if self.settings_path.is_file():
            defaults.update(json.loads(self.settings_path.read_text(encoding="utf-8")))
        return defaults

    def save(self, data):
        data = {**data, "library": str(Path(data["library"]).expanduser().resolve()),
                "model": models.validate_model(data["model"].strip())}
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.settings_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.settings_path)
        return data

    def jobs(self):
        with Queue(self.queue) as queue:
            return [dict(row, options=json.loads(row["settings"]), activity=queue.activity(row["id"]),
                         progress=queue.progress(row["id"])) for row in queue.list()]

    def _options(self, settings, sfx):
        model = settings["model"] or None
        return job_settings(translate_sfx=sfx, ollama_model=model, desktop_ollama=bool(model))

    def add_local(self, path, title, source, sfx):
        path = Path(path).resolve(strict=True)
        preferences = self.settings()
        output = Path(preferences["library"]) / "Lokale Kapitel" / f"{safe_name(title)}-{uuid4().hex[:6]}"
        settings = self._options(preferences, sfx)
        settings.update(source=source, catalog={"manga": title, "chapter": path.stem, "language": source,
                                                "provider": "local"})
        with Queue(self.queue) as queue:
            return queue.add(path, output, settings)

    def add_online(self, manga, chapters, sfx):
        preferences = self.settings()
        options = self._options(preferences, sfx)
        library = Path(preferences["library"])
        ids, skipped = [], []
        with Queue(self.queue) as queue:
            reserved = {job["output"] for job in queue.list()}
            for chapter in chapters:
                if not selectable(chapter, preferences["keep_german"]):
                    skipped.append(chapter.label)
                    continue
                volume = f"Band {safe_name(chapter.volume, 20)}" if chapter.volume else "Ohne Band"
                name = f"{safe_name(chapter.label, 48)} [{safe_name(chapter.language)}]-{chapter.id[:12]}"
                output = library / f"{safe_name(manga.title, 48)}-{manga.id[:12]}" / volume / name
                if str(output) in reserved or output.exists():
                    skipped.append(chapter.label)
                    continue
                number = chapter_number(chapter.number)
                passthrough = chapter.language == "de"
                settings = {**options, "source": OCR_LANGUAGES.get(chapter.language, "auto"),
                            "series": manga.id if number is not None else None,
                            "chapter": float(number) if number is not None else None,
                            "passthrough": passthrough, "remote": {"provider": self.provider.id, "chapter": chapter.id},
                            "catalog": {"provider": self.provider.id, "manga": manga.title, "manga_id": manga.id,
                                        "chapter": chapter.label, "chapter_id": chapter.id, "chapter_number": chapter.number,
                                        "volume": chapter.volume,
                                        "language": chapter.language, "cover": manga.cover}}
                ids.append(queue.add(f"https://mangadex.org/chapter/{chapter.id}", output, settings))
                reserved.add(str(output))
        return ids, skipped

    def change(self, job, action):
        status, allowed = {
            "pause": ("paused", ("running", "queued")),
            "resume": ("queued", ("paused", "failed")),
            "cancel": ("cancelled", ("queued", "running", "paused", "failed")),
        }[action]
        with Queue(self.queue) as queue:
            if not queue.move(job, status, allowed):
                raise ValueError("Der Auftragsstatus hat sich bereits geändert.")
        return status

    def start_queue(self):
        if self.process is not None and self.process.poll() is None:
            return
        self.queue.parent.mkdir(parents=True, exist_ok=True)
        environment = {**os.environ, "PYTHONUTF8": "1"}
        with self.log.open("ab") as output:
            self.process = subprocess.Popen(
                [_python(), "-m", "manga_translator", "queue", "--queue-file", str(self.queue), "run"],
                cwd=Path(__file__).resolve().parents[1], env=environment,
                stdin=subprocess.DEVNULL, stdout=output, stderr=output,
                creationflags=models.NO_WINDOW, start_new_session=os.name != "nt",
            )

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
            temporary = folder / f"{key}.{uuid4().hex}.tmp"
            temporary.write_bytes(body)
            temporary.replace(file)
        return body

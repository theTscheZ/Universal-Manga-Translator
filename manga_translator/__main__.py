"""Command line entry point for chapter translation and queue control."""

import argparse
import json
import shutil
import sqlite3
import sys
from pathlib import Path

from . import baberu, detector, koharu, ocr, ocr_runtime, render
from .chapter import PROCESS_ERRORS, process
from .chatgpt import DEFAULT_MODEL, sign_in
from .context import read_entries
from .jobs import Queue, default_queue, effective_status, job_settings, worker_lock
from .wiki import wiki_command


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / ".assets"


def _preflight(settings, step=None):
    tool_paths = {}
    tool_file = ASSETS / "windows-tools.json"
    if sys.platform == "win32" and tool_file.is_file():
        tool_paths = json.loads(tool_file.read_text(encoding="utf-8"))
    profiles = ocr.OCR_PROFILES if settings["source"] == "auto" else [settings["source"]]
    tesseract = node = None
    if step in (None, "ocr"):
        tesseract = (shutil.which(settings["tesseract"]) if settings["tesseract"] else
                     shutil.which(tool_paths.get("tesseract") or "tesseract") or shutil.which("tesseract"))
        if not tesseract:
            raise ValueError("Tesseract fehlt. Siehe README.md.")
        if settings["source"] != "auto" and settings["source"] not in baberu.LANGUAGES:
            raise ValueError("Baberu liest Englisch, Japanisch und Chinesisch; diese Sprache wird nicht unterstützt.")
        for language in profiles:
            for profile in ocr.OCR_PROFILES[language]:
                variants = [profile] if language == "en" else [profile, profile + "_vert"]
                for variant in variants:
                    if not (ASSETS / "tessdata" / f"{variant}.traineddata").is_file():
                        raise ValueError(f"OCR-Profil fehlt: {variant}. Bitte das Setup ausführen.")
        if not baberu.ready(ASSETS):
            raise ValueError("Baberu fehlt. In der App Baberu einrichten oder manga_translator baberu-install ausführen.")
        if settings.get("koharu_detector"):
            koharu.require(ASSETS)
        elif settings.get("comic_detector") and not detector.model_path(ASSETS).is_file():
            raise ValueError("Comic-Textdetektor fehlt. In der App unter Einstellungen einrichten.")
    bergamot = not (settings.get("chatgpt_model") or settings["ollama_model"])
    if step in (None, "translate") and bergamot:
        node = (shutil.which(settings["node"]) if settings["node"] else
                shutil.which(tool_paths.get("node") or "node") or shutil.which("node"))
        if not node:
            raise ValueError("Für Bergamot fehlt Node.js. Siehe README.md.")
        for language in {*settings.get("detected_languages", profiles), "en"}:
            pair = "en-de" if language == "en" else f"{language}-en"
            model = ROOT / "node_modules" / "@langle" / f"mt-{pair}" / "manifest.json"
            if not model.is_file():
                raise ValueError("Übersetzungsmodelle fehlen. Bitte das Setup aus der README ausführen.")
        for name in ("runtime.js", "runtime.wasm"):
            if not (ASSETS / "bergamot" / name).is_file():
                raise ValueError(f"Bergamot-Datei fehlt: {name}. Bitte das Setup ausführen.")
    if step in (None, "render"):
        custom = render.font_directory(settings.get("font_directory"))
        if not custom:
            for style in ("Regular", "Bold", "Italic", "BoldItalic"):
                if not (ASSETS / "fonts" / f"ComicNeue-{style}.ttf").is_file():
                    raise ValueError("Comic-Neue-Schriften fehlen. Bitte das Setup ausführen.")
    return tesseract, node


def _chapter_arguments(parser):
    parser.add_argument("input", type=Path, help="Bild, Bilderordner, CBZ, ZIP oder PDF")
    parser.add_argument("--output", "-o", type=Path, required=True, help="Ausgabeverzeichnis")
    parser.add_argument("--source", choices=("auto", *ocr.OCR_PROFILES), default="auto")
    parser.add_argument("--direction", choices=("rtl", "ltr"), default="rtl")
    detectors = parser.add_mutually_exclusive_group()
    detectors.add_argument("--comic-detector", action="store_true", help="Zusätzlichen Comic-Textdetektor einsetzen")
    detectors.add_argument("--koharu-detector", action="store_true", help="Koharu Layout HighRes statt Comic-Textdetektor einsetzen")
    parser.add_argument("--no-ocr-gpu", dest="ocr_use_gpu", action="store_false", help="Koharu und Baberu auf der CPU ausführen")
    parser.add_argument("--keep-pages", action="store_true", help="Einzelne PNG-Seiten zusätzlich zum PDF behalten")
    parser.add_argument("--ocr-exhaustive", action="store_true", help="Auch klare Baberu-Lesungen erneut prüfen")
    parser.add_argument("--translate-sfx", action="store_true", help="Sichere Soundeffekte mitübersetzen")
    parser.add_argument("--series", help="Serienname für das kapitelspezifische Übersetzungsgedächtnis")
    parser.add_argument("--chapter", type=int, help="Kapitelnummer für Spoilergrenze und Übersetzungsgedächtnis")
    parser.add_argument("--glossary", type=Path, help="JSON-Glossar")
    parser.add_argument("--context", type=Path, help="JSON-Kontext mit Kapitelgrenzen")
    parser.add_argument("--font-directory", type=Path, help="Ordner mit den vier TTF-Schnitten der Originalschrift")
    engines = parser.add_mutually_exclusive_group()
    engines.add_argument("--chatgpt", dest="chatgpt_model", nargs="?", const=DEFAULT_MODEL,
                         help="ChatGPT über Codex mit enthaltenem Kontingent verwenden")
    engines.add_argument("--ollama-model", help="Bereits installiertes lokales Ollama-Modell mit Kapitelkontext")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--tesseract", help="Tesseract-Programm oder Pfad")
    parser.add_argument("--node", help="Node.js-Programm oder Pfad")


def _add(queue, args, reuse=False):
    if (args.series or args.context) and args.chapter is None:
        raise ValueError("--series und --context benötigen --chapter.")
    if args.context and not (args.ollama_model or args.chatgpt_model):
        raise ValueError("--context benötigt --ollama-model oder --chatgpt.")
    if args.chapter is not None and args.chapter < 0:
        raise ValueError("Die Kapitelnummer muss mindestens 0 sein.")
    settings = job_settings(**{key: getattr(args, key) for key in ("source", "direction", "translate_sfx", "keep_pages", "ocr_exhaustive", "comic_detector", "series",
                                                                   "chapter", "ollama_model", "chatgpt_model", "ollama_url", "tesseract", "node")})
    settings.update(koharu_detector=args.koharu_detector, ocr_use_gpu=args.ocr_use_gpu)
    settings.update(glossary=read_entries(args.glossary, ("source", "target"), "Glossar"),
                    context=read_entries(args.context, ("text",), "Kontext"),
                    font_directory=render.font_directory(args.font_directory))
    return queue.add(args.input.resolve(strict=True), args.output.resolve(), settings, reuse=reuse)


def _run(queue, job):
    process(queue, job, _preflight, ASSETS, ROOT / "scripts" / "translate.cjs")


def _queue_command(argv):
    parser = argparse.ArgumentParser(prog="manga_translator queue", description="Kapitelaufträge verwalten.")
    parser.add_argument("--queue-file", type=Path, default=default_queue())
    commands = parser.add_subparsers(dest="command", required=True)
    _chapter_arguments(commands.add_parser("add", help="Kapitel einreihen"))
    commands.add_parser("list", help="Aufträge und Status anzeigen")
    run = commands.add_parser("run", help="Warteschlange oder einzelnen Auftrag abarbeiten")
    run.add_argument("job", nargs="?", type=int)
    for action, description in (("pause", "Auftrag pausieren"), ("resume", "Offene Seiten wieder einreihen"),
                                ("cancel", "Auftrag abbrechen")):
        commands.add_parser(action, help=description).add_argument("job", type=int)
    args = parser.parse_args(argv)
    with Queue(args.queue_file) as queue:
        if args.command == "add":
            print(f"Eingereiht: Auftrag {_add(queue, args)}")
        elif args.command == "list":
            for job in queue.list():
                print(f"{job['id']:>4} · {effective_status(job)} · {job['source']} → {job['output']}")
                progress = queue.progress(job["id"])
                if progress["pages"]:
                    print(f"       OCR {progress['recognized']}/{progress['pages']} · "
                          f"Seiten {progress['rendered']}/{progress['pages']} · Fehler {progress['errors']}")
                if job["error"]:
                    print(f"       {job['error']}")
        elif args.command == "run":
            failed = False
            with worker_lock(queue.path):
                while job := queue.next(args.job):
                    try:
                        _run(queue, job)
                    except PROCESS_ERRORS as error:
                        failed = True
                        print(f"Auftrag {job['id']} · {error}", file=sys.stderr)
                    if args.job is not None:
                        break
            return int(failed)
        else:
            status, allowed = {
                "pause": ("paused", ("running", "queued")),
                "resume": ("queued", ("paused", "failed")),
                "cancel": ("cancelled", ("queued", "running", "paused", "failed", "waiting")),
            }[args.command]
            if not queue.move(args.job, status, allowed):
                raise ValueError(f"Auftrag {args.job} ist {queue.get(args.job)['status']}.")
            print(f"Auftrag {args.job} · {status}")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Lokale Mangakapitel nach Deutsch übersetzen.",
                                     epilog="Weitere Aufträge verwalten mit: manga_translator queue --help")
    try:
        if sys.argv[1:2] == ["queue"]:
            return _queue_command(sys.argv[2:])
        if sys.argv[1:2] == ["wiki"]:
            return wiki_command(sys.argv[2:])
        if sys.argv[1:] == ["ocr-gpu-install"]:
            ocr_runtime.install(print)
            print("NVIDIA-Laufzeit eingerichtet. Starte die App neu.")
            return 0
        if sys.argv[1:] == ["baberu-install"]:
            baberu.install(ASSETS, print)
            print("Baberu ist eingerichtet.")
            return 0
        if sys.argv[1:] == ["chatgpt-login"]:
            sign_in()
            print("Mit ChatGPT verbunden.")
            return 0
        _chapter_arguments(parser)
        parser.add_argument("--queue-file", type=Path, default=default_queue())
        args = parser.parse_args()
        with Queue(args.queue_file) as queue, worker_lock(queue.path):
            job_id = _add(queue, args, reuse=True)
            queue.move(job_id, "queued", ("paused", "failed"))
            _run(queue, queue.get(job_id))
        return 0
    except KeyboardInterrupt:
        parser.exit(130, "Unterbrochen. Fertige Seiten wurden zur Wiederaufnahme gespeichert.\n")
    except (*PROCESS_ERRORS, sqlite3.Error) as error:
        parser.exit(1, f"Fehler: {error}\n")


if __name__ == "__main__":
    sys.exit(main())

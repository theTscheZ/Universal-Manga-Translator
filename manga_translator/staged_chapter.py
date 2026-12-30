"""Resumable download, OCR, translation, typesetting and export."""

import json
import sys
from contextlib import nullcontext
from pathlib import Path
from time import perf_counter

from . import formats, ocr_language, page
from .chatgpt import CodexTimeout
from .chapter import (PROCESS_ERRORS, _active, _draft_page, _engine, _recognize_pages, _report,
                      _retry, _typeset_page, _write_json, work_directory)
from .context import ChapterContext, ContextualTranslator, InvalidPageBatch
from .exports import chapter_filename, published_pdf
from .pdf_upload import compact_export
from .providers import PROVIDERS
from .workflow import STAGES, STAGE_LABELS, cleanup_workspace, first_stage, next_stage, replay_next_stage, replay_scope


BATCH_SIZES = (5, 4, 3, 2, 1)
MAX_BATCH_BUBBLES = 48
MAX_BATCH_SOURCE_CHARS = 5200


def original_location(job, settings):
    if sources := settings.get("replay_sources"):
        return next((Path(source) for source in sources if Path(source).exists()), Path(sources[0]))
    if not settings.get("remote"):
        return Path(job["source"])
    exported = Path(job["output"]) / "Originalseiten"
    if exported.is_dir():
        return exported
    work = work_directory(job)
    current = work / "result" / "Originalseiten"
    return current if current.is_dir() else work / "original"


def _download(queue, job, settings, source, stage_directory):
    remote = settings["remote"]
    provider = PROVIDERS.get(remote["provider"])
    if not provider:
        raise ValueError("Unbekannter Manga-Anbieter.")
    identifier = job["id"]
    queue.update_activity(identifier, "download", 0, 0)
    try:
        finished = provider().download(remote["chapter"], source,
                                       lambda n, total, name: queue.update_activity(
                                           identifier, "download", n, total, name),
                                       lambda: _active(queue, identifier))
    except (KeyError, TypeError) as error:
        raise RuntimeError("Der Anbieter lieferte eine ungültige Seitenliste.") from error
    if finished and _active(queue, identifier):
        # Keep the originals in the final chapter folder after publication.
        destination = stage_directory / "Originalseiten"
        if source != destination:
            source.rename(destination)
        return True
    return False


def _analyses(queue, identifier, settings, numbers=None):
    analyses = {}
    plausibility = ocr_language.Plausibility()
    for item in queue.pages(identifier):
        required = numbers is None or item["number"] in numbers
        if not item["analysis"]:
            if required:
                raise ValueError("Die Texterkennung fehlt. Führe zuerst die Texterkennung aus.")
            continue
        analysis = json.loads(item["analysis"])
        if not settings.get("passthrough") and analysis.get("reader") != "baberu" and not item["result"]:
            if required:
                raise ValueError("Die gespeicherte Texterkennung ist veraltet.")
            continue
        if any(record.get("ocr_review_required") for record in analysis["regions"]):
            if not required:
                continue
            if not _active(queue, identifier):
                return analyses
            page.finish_ocr_review(analysis, plausibility)
            queue.store_analysis(identifier, item["number"], analysis)
        analyses[item["number"]] = analysis
    return analyses


def _page_batches(items, analyses, pending):
    """Plan small, consecutive groups without crossing cached or unselected pages."""
    batches = {}
    run = []

    def finish_run():
        # Fewest requests first. Break ties by avoiding singles, then pairs,
        # then balancing the remaining sizes (e.g. 3+3 instead of 5+1).
        length = len(run)
        scores = [(0, 0, 0, 0)] * (length + 1)
        widths = [1] * length
        for start in range(length - 1, -1, -1):
            best = None
            for width in BATCH_SIZES:
                stop = start + width
                if stop > length:
                    continue
                group = run[start:stop]
                if (sum(entry[2] for entry in group) > MAX_BATCH_BUBBLES
                        or sum(entry[3] for entry in group) > MAX_BATCH_SOURCE_CHARS):
                    continue
                requests, singles, pairs, imbalance = scores[stop]
                candidate = (requests + 1, singles + (width == 1), pairs + (width == 2),
                             imbalance + width * width)
                if best is None or candidate < best:
                    best, widths[start] = candidate, width
            scores[start] = best
        start = 0
        while start < length:
            width = widths[start]
            if width > 1:
                numbers = tuple(entry[0] for entry in run[start:start + width])
                batches[numbers[0]] = numbers
            start += width
        run.clear()

    for item in items:
        number = item["number"]
        analysis = analyses.get(number) if pending(item) else None
        records = [r for r in analysis["regions"] if r["status"] == "offen"] if analysis else []
        size = sum(len(r["original"]) for r in records)
        eligible = 0 < len(records) <= 24 and size <= MAX_BATCH_SOURCE_CHARS
        if run and (not eligible or (number - 1, analysis["language"]) != run[-1][:2]):
            finish_run()
        if eligible:
            run.append((number, analysis["language"], len(records), size))
    if run:
        finish_run()
    return batches


def _request_batch(context, translator, numbers):
    started = perf_counter()

    def request():
        try:
            return context.translate_pages(translator, numbers)
        except InvalidPageBatch as error:
            # Invalid IDs are not a transient service error: use the existing page path.
            print(f"Seiten {numbers[0]}–{numbers[-1]} · {error} Übersetze einzeln.", file=sys.stderr)
            return {}

    translated = _retry(request, getattr(translator, "reset", None))
    elapsed = (perf_counter() - started) / len(numbers)
    return {number: (*result, elapsed) for number, result in translated.items()}


def _translate(queue, identifier, descriptors, settings, preflight, assets, worker_script, page_directory, numbers=None):
    analyses = _analyses(queue, identifier, settings, numbers)
    if not _active(queue, identifier):
        return
    drafts = queue.drafts(identifier)
    items = queue.pages(identifier)
    def rendered(item):
        return item["result"] and (page_directory / f"{item['number']:04d}.png").is_file()
    def saved(item):
        return item["number"] in drafts or rendered(item)
    target = lambda item: numbers is None or item["number"] in numbers
    total = sum(target(item) for item in items)
    done = sum(bool(saved(item)) for item in items if target(item))
    queue.update_activity(identifier, "translate", done, total)
    if done == total:
        return
    needs_model = any(target(item) and not saved(item) and any(region["status"] == "offen"
                      for region in analyses[item["number"]]["regions"]) for item in items)
    node = preflight(dict(settings, detected_languages={analyses[item["number"]]["language"] for item in items if target(item)}),
                     "translate")[1] if needs_model else None
    engine = _engine(settings, node, worker_script) if needs_model else nullcontext(None)
    series, chapter = settings["series"], settings["chapter"]
    context = ChapterContext(analyses, settings, queue.memories(series, chapter), queue.glossary(series, chapter))
    with engine as translator:
        batches = (_page_batches(items, analyses, lambda item: target(item) and not saved(item))
                   if settings.get("chatgpt_model") and isinstance(translator, ContextualTranslator)
                   and not settings.get("passthrough") else {})
        prepared = {}
        for item, (_, load) in zip(items, descriptors, strict=True):
            if not _active(queue, identifier):
                return
            if not target(item):
                continue
            number = item["number"]
            analysis = analyses[number]
            if rendered(item):
                context.learn(json.loads(item["result"]))
                continue
            draft = drafts.get(number)
            if draft is None:
                if number in batches:
                    prepared = _request_batch(context, translator, batches[number])
                    if not _active(queue, identifier):
                        return
                raw = prepared.pop(number, None)
                if raw is None:
                    draft = _retry(lambda: _draft_page(load, analysis, context, translator, number, settings, assets),
                                   getattr(translator, "reset", None))
                else:
                    draft = _retry(lambda: _draft_page(load, analysis, context, translator, number, settings, assets,
                                                       prepared=raw), getattr(translator, "reset", None))
                queue.store_draft(identifier, number, draft)
                done += 1
                queue.update_activity(identifier, "translate", done, total, item["name"])
            context.learn({"language": analysis["language"], "regions": draft["learned"]})


def _render(queue, identifier, descriptors, settings, assets, page_directory, numbers=None):
    items = queue.pages(identifier)
    drafts = queue.drafts(identifier)
    target = lambda item: numbers is None or item["number"] in numbers
    total = sum(target(item) for item in items)
    done = sum(bool(item["result"] and (page_directory / f"{item['number']:04d}.png").is_file())
               for item in items if target(item))
    queue.update_activity(identifier, "render", done, total)
    for item, (_, load) in zip(items, descriptors, strict=True):
        if not _active(queue, identifier):
            return
        if not target(item):
            continue
        number = item["number"]
        path = page_directory / f"{number:04d}.png"
        if item["result"] and path.is_file():
            continue
        if settings.get("passthrough"):
            analysis = {"language": "de", "regions": [], "seconds": {"detection": 0.0, "ocr": 0.0}}
            draft = {"translations": [], "transcript": [], "timing": 0.0, "tight": False}
        else:
            if not item["analysis"] or number not in drafts:
                raise ValueError("Gespeicherte Übersetzung fehlt. Führe zuerst Übersetzen aus.")
            analysis, draft = json.loads(item["analysis"]), drafts[number]
        result = _retry(lambda: _typeset_page(load, analysis, draft, number, item["name"], settings, path, assets))
        queue.store_result(identifier, number, result)
        done += 1
        queue.update_activity(identifier, "render", done, total, item["name"])


def _export(queue, job, settings, started, page_directory, work, stage_directory, output):
    identifier = job["id"]
    report = _report(queue, job, settings, page.seconds(started))
    _write_json(work / "report.json", report)
    if not report["pages"] or report["failed_pages"]:
        raise ValueError("Gerenderte Seiten fehlen. Der PDF-Export wurde nicht veröffentlicht.")
    paths = [page_directory / Path(item["output"]).name for item in report["pages"]]
    if not all(path.is_file() for path in paths):
        raise ValueError("Ein oder mehrere gerenderte Seitenbilder fehlen.")
    queue.update_activity(identifier, "export", 0, 1)
    start = perf_counter()
    pdf = chapter_filename(settings, job["source"])
    formats.write_pdf(paths, stage_directory / pdf)
    compacted = compact_export(stage_directory / pdf)
    keep_pages = settings.get("keep_pages", True)
    if not keep_pages:
        for item in report["pages"]:
            item.pop("output", None)
    report.update(pdf=pdf, keep_pages=keep_pages, pdf_lossless_compacted=compacted, pdf_seconds=page.seconds(start),
                  elapsed_seconds=page.seconds(started))
    _write_json(stage_directory / "report.json", report)
    if keep_pages and (scope := replay_scope(settings)):
        for row in queue.pages(identifier):
            if row["number"] not in scope:
                (page_directory / f"{row['number']:04d}.png").unlink(missing_ok=True)
    if queue.publish(identifier, stage_directory, output, report, settings):
        cleanup_workspace(work)
        print(f"PDF: {output / pdf}", flush=True)
        # Also cover a reset of the final override and subsequent exports with edits.
        if settings.get("local_correction") or any(region.get("corrected")
                for item in report["pages"] for region in item["regions"]):
            return
        from .cloud_library import upload_after_export
        upload_after_export(queue.path, identifier, settings)


def process_staged(queue, job, settings, preflight, assets, worker_script):
    identifier = job["id"]
    if not queue.move(identifier, "running", ("queued", "running")):
        return
    output = Path(job["output"])
    work = work_directory(job)
    directory = work / "result"
    page_directory = (directory if settings.get("keep_pages", True) else work) / "pages"
    started = perf_counter()
    step = None
    try:
        if request := settings.get("restart_request"):
            from .restart import prepare_restart
            step = request["step"]
            if (settings := prepare_restart(queue, job, settings)) is None:
                return
            work = work_directory(job)
            directory = work / "result"
            page_directory = (directory if settings.get("keep_pages", True) else work) / "pages"
        if output.exists():
            if published_pdf(output) and (output / "report.json").is_file():
                report = json.loads((output / "report.json").read_text(encoding="utf-8"))
                if report.get("job_token") == job["token"] and queue.publish(identifier, None, output, report, settings):
                    cleanup_workspace(work)
                    return
            raise ValueError(f"Das Ausgabeverzeichnis existiert bereits: {output}")
        plan = queue.workflow(identifier)
        step, mode = (plan["stage"], plan["mode"]) if plan else (first_stage(settings), "auto")
        automatic = settings.get("auto_steps", STAGES)
        numbers = replay_scope(settings)
        if numbers is not None:
            # Older versions could point at an earlier, unrelated chapter page.
            # Resolve from the selected checkpoints instead, even on restart.
            step = replay_next_stage(queue, job, settings)
            mode = mode if mode in {"full", "continue"} else "manual"
            if not queue.advance_stage(identifier, mode, step, False):
                return
        while _active(queue, identifier):
            if mode == "auto" and step not in automatic:
                queue.advance_stage(identifier, mode, step, True)
                return
            directory.mkdir(parents=True, exist_ok=True)
            source = original_location(job, settings)
            if step == "download":
                if not _download(queue, job, settings, source, directory):
                    return
            elif step == "export":
                return _export(queue, job, settings, started, page_directory, work, directory, output)
            else:
                fingerprint = formats.fingerprint(source)
                with formats.chapter_pages(source) as descriptors:
                    if not descriptors:
                        raise ValueError("Keine lesbaren Bildseiten gefunden.")
                    queue.prepare(identifier, fingerprint, [name for name, _ in descriptors])
                    if step == "ocr":
                        tesseract, _ = preflight(settings, "ocr")
                        _recognize_pages(queue, identifier, descriptors, settings, tesseract, assets,
                                         page_directory, numbers)
                        missing = [row for row in queue.pages(identifier)
                                   if (numbers is None or row["number"] in numbers) and
                                   (not row["analysis"] or (row["error"] and row["error"].startswith("OCR:")))]
                        if missing and _active(queue, identifier):
                            raise ValueError(f"{len(missing)} Seite(n) konnten nicht gelesen werden: "
                                             f"{missing[0]['name']} · {missing[0]['error'] or 'Texterkennung fehlt'}")
                    elif step == "translate":
                        queue.refresh_profile(identifier, settings, step)
                        _translate(queue, identifier, descriptors, settings, preflight, assets, worker_script,
                                   page_directory, numbers)
                    elif step == "render":
                        queue.refresh_profile(identifier, settings, step)
                        if not settings.get("passthrough"):
                            preflight(settings, "render")
                        page_directory.mkdir(parents=True, exist_ok=True)
                        _render(queue, identifier, descriptors, settings, assets, page_directory, numbers)
                if _active(queue, identifier) and formats.fingerprint(source) != fingerprint:
                    raise ValueError("Die Eingabe wurde während der Verarbeitung geändert.")
            upcoming = (replay_next_stage(queue, job, settings) if numbers is not None else
                        next_stage(settings, step))
            if upcoming == step:
                if not _active(queue, identifier):
                    return
                raise ValueError("Der Schritt ist für die gewählten Seiten noch nicht abgeschlossen.")
            waiting = mode == "manual" or (mode in {"auto", "continue"} and upcoming not in automatic)
            mode = "auto" if mode in {"manual", "continue"} else mode
            if not queue.advance_stage(identifier, mode, upcoming, waiting) or waiting:
                return
            step = upcoming
    except KeyboardInterrupt:
        queue.move(identifier, "paused", ("running",))
        raise
    except CodexTimeout as error:
        queue.set_queue_paused(True, interrupted=(identifier, str(error)))
        raise
    except PROCESS_ERRORS as error:
        queue.move(identifier, "failed", ("running",), f"{STAGE_LABELS.get(step, 'Auftrag')}: {error}")
        print(f"Auftrag {identifier} · {error}", file=sys.stderr, flush=True)
        raise

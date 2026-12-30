"""Run and resume a chapter with persisted OCR and rendered-page checkpoints."""

import json
import sys
from subprocess import TimeoutExpired
from contextlib import nullcontext
from pathlib import Path
from time import perf_counter
from zipfile import BadZipFile

import cv2
from PIL import Image

from . import formats, ocr_language, ocr_runtime, page
from .chatgpt import ChatGPT, CodexTimeout
from .context import ChapterContext, ContextualTranslator, Ollama, ProviderUnavailable
from .exports import chapter_filename, published_pdf
from .pdf_upload import compact_export
from .translation import Bergamot
from .providers import PROVIDERS
from .workflow import cleanup_workspace, replay_scope, work_directory


PROCESS_ERRORS = (OSError, ValueError, RuntimeError, BadZipFile, Image.DecompressionBombError,
                  cv2.error, formats.pdfium.PdfiumError, TimeoutExpired)


def _write_json(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def _report(queue, job, settings, elapsed):
    records, failed = [], []
    totals = {"translated": 0, "unchanged": 0, "sound_effects": 0, "sound_effects_translated": 0,
              "uncertain": 0, "pages_without_translation": 0, "tight_typesetting": 0, "forced_edge": 0}
    scope = replay_scope(settings)
    for item in queue.pages(job["id"]):
        if scope is not None and item["number"] not in scope:
            continue
        if item["result"] is None:
            failed.append({"number": item["number"], "source": item["name"],
                           "error": item["error"] or "Noch offen."})
            continue
        record = json.loads(item["result"])
        records.append(record)
        statuses = [region["status"] for region in record["regions"]]
        totals["translated"] += statuses.count("übersetzt")
        totals["unchanged"] += statuses.count(page.UNCHANGED) + statuses.count("manuell_beibehalten")
        totals["sound_effects"] += statuses.count("soundeffekt") + sum(
            region["status"] == page.UNCHANGED and bool(region.get("sound_effect"))
            for region in record["regions"])
        totals["sound_effects_translated"] += sum(region.get("sound_effect", False)
                                                  and region["status"] == "übersetzt"
                                                  for region in record["regions"])
        totals["uncertain"] += sum(status not in {"übersetzt", page.UNCHANGED, "soundeffekt",
                                                   "manuell_beibehalten"} for status in statuses)
        totals["tight_typesetting"] += sum(region.get("tight_typesetting", False) for region in record["regions"])
        totals["forced_edge"] += sum(region.get("cleanup") == "rand_erzwungen" for region in record["regions"])
        totals["pages_without_translation"] += not ({"übersetzt", page.UNCHANGED} & set(statuses))
    warnings = not settings.get("passthrough") and (
        totals["uncertain"] or totals["pages_without_translation"] or totals["tight_typesetting"] or totals["forced_edge"])
    status = "incomplete" if failed else "completed_with_warnings" if warnings else "completed"
    engine_name = settings["ollama_model"] or "Bergamot"
    if settings.get("passthrough"):
        engine_name = "Deutsches Original"
    elif settings.get("chatgpt_model"):
        engine_name = f"ChatGPT · {settings['chatgpt_model']}"
    return {"job_token": job["token"], "status": status, "pages": records, "failed_pages": failed,
            "translate_sound_effects": settings["translate_sfx"],
            "engine": engine_name,
            **({"test": {"original_job": settings["replay_origin"], "step": settings["replay_step"],
                         "pages": settings["replay_pages"]}} if settings.get("replay_step") else {}),
            "source_metadata": settings.get("catalog"), "target_language": "de",
            "totals": totals, "elapsed_seconds": elapsed}


def _active(queue, job_id):
    return queue.get(job_id)["status"] == "running"


def _retry(operation, on_error=None):
    for attempt in range(2):
        try:
            return operation()
        except ProviderUnavailable:
            raise
        except PROCESS_ERRORS:
            if on_error is not None:
                on_error()
            if attempt == 1:
                raise


def _recognize_pages(queue, job_id, descriptors, settings, tesseract, assets, page_directory, numbers=None):
    plausibility = ocr_language.Plausibility()
    items = queue.pages(job_id)
    def already_recognized(item):
        if item["analysis"] is None:
            return False
        return (settings.get("passthrough") or json.loads(item["analysis"]).get("reader") == "baberu"
                or item["result"] and (page_directory / f"{item['number']:04d}.png").is_file())

    target = lambda item: numbers is None or item["number"] in numbers
    total = sum(target(item) for item in items)
    recognized = sum(bool(already_recognized(item)) for item in items if target(item))
    phase = "import" if settings.get("passthrough") else "ocr"
    queue.update_activity(job_id, phase, recognized, total)
    last_backend = None
    for item, (_, load) in zip(items, descriptors, strict=True):
        if not _active(queue, job_id):
            return
        if not target(item) or already_recognized(item):
            continue
        number = item["number"]
        try:
            if settings.get("passthrough"):
                analysis = {"language": "de", "regions": [], "seconds": {"detection": 0.0, "ocr": 0.0}}
            else:
                analysis = _retry(lambda: page.recognize(
                    load(), settings["source"], settings["direction"] == "rtl", tesseract,
                    assets, settings["translate_sfx"], settings.get("ocr_revision", 1) >= 2,
                    settings.get("comic_detector", False),
                    koharu_detector=settings.get("koharu_detector", False),
                    baberu_plausibility=plausibility,
                    exhaustive=settings.get("ocr_exhaustive", False),
                    use_gpu=settings.get("ocr_use_gpu", True),
                ))
            backend = ocr_runtime.backend_label(analysis)
            if backend and backend != last_backend:
                print(backend, flush=True)
                last_backend = backend
            queue.store_analysis(job_id, number, analysis)
            recognized += 1
            queue.update_activity(job_id, phase, recognized, total, item["name"], backend=backend)
            print(f"OCR {number}/{len(descriptors)} · {item['name']}", flush=True)
        except PROCESS_ERRORS as error:
            queue.page_error(job_id, number, f"OCR: {error}")
            print(f"Seite {number} · OCR fehlgeschlagen: {error}", file=sys.stderr, flush=True)


def _draft_page(load, analysis, context, engine, number, settings, assets, *, prepared=None):
    if settings.get("passthrough"):
        return {"translations": [], "transcript": [], "timing": 0.0, "tight": False, "learned": []}
    started = perf_counter()
    if prepared is None:
        translations, transcript = context.translate(engine, number, analysis)
        shared_time = 0.0
    else:
        raw, transcript, shared_time = prepared
        translations = [context._apply_terms(engine, analysis["language"], item["source"], german)
                        for item, german in zip(transcript, raw, strict=True)]
    timing = shared_time + page.seconds(started)
    fonts = assets / "fonts"
    custom = Path(settings["font_directory"]) if settings.get("font_directory") else None
    tight = bool(settings.get("chatgpt_model")) or not isinstance(engine, ContextualTranslator)
    proposals = [proposal for proposal in analysis["regions"] if proposal["status"] == "offen"]
    fits_available = bool(proposals) and all(
        ((custom / f"{name}.ttf") if custom else (fonts / f"ComicNeue-{name}.ttf")).is_file()
        for name in ("Regular", "Bold", "Italic", "BoldItalic")
    )
    regions = []
    if fits_available and isinstance(engine, ContextualTranslator):
        original = load()
        right_to_left = settings["direction"] == "rtl"

        def check(texts):
            return page.typeset(original, analysis, texts, right_to_left, fonts, tight=tight,
                                custom_fonts=custom, dry_run=True, transcript=transcript,
                                force_text_at_edge=bool(settings.get("force_text_at_edge")))

        _, regions, _ = check(translations)
    if isinstance(engine, ContextualTranslator) and fits_available:
        open_regions = [proposal for proposal in analysis["regions"] if proposal["status"] == "offen"]
        translated_regions = [result for proposal, result in zip(analysis["regions"], regions, strict=True)
                              if proposal["status"] == "offen"]
        cramped = [index for index, result in enumerate(translated_regions)
                   if result["status"] == "text_passt_nicht"]
        unreadable = [index for index, result in enumerate(translated_regions)
                      if result["status"] in {"übersetzung_unplausibel", "übersetzung_leer"}]
        groups = {transcript[index]["group"] for index in cramped}
        cramped = [index for index, entry in enumerate(transcript) if entry["group"] in groups]
        unreadable = [index for index in unreadable if index not in cramped]
        if cramped or unreadable:
            start = perf_counter()
            compact = translations.copy()
            try:
                for pending, shorten in ((cramped, True), (unreadable, False)):
                    for offset in range(0, len(pending), 16):
                        indices = pending[offset:offset + 16]
                        revised = context.retry_translation(engine, number, analysis["language"], open_regions,
                                                            indices, transcript, translations, compact=shorten)
                        for index, text in zip(indices, revised, strict=True):
                            compact[index] = text
            except ProviderUnavailable:
                raise
            except RuntimeError as error:
                print(f"Seite {number} · Überarbeitung fehlgeschlagen: {error}", file=sys.stderr)
            timing += page.seconds(start)
            if compact != translations:
                _, regions, _ = check(compact)
                candidate_regions = [result for proposal, result in zip(analysis["regions"], regions, strict=True)
                                     if proposal["status"] == "offen"]
                fitting_groups = groups - {transcript[index]["group"] for index in cramped
                                           if candidate_regions[index]["status"] != "übersetzt" and not (
                                               candidate_regions[index]["status"] == page.UNCHANGED
                                               and translated_regions[index]["status"] == page.UNCHANGED)}
                for index in [index for index in cramped if transcript[index]["group"] in fitting_groups] + unreadable:
                    accepted = {"übersetzt"} if index not in unreadable else {"übersetzt", "text_passt_nicht"}
                    if candidate_regions[index]["status"] in accepted:
                        translations[index] = compact[index]
            tight = True
            _, regions, _ = check(translations)
    if not regions:
        regions = []
        for proposal, translated in zip(proposals, translations, strict=True):
            text, foreign = page._german_text(translated)
            plain = page.render.plain_text(text)
            if (not page.unchanged_translation(proposal["original"], translated)
                    and not page.suspect_short_edit(proposal["original"], plain)
                    and not foreign and any(character.isalpha() for character in plain)):
                regions.append({**proposal, "status": "übersetzt", "german": plain})
    learned = [{key: region[key] for key in ("status", "original", "german", "sound_effect") if key in region}
               for region in regions if region["status"] == "übersetzt"]
    return {"translations": translations, "transcript": transcript, "timing": timing,
            "tight": tight, "learned": learned}


def _typeset_page(load, analysis, draft, number, name, settings, path, assets):
    from .corrections import effective
    analysis, draft = effective(analysis, draft)
    if "force_text_at_edge" in draft:
        settings = dict(settings, force_text_at_edge=draft["force_text_at_edge"])
    transcript = draft["transcript"]
    timing = draft["timing"]
    image, regions, render_time = render_draft(load(), analysis, draft, settings, assets)
    start = perf_counter()
    temp = path.with_suffix(".tmp")
    image.save(temp, format="PNG")
    temp.replace(path)
    return {
        "number": number, "language": analysis["language"], "regions": regions,
        "seconds": {**analysis["seconds"], "translation": timing, "cleanup_and_render": render_time,
                    "png": page.seconds(start)},
        "source": name, "output": f"pages/{path.name}",
        **({"dialogue_transcript": transcript} if transcript else {}),
    }


def render_draft(original, analysis, draft, settings, assets):
    transcript = draft["transcript"]
    if settings.get("passthrough"):
        image, regions, render_time = original, [], 0.0
    else:
        fonts = assets / "fonts"
        custom = Path(settings["font_directory"]) if settings.get("font_directory") else None
        image, regions, render_time = page.typeset(original, analysis, draft["translations"],
                                                   settings["direction"] == "rtl", fonts,
                                                   tight=draft["tight"], custom_fonts=custom, transcript=transcript,
                                                   force_text_at_edge=bool(settings.get("force_text_at_edge")))
    if transcript:
        translated_regions = [result for proposal, result in zip(analysis["regions"], regions, strict=True)
                              if proposal["status"] == "offen"]
        for entry, result in zip(transcript, translated_regions, strict=True):
            result["bubble_index"] = entry["index"]
    return image, regions, render_time


def _render_page(load, analysis, context, engine, number, name, settings, path, assets):
    draft = _draft_page(load, analysis, context, engine, number, settings, assets)
    return _typeset_page(load, analysis, draft, number, name, settings, path, assets)


def _render_pages(queue, job_id, descriptors, settings, engine, page_directory, assets):
    items = queue.pages(job_id)
    analyses = {}
    for item in items:
        if item["analysis"]:
            analysis = json.loads(item["analysis"])
            if settings.get("passthrough") or analysis.get("reader") == "baberu":
                analyses[item["number"]] = analysis
    plausibility = ocr_language.Plausibility()
    for item in items:
        number = item["number"]
        analysis = analyses.get(number)
        if (analysis and not (item["result"] and (page_directory / f"{number:04d}.png").is_file())
                and any(record.get("ocr_review_required") for record in analysis["regions"])):
            if not _active(queue, job_id):
                return
            page.finish_ocr_review(analysis, plausibility)
            queue.store_analysis(job_id, number, analysis)
    series, chapter = settings["series"], settings["chapter"]
    context = ChapterContext(analyses, settings, queue.memories(series, chapter), queue.glossary(series, chapter))
    rendered = sum(item["result"] is not None and (page_directory / f"{item['number']:04d}.png").is_file()
                   for item in items)
    phase = "copy" if settings.get("passthrough") else "render"
    queue.update_activity(job_id, phase, rendered, len(items))
    for item, (_, load) in zip(items, descriptors, strict=True):
        if not _active(queue, job_id):
            return
        number = item["number"]
        path = page_directory / f"{number:04d}.png"
        if item["result"] and path.is_file():
            context.learn(json.loads(item["result"]))
            print(f"Seite {number}/{len(items)} · Fortschritt übernommen", flush=True)
            continue
        if number not in analyses:
            continue
        try:
            result = _retry(
                lambda: _render_page(load, analyses[number], context, engine, number, item["name"],
                                     settings, path, assets),
                getattr(engine, "reset", None),
            )
            queue.store_result(job_id, number, result)
            rendered += 1
            queue.update_activity(job_id, phase, rendered, len(items), item["name"])
            context.learn(result)
            count = sum(region["status"] == "übersetzt" for region in result["regions"])
            print(f"Seite {number}/{len(items)} · {item['name']} · {count} übersetzt", flush=True)
        except ProviderUnavailable:
            raise
        except PROCESS_ERRORS as error:
            queue.page_error(job_id, number, f"Übersetzung oder Satz: {error}")
            print(f"Seite {number} · {error}", file=sys.stderr, flush=True)


def _engine(settings, node, worker_script):
    if settings.get("passthrough"):
        return nullcontext(None)
    if settings.get("chatgpt_model"):
        return ChatGPT(settings["chatgpt_model"])
    if settings["ollama_model"]:
        if settings.get("desktop_ollama"):
            from .models import ensure_server
            ensure_server()
        return nullcontext(Ollama(settings["ollama_url"], settings["ollama_model"]))
    return Bergamot(node, worker_script)


def process(queue, job, preflight, assets, worker_script):
    from .staged_chapter import process_staged
    settings = json.loads(job["settings"])
    if "auto_steps" in settings or settings.get("restart_request") or queue.workflow(job["id"]):
        return process_staged(queue, job, settings, preflight, assets, worker_script)
    return _process_legacy(queue, job, preflight, assets, worker_script)


def _process_legacy(queue, job, preflight, assets, worker_script):
    job_id = job["id"]
    if not queue.move(job_id, "running", ("queued", "running")):
        return
    settings = json.loads(job["settings"])
    source, output = Path(job["source"]), Path(job["output"])
    work = work_directory(job)
    try:
        # A previous process may have published the directory just before stopping.
        if output.exists():
            if (output / "report.json").is_file():
                report = json.loads((output / "report.json").read_text(encoding="utf-8"))
                pdf = published_pdf(output, report)
                if pdf and report.get("job_token") == job["token"]:
                    if queue.publish(job_id, None, output, report, settings):
                        cleanup_workspace(work)
                        print(f"PDF: {pdf}", flush=True)
                    return
            raise ValueError(f"Das Ausgabeverzeichnis existiert bereits: {output}")

        started = perf_counter()
        if settings.get("remote"):
            remote = settings["remote"]
            if remote["provider"] not in PROVIDERS:
                raise ValueError(f"Unbekannter Manga-Anbieter: {remote['provider']}")
            source = work / "original"
            queue.update_activity(job_id, "download", 0, 0)
            provider = PROVIDERS[remote["provider"]]()
            try:
                downloaded = provider.download(
                    remote["chapter"], source,
                    lambda done, total, name: queue.update_activity(job_id, "download", done, total, name),
                    lambda: _active(queue, job_id),
                )
            except (KeyError, TypeError) as error:
                raise RuntimeError("Der Anbieter lieferte eine ungültige Seitenliste.") from error
            if not downloaded:
                return
        tesseract, node = (None, None) if settings.get("passthrough") else preflight(settings)
        fingerprint = formats.fingerprint(source)
        stage = work / "result"
        keep_pages = settings.get("keep_pages", True)
        page_directory = (stage if keep_pages else work) / "pages"
        stage.mkdir(parents=True, exist_ok=True)
        page_directory.mkdir(parents=True, exist_ok=True)
        if settings.get("passthrough"):
            engine = nullcontext(None)
        elif settings.get("chatgpt_model"):
            engine = ChatGPT(settings["chatgpt_model"])
        elif settings["ollama_model"]:
            if settings.get("desktop_ollama"):
                from .models import ensure_server
                ensure_server()
            engine = nullcontext(Ollama(settings["ollama_url"], settings["ollama_model"]))
        else:
            engine = Bergamot(node, worker_script)
        with formats.chapter_pages(source) as descriptors, engine as translator:
            if not descriptors:
                raise ValueError("Keine lesbaren Bildseiten gefunden.")
            queue.prepare(job_id, fingerprint, [name for name, _ in descriptors])
            _recognize_pages(queue, job_id, descriptors, settings, tesseract, assets, page_directory)
            _render_pages(queue, job_id, descriptors, settings, translator, page_directory, assets)

        report = _report(queue, job, settings, page.seconds(started))
        _write_json(work / "report.json", report)
        if not _active(queue, job_id):
            print(f"Auftrag {job_id} · {queue.get(job_id)['status']}", flush=True)
            return
        if report["failed_pages"]:
            raise RuntimeError(f"{len(report['failed_pages'])} Seite(n) offen. Bericht: {work / 'report.json'}")
        if fingerprint != formats.fingerprint(source):
            raise ValueError("Die Eingabe wurde während der Verarbeitung geändert. Ausgabe verworfen.")

        queue.update_activity(job_id, "export", 0, 1)
        start = perf_counter()
        pdf = chapter_filename(settings, job["source"])
        formats.write_pdf([page_directory / Path(item["output"]).name for item in report["pages"]], stage / pdf)
        compacted = compact_export(stage / pdf)
        if not keep_pages:
            for item in report["pages"]:
                item.pop("output", None)
        report.update(pdf=pdf, keep_pages=keep_pages, pdf_lossless_compacted=compacted, pdf_seconds=page.seconds(start),
                      elapsed_seconds=page.seconds(started))
        _write_json(stage / "report.json", report)
        if queue.publish(job_id, stage, output, report, settings):
            cleanup_workspace(work)
            print(f"PDF: {output / pdf}\nBericht: {output / 'report.json'}", flush=True)
            if report["status"] == "completed_with_warnings":
                print("Hinweis: Der Bericht enthält unveränderte Regionen oder Seiten ohne Übersetzung.",
                      file=sys.stderr)
    except KeyboardInterrupt:
        queue.move(job_id, "paused", ("running",))
        raise
    except CodexTimeout as error:
        queue.set_queue_paused(True, interrupted=(job_id, str(error)))
        raise
    except PROCESS_ERRORS as error:
        queue.move(job_id, "failed", ("running",), str(error))
        raise

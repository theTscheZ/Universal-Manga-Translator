"""Stages shared by the durable queue, worker and desktop."""

from pathlib import Path


STAGE_LABELS = {
    "download": "Herunterladen",
    "ocr": "Texterkennung",
    "translate": "Übersetzen",
    "render": "Text ersetzen",
    "export": "PDF exportieren",
}
STAGES = tuple(STAGE_LABELS)


def stages_for(settings):
    return tuple(step for step in STAGES
                 if (step != "download" or settings.get("remote"))
                 and (step not in {"ocr", "translate"} or not settings.get("passthrough")))


def next_stage(settings, completed):
    steps = stages_for(settings)
    return steps[steps.index(completed) + 1]


def first_stage(settings):
    return stages_for(settings)[0]


def work_directory(job):
    output = Path(job["output"])
    return output.parent / f".{output.name}.{job['token'][:8]}.manga-work"


def replay_scope(settings):
    """The saved page selection belongs to the test copy, not a single action."""
    return frozenset(settings["replay_pages"]) if settings.get("replay_pages") else None


def replay_next_stage(queue, job, settings, pages=None):
    """Resolve the next step from selected checkpoints, including older test copies."""
    selected = replay_scope(settings)
    identifier = job["id"]
    items = [item for item in (queue.checkpoints(identifier) if pages is None else pages)
             if item["number"] in selected]
    if len(items) != len(selected):
        raise ValueError("Die gespeicherte Seitenauswahl passt nicht mehr zu dieser Testkopie.")
    if not settings.get("passthrough"):
        if any(not item["analysis"] or (item["error"] and item["error"].startswith("OCR:")) for item in items):
            return "ocr"
    output = Path(job["output"])
    work = work_directory(job)
    directory = (output if output.is_dir() else work / "result" if settings.get("keep_pages", True) else work) / "pages"
    rendered = {item["number"] for item in items
                if item["result"] and (directory / f"{item['number']:04d}.png").is_file()}
    if not settings.get("passthrough") and selected - rendered - queue.draft_numbers(identifier):
        return "translate"
    return "render" if selected - rendered else "export"

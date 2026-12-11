"""Stages shared by the durable queue, worker and desktop."""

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

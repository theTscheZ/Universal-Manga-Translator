"""Non-destructive per-region overrides on a saved translation draft."""
import hashlib
import json
from pathlib import Path

from .jobs import Queue, encode


def effective(analysis, draft):
    edits = draft.get("corrections")
    if not edits:
        return analysis, draft
    regions, translations, transcript = [], [], []
    targets = iter(draft["translations"])
    entries = iter(draft["transcript"])
    last_index = max((item["index"] for item in draft["transcript"]), default=0)
    for index, region in enumerate(analysis["regions"]):
        active = region["status"] == "offen"
        target = next(targets) if active else ""
        entry = next(entries, None) if active else None
        edit = edits.get(str(index))
        if edit:
            region = dict(region, original=edit["source"], corrected=True)
            if edit["keep"]:
                region.update(status="manuell_beibehalten", reason="Original manuell gewählt")
            else:
                target = edit["target"]
                if not active or edit["box"] != region["box"]:
                    # Never move a saved pixel mask to another part of the drawing.
                    region = dict(original=edit["source"], corrected=True, status="offen",
                                  box=edit["box"], detector="manual", glyph_mask="manual",
                                  previous_box=region["box"] if active else None)
                if entry:
                    entry = dict(entry, source=edit["source"], uncertain=False)
        regions.append(region)
        if region["status"] == "offen":
            translations.append(target)
            if draft["transcript"]:
                if entry is None:
                    last_index += 1
                    entry = dict(index=last_index, group=last_index, source=region["original"],
                                 original=analysis["regions"][index]["original"], reviewed=True, uncertain=False)
                transcript.append(entry)
    return dict(analysis, regions=regions), dict(draft, translations=translations, transcript=transcript)


def revision(job, row, draft):
    return hashlib.sha256(encode([job["token"], row["analysis"], row["result"], draft]).encode()).hexdigest()


def corrected(job, row, draft, change, size):
    if not draft or not row or not row["analysis"] or revision(job, row, draft) != change["revision"]:
        raise ValueError("Seitenstand geändert. Bitte die Kapitelkontrolle neu öffnen.")
    regions = json.loads(row["analysis"])["regions"]
    index = change["index"]
    if not 0 <= index < len(regions):
        raise ValueError("Textstelle fehlt.")
    changes = dict(draft.get("corrections", {}))
    if change.get("reset"):
        changes.pop(str(index), None)
    else:
        source, target = change["source"].strip(), change["target"].strip()
        box = change["box"]
        x, y, w, h = box
        if not (all(type(v) is int for v in box) and x >= 0 and y >= 0 and w > 0 and h > 0
                and x+w <= size[0] and y+h <= size[1]):
            raise ValueError("Der Rahmen liegt außerhalb der Seite.")
        if change["keep"]:
            source = source or regions[index].get("original", "")
        else:
            if not source or not target:
                raise ValueError("Originaltext und Übersetzung eingeben.")
            if box != regions[index]["box"] or regions[index]["status"] != "offen":
                current, _ = effective({"regions": regions}, draft)
                for i, other in enumerate(current["regions"]):
                    if i == index or not other.get("box"):
                        continue
                    a, b, c, d = other["box"]
                    if x < a+c and a < x+w and y < b+d and b < y+h:
                        raise ValueError("Rahmen überschneidet eine andere Textstelle.")
        changes[str(index)] = dict(source=source, target=target, keep=change["keep"], box=box)
    updated = dict(draft, corrections=changes)
    if "force_text_at_edge" in change:
        updated["force_text_at_edge"] = bool(change["force_text_at_edge"])
    return updated


def preview(database, identifier, number, change):
    from .chapter import render_draft
    from .comparison import load_page
    source = load_page(database, identifier, number).original
    with Queue(database) as queue:
        job = queue.get(identifier)
        row = next(item for item in queue.pages(identifier) if item["number"] == number)
        draft = corrected(job, row, queue.drafts(identifier).get(number), change, source.size)
    analysis, draft = effective(json.loads(row["analysis"]), draft)
    settings = json.loads(job["settings"])
    if "force_text_at_edge" in draft:
        settings["force_text_at_edge"] = draft["force_text_at_edge"]
    result, records, _ = render_draft(source, analysis, draft, settings, Path(__file__).resolve().parents[1] / ".assets")
    record = records[change["index"]]
    if not change.get("reset") and not change["keep"] and record["status"] != "übersetzt":
        from .desktop_service import text_stage_status
        raise ValueError(text_stage_status(record, record, change["target"]) + ". Rahmen oder Text prüfen.")
    if not change.get("reset") and change["keep"]:
        from PIL import ImageChops
        x, y, w, h = record["box"]
        rect = x, y, x+w, y+h
        if ImageChops.difference(source.convert("RGB").crop(rect), result.crop(rect)).getbbox():
            raise ValueError("Eine andere Ersetzung überdeckt diese Stelle. Bitte zuerst die Nachbarstelle prüfen.")
    return result, record

"""Optional local Koharu Layout HighRes text detector (ONNX export)."""

import os
import subprocess
import sys
from functools import lru_cache
from hashlib import file_digest
from importlib import invalidate_caches
from pathlib import Path
from urllib.request import urlopen
from uuid import uuid4

import cv2
import numpy as np

from .ocr import covered
from .detector import rectangle

LABEL = "Koharu Layout HighRes"
DIMENSION = 1920
TRACE_SCORE = 0.10
MIN_TEXT_SCORE = 0.25
MIN_SFX_SCORE = 0.30
SIZE = 174_648_069
SHA256 = "b2f8807dfd00adc82233f4456e79a32fdc32d658ddb2a7a0182c523c638e52ea"
URL = "https://huggingface.co/erdeneetemp/koharu-layout-highres-onnx/resolve/main/model.onnx"
MEAN = np.array([.485, .456, .406], dtype=np.float32)[:, None, None]
STD = np.array([.229, .224, .225], dtype=np.float32)[:, None, None]


def model_path(assets):
    return assets / "detector" / "koharu-layout-highres.onnx"


def _digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _runtime():
    try:
        import onnxruntime
    except ImportError as error:
        raise ValueError("ONNX Runtime für Koharu fehlt. In den Einstellungen Koharu einrichten.") from error
    return onnxruntime


def require(assets):
    if not model_path(assets).is_file():
        raise ValueError("Koharu fehlt. In den Einstellungen Koharu einrichten.")
    _runtime()


def install(assets, update):
    path = model_path(assets)
    if not path.is_file() or path.stat().st_size != SIZE or _digest(path) != SHA256:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(f".{uuid4().hex}.part")
        try:
            update("Koharu · lade Modell (175 MB) …")
            downloaded = 0
            next_update = 0
            with urlopen(URL, timeout=60) as response, temp.open("xb") as file:
                while chunk := response.read(1024**2):
                    downloaded += len(chunk)
                    if downloaded > SIZE:
                        raise ValueError("Koharu-Modell ist größer als erwartet.")
                    file.write(chunk)
                    if downloaded >= next_update:
                        update(f"Koharu · {downloaded // 1_000_000} von 175 MB")
                        next_update = downloaded + 4 * 1024**2
            if downloaded != SIZE or _digest(temp) != SHA256:
                raise ValueError("Koharu-Download unvollständig oder Prüfsumme falsch.")
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    try:
        _runtime()
    except ValueError:
        update("Koharu · richte ONNX Runtime ein …")
        python = Path(sys.executable)
        if os.name == "nt" and python.name.casefold() == "pythonw.exe":
            python = python.with_name("python.exe")
        process = subprocess.run([str(python), "-m", "pip", "install", "--disable-pip-version-check",
                                  "--only-binary=:all:", "onnxruntime==1.24.4"],
                                 capture_output=True, timeout=300, check=False,
                                 creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        if process.returncode:
            detail = process.stderr.decode("utf-8", "replace").strip().splitlines()
            raise ValueError("ONNX Runtime konnte nicht installiert werden."
                             + (f" {detail[-1]}" if detail else ""))
        invalidate_caches()
    require(assets)


@lru_cache(maxsize=1)
def _load(path):
    if path.stat().st_size != SIZE or _digest(path) != SHA256:
        raise ValueError("Koharu-Modell beschädigt. Bitte erneut einrichten.")
    runtime = _runtime()
    options = runtime.SessionOptions()
    options.intra_op_num_threads = min(4, os.cpu_count() or 1)
    options.inter_op_num_threads = 1
    return runtime.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])


def _input(rgb):
    height, width = rgb.shape[:2]
    scale = DIMENSION / max(height, width)
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    resized = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
    canvas = np.ones((3, DIMENSION, DIMENSION), dtype=np.float32)
    canvas[:, :size[1], :size[0]] = resized.transpose(2, 0, 1) / 255.0
    canvas -= MEAN
    canvas /= STD
    return canvas[None], scale


def _bounds(left, top, right, bottom, width, height, padding=0):
    x, y = max(0, round(left) - padding), max(0, round(top) - padding)
    r, b = min(width, round(right) + padding), min(height, round(bottom) + padding)
    return x, y, max(0, r-x), max(0, b-y)


def _mostly_effect(box, effects):
    """Do not reject a multi-line dialog just because a smaller SFX box is inside it."""
    x, y, w, h = box
    for xx, yy, ww, hh in effects:
        overlap = max(0, min(x+w, xx+ww) - max(x, xx)) * max(0, min(y+h, yy+hh) - max(y, yy))
        if overlap >= .75 * w * h:
            return True
    return False


def _decode(dets, labels, masks, shape, scale, existing, diagnostics=None, translate_sfx=False):
    height, width = shape
    factor = DIMENSION / scale
    scores = 1 / (1 + np.exp(-np.clip(labels[:, :4], -40, 40)))
    ranked = np.argsort(-scores.ravel(), kind="stable")[:160]
    classes = ("Dialog/Text", "Soundeffekt", "Blase", "Panel")
    output = []
    sfx_regions = []
    if not translate_sfx:
        for index in np.flatnonzero((scores[:, 1] >= MIN_SFX_SCORE) & (scores[:, 1] > scores[:, 0])):
            cx, cy, w, h = dets[index] * factor
            box = _bounds(cx-w/2, cy-h/2, cx+w/2, cy+h/2, width, height)
            if min(box[2:]) > 0:
                sfx_regions.append(box)
    for flat_index in ranked:
        query, kind = divmod(int(flat_index), 4)
        score = float(scores[query, kind])
        if score < TRACE_SCORE:
            break
        if kind not in (0, 1):
            continue
        cx, cy, w, h = dets[query] * factor
        raw_box = _bounds(cx-w/2, cy-h/2, cx+w/2, cy+h/2, width, height)
        if min(raw_box[2:]) <= 0:
            continue
        reason = "An die OCR weitergegeben"
        accepted = False
        min_score = MIN_TEXT_SCORE if kind == 0 else MIN_SFX_SCORE
        if score < min_score:
            reason = f"Unter der Modellschwelle für {classes[kind]} ({min_score:.0%})"
        elif kind == 1 and not translate_sfx:
            reason = "Soundeffekt bleibt unverändert"
        elif kind == 0 and not translate_sfx and (scores[query, 1] > score or _mostly_effect(raw_box, sfx_regions)):
            reason = "Überlappt einen erkannten Soundeffekt"
        else:
            # Use the model's glyph mask to tighten and locate the text, but
            # retain the renderer's existing safeguards around removal and fit.
            mask = masks[query]
            my, mx = np.where(mask > 0)
            if len(mx):
                unit_x, unit_y = factor / mask.shape[1], factor / mask.shape[0]
                left, top = max(cx-w/2, float(mx.min()) * unit_x), max(cy-h/2, float(my.min()) * unit_y)
                right, bottom = min(cx+w/2, (float(mx.max()) + 1) * unit_x), min(cy+h/2, (float(my.max()) + 1) * unit_y)
            else:
                left, top, right, bottom = cx-w/2, cy-h/2, cx+w/2, cy+h/2
            if left >= right or top >= bottom:
                left, top, right, bottom = cx-w/2, cy-h/2, cx+w/2, cy+h/2
            padding = max(5, round(min(right-left, bottom-top) * .14))
            box = _bounds(left, top, right, bottom, width, height, padding)
            if min(box[2:]) < 12:
                reason = "Textbereich zu klein oder außerhalb der Seite"
            elif covered(box, existing + output, .55):
                reason = "Region bereits durch einen anderen Rahmen abgedeckt"
            else:
                region = rectangle(box)
                region.known_sound_effect = kind == 1
                output.append(region)
                accepted = True
        if diagnostics is not None:
            diagnostics.append({"box": list(raw_box), "score": score,
                                "reason": f"{classes[kind]} · {reason}", "accepted": accepted})
    return output


def proposals(rgb, existing, assets, *, diagnostics=None, translate_sfx=False):
    fitted, scale = _input(rgb)
    dets, labels, masks = _load(model_path(assets)).run(["dets", "labels", "masks"], {"input": fitted})
    return _decode(dets[0], labels[0], masks[0], rgb.shape[:2], scale, existing, diagnostics, translate_sfx)

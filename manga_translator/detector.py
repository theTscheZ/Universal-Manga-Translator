"""Optional local Comic Text Detector for isolated text on a light background."""

from functools import lru_cache
from hashlib import file_digest
from pathlib import Path
from urllib.request import urlopen
from uuid import uuid4

import cv2
import numpy as np

from .ocr import Region, covered

MODEL = "comictextdetector.pt.onnx"
URL = f"https://github.com/zyddnys/manga-image-translator/releases/download/beta-0.3/{MODEL}"
SHA256 = "1a86ace74961413cbd650002e7bb4dcec4980ffa21b2f19b86933372071d718f"
MAX_MODEL_BYTES = 110 * 1024**2
DIMENSION = 1024


def model_path(assets):
    return assets / "detector" / MODEL


def _digest(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def install(assets, update):
    path = model_path(assets)
    if path.is_file() and _digest(path) == SHA256:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f".{uuid4().hex}.part")
    downloaded = 0
    try:
        with urlopen(URL, timeout=60) as response, temporary.open("xb") as file:
            size = int(response.headers.get("Content-Length", 0))
            while chunk := response.read(1024**2):
                downloaded += len(chunk)
                if downloaded > MAX_MODEL_BYTES:
                    raise RuntimeError("Das Textdetektor-Modell ist größer als erwartet.")
                file.write(chunk)
                update(f"Comic-Textdetektor · {round(downloaded / 2**20)} MB"
                       + (f" von {round(size / 2**20)} MB" if size else ""))
        if _digest(temporary) != SHA256:
            raise RuntimeError("Der Textdetektor-Download hat eine falsche Prüfsumme.")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


@lru_cache(maxsize=1)
def _load(path):
    if _digest(path) != SHA256:
        raise RuntimeError("Der Comic-Textdetektor ist beschädigt. Bitte erneut einrichten.")
    return cv2.dnn.readNetFromONNX(str(path))


def rectangle(box):
    _, _, width, height = box
    return Region(tuple(box), np.full((height, width), 255, dtype=np.uint8), detected_text=True)


DIAGNOSTIC_SCORE = 0.10
MIN_SCORE = 0.36


def proposals(gray, existing, assets, *, diagnostics=None):
    height, width = gray.shape
    scale = DIMENSION / max(height, width)
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    resized = cv2.resize(gray, size, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
    canvas = np.full((DIMENSION, DIMENSION), 114, dtype=np.uint8)
    canvas[:size[1], :size[0]] = resized
    net = _load(model_path(assets))
    net.setInput(cv2.dnn.blobFromImage(cv2.cvtColor(canvas, cv2.COLOR_GRAY2BGR), 1 / 255))
    raw = net.forward("blk")[0]
    scores = raw[:, 4] * raw[:, 5:].max(axis=1)
    original_indices = np.flatnonzero(scores >= MIN_SCORE)
    xywh = raw[original_indices, :4] / scale
    xywh[:, :2] -= xywh[:, 2:] / 2

    def bounds(box, padding=0):
        x, y, w, h = box
        left, top = max(0, round(x) - padding), max(0, round(y) - padding)
        right, bottom = min(width, round(x+w) + padding), min(height, round(y+h) + padding)
        return left, top, right-left, bottom-top

    def note(index, box, reason, accepted=False):
        if diagnostics is not None and min(box[2:]) > 0:
            diagnostics.append({"box": list(box), "score": float(scores[index]),
                                "reason": reason, "accepted": accepted})

    if diagnostics is not None:
        for index in np.flatnonzero((scores >= DIAGNOSTIC_SCORE) & (scores < MIN_SCORE)):
            box = raw[index, :4] / scale
            box[:2] -= box[2:] / 2
            note(index, bounds(box), "Unter der Modellschwelle (36 %)")

    if not len(xywh):
        return []
    chosen = cv2.dnn.NMSBoxes(xywh.tolist(), scores[original_indices].tolist(), MIN_SCORE, 0.3)
    output = []
    if diagnostics is not None:
        kept = set(chosen)
        for index, box in enumerate(xywh):
            if index not in kept:
                note(original_indices[index], bounds(box), "Überlappender Modellvorschlag unterdrückt")
    for index in chosen:
        x, y, w, h = xywh[index]
        # The box is only a candidate, the actual erase mask is still derived from OCR.
        padding = max(7, round(min(w, h) * .42))
        box = bounds((x, y, w, h), padding)
        left, top, box_width, box_height = box
        raw_box = bounds((x, y, w, h))
        raw_index = original_indices[index]
        if box_width < 27 or box_height < 23:
            note(raw_index, raw_box, "Region zu klein oder am Seitenrand abgeschnitten")
            continue
        if covered(box, existing + output, .52):
            note(raw_index, raw_box, "Region bereits durch einen anderen Rahmen abgedeckt")
            continue
        crop = gray[top:top+box_height, left:left+box_width]
        if np.mean(crop >= 158) < .73:
            note(raw_index, raw_box, "Zu wenig heller Hintergrund")
            continue
        background = crop[crop >= 158]
        if np.ptp(np.quantile(background, (.1, .9))) > 13:
            note(raw_index, raw_box, "Hintergrund zu ungleichmäßig")
            continue
        output.append(rectangle(box))
        note(raw_index, raw_box, "An die OCR weitergegeben", accepted=True)
    return output

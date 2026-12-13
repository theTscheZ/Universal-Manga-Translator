"""Optional local Comic Text Detector for isolated text on flat backgrounds."""

from functools import lru_cache
from hashlib import file_digest
from pathlib import Path
from urllib.request import urlopen
from uuid import uuid4

import cv2
import numpy as np

from .ocr import Region, covered, panel_sized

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


def rectangle(box, dark=False):
    _, _, width, height = box
    return Region(tuple(box), np.full((height, width), 255, dtype=np.uint8), detected_text=True, dark_background=dark)


def proposals(gray, existing, assets):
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
    xywh = raw[scores >= 0.36, :4] / scale
    scores = scores[scores >= 0.36]
    xywh[:, :2] -= xywh[:, 2:] / 2
    if not len(xywh):
        return isolated_lines(gray, existing)
    chosen = cv2.dnn.NMSBoxes(xywh.tolist(), scores.tolist(), 0.36, 0.3)
    output = []
    for index in chosen:
        x, y, w, h = xywh[index]
        # The box is only a candidate, the actual erase mask is still derived from OCR.
        padding = max(7, round(min(w, h) * .42))
        left, top = max(0, round(x) - padding), max(0, round(y) - padding)
        right, bottom = min(width, round(x+w) + padding), min(height, round(y+h) + padding)
        if right - left < 27 or bottom - top < 23 or covered((left, top, right-left, bottom-top), existing + output, .52):
            continue
        crop = gray[top:bottom, left:right]
        box = (left, top, right-left, bottom-top)
        if panel_sized(box, gray.shape):
            continue
        dark = np.mean(crop < 80) >= .73
        if dark:
            crop = 255 - crop
        if np.mean(crop >= 158) < .73:
            continue
        background = crop[crop >= 158]
        if np.ptp(np.quantile(background, (.1, .9))) > 13:
            continue
        output.append(rectangle(box, dark))
    return output + isolated_lines(gray, existing + output)


def isolated_lines(gray, existing):
    """Recover isolated rows of similar glyphs surrounded by clean paper."""
    unit = max(8, round(min(gray.shape) / 80))
    ink = (gray < 155).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink)
    x, y, w, h, area = stats.T
    glyphs = ((h >= unit * .7) & (h <= unit * 3) & (w >= 2) & (w <= h * 2)
              & (area >= w * h * .12) & (area < w * h * .86))
    glyphs[0] = False
    rows = cv2.dilate(glyphs[labels].astype(np.uint8), np.ones((3, unit + 1), np.uint8))
    output = []
    for contour in cv2.findContours(rows, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        left, top, width, height = cv2.boundingRect(contour)
        if width < height * 2.4 or height > unit * 3.5:
            continue
        indices = np.unique(labels[top:top+height, left:left+width])
        letters = indices[glyphs[indices]]
        if len(letters) < 4 or np.std(y[letters] + h[letters]) > height * .16:
            continue
        pad = max(8, height // 2)
        x1, y1 = left - pad, top - pad
        x2, y2 = left + width + pad, top + height + pad
        if min(x1, y1, gray.shape[1] - x2, gray.shape[0] - y2) < 0:
            continue
        box = (x1, y1, x2-x1, y2-y1)
        if panel_sized(box, gray.shape) or covered(box, existing + output, .35):
            continue
        crop = gray[y1:y2, x1:x2]
        if np.mean(crop > 225) < .75:
            continue
        # Reject lines touching adjacent art or another text row.
        if ink[y1:y2, x1:x2].sum() == ink[top:top+height, left:left+width].sum():
            output.append(rectangle(box))
            if len(output) == 12:
                break
    return output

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
        return []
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
        if np.mean(crop >= 158) < .73:
            continue
        background = crop[crop >= 158]
        if np.ptp(np.quantile(background, (.1, .9))) > 13:
            continue
        output.append(rectangle((left, top, right-left, bottom-top)))
    return output

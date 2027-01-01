"""Local speech-bubble OCR using the publisher's Baberu v1.2 ONNX exports."""

import json
import os
import subprocess
import sys
import unicodedata
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from hashlib import file_digest
from importlib import invalidate_caches
from importlib.util import find_spec
from pathlib import Path
from time import perf_counter
from urllib.request import urlopen
from uuid import uuid4

import numpy as np
from PIL import Image

from . import ocr_runtime

BASE_URL = "https://huggingface.co/genshiai-daichi/baberu-ocr/resolve/b986843"
# Official gold weights and tokenizer. Executable helper scripts are not downloaded.
ARTIFACTS = {
    "onnx/vision_int4.onnx": (52293486, "1967ecef502e4c1e1e7c512ea0a2e06396b39ded87a8a9cc77bd7db2e981a361"),
    "onnx/decoder_prefill_int8.onnx": (35133596, "187a59cb61d3870f1f97c9eb027eb34ff19d023fba801cda113a13870be0b724"),
    "onnx/decoder_step_int8.onnx": (34715466, "46640b0b3db77f0f0eef660bbe5dc9126a5e0fb49eb2786b2edba7b0371d9769"),
    "tokenizer/vocab.json": (130761, "681de4eb83154a397af49e2ddae4705041b12a22e16fe00860b829e889e5f47c"),
}
PATHS = tuple(Path(name).name for name in ARTIFACTS)
TOTAL = sum(size for size, _ in ARTIFACTS.values())
LANGUAGES = frozenset(("en", "ja", "zh"))
MEAN = np.array([.485, .456, .406], dtype=np.float32)
STD = np.array([.229, .224, .225], dtype=np.float32)
CACHE_KEYS = tuple(f"past_{letter}{i}" for letter in "kv" for i in range(6))


def _digest(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def installed(assets):
    directory = assets / "baberu"
    try:
        return all((directory / Path(name).name).stat().st_size == size
                   for name, (size, _) in ARTIFACTS.items())
    except OSError:
        return False


def ready(assets):
    return installed(assets) and (ocr_runtime.installed() or find_spec("onnxruntime") is not None)

def _runtime(update=None):
    try:
        return ocr_runtime.runtime()
    except ImportError as error:
        if update is None:
            raise ValueError("ONNX Runtime für Baberu fehlt. Wähle Baberu einrichten.") from error
    update("Baberu · richte ONNX Runtime ein …")
    executable = Path(sys.executable)
    if os.name == "nt" and executable.name.casefold() == "pythonw.exe":
        executable = executable.with_name("python.exe")
    completed = subprocess.run(
        [str(executable), "-m", "pip", "install", "--disable-pip-version-check",
         "--only-binary=:all:", "onnxruntime==1.24.4"],
        capture_output=True, timeout=300, check=False,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    if completed.returncode:
        raise ValueError("ONNX Runtime konnte nicht installiert werden.")
    invalidate_caches()
    return _runtime()


def install(assets, update):
    directory = assets / "baberu"
    directory.mkdir(parents=True, exist_ok=True)
    total = 0
    for remote, (size, digest) in ARTIFACTS.items():
        path = directory / Path(remote).name
        if path.is_file() and path.stat().st_size == size and _digest(path) == digest:
            total += size
            continue
        temp = path.with_suffix(f".{uuid4().hex}.part")
        try:
            downloaded, next_update = 0, 0
            with urlopen(f"{BASE_URL}/{remote}", timeout=60) as response, temp.open("xb") as file:
                while data := response.read(1024**2):
                    downloaded += len(data)
                    if downloaded > size:
                        raise ValueError("Baberu-Download ist größer als erwartet.")
                    file.write(data)
                    if downloaded >= next_update:
                        update(f"Baberu · {round((total+downloaded)/1e6)} von {round(TOTAL/1e6)} MB")
                        next_update = downloaded + 4*1024**2
            if downloaded != size or _digest(temp) != digest:
                raise ValueError("Baberu-Download unvollständig oder Prüfsumme falsch.")
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
        total += size
    _runtime(update)


@dataclass
class PageInference:
    use_gpu: bool
    backend: str | None = None
    reads: int = 0
    elapsed: float = 0.


_active_page = ContextVar("baberu_page", default=None)


@contextmanager
def page_inference(use_gpu):
    """Keep device selection and measurements local to each OCR task."""
    stats = PageInference(use_gpu)
    token = _active_page.set(stats)
    try:
        yield stats
    finally:
        _active_page.reset(token)


@lru_cache(maxsize=1)
def _load(assets, use_gpu=False):
    directory = assets / "baberu"
    for remote, (size, digest) in ARTIFACTS.items():
        path = directory / Path(remote).name
        if not path.is_file() or path.stat().st_size != size or _digest(path) != digest:
            raise ValueError("Baberu-Dateien fehlen oder sind beschädigt. Bitte Baberu einrichten.")
    runtime = _runtime()
    options = runtime.SessionOptions()
    options.intra_op_num_threads = min(3, os.cpu_count() or 1)
    options.inter_op_num_threads = 1
    # The encoder runs once per crop. Transferring decoder state for every
    # character is slower than keeping both decoder sessions on the CPU.
    vision = ocr_runtime.session(directory / PATHS[0], 3, use_gpu)
    engines = (vision, *(runtime.InferenceSession(str(directory / name), options, providers=["CPUExecutionProvider"])
                          for name in PATHS[1:3]))
    charset = json.loads((directory / PATHS[3]).read_text(encoding="utf-8"))
    return engines, charset


class ReadText(str):
    """Recognized text plus the weakest decoded character's score margin (not a probability)."""

    def __new__(cls, text, margin=0.0):
        result = super().__new__(cls, text)
        result.margin = margin
        return result


def read(image, assets, *, cpu=False):
    """Read one existing crop; localization is kept separate."""
    stats = _active_page.get()
    start = perf_counter()
    (vision, prime, advance), alphabet = _load(assets, use_gpu=bool(stats and stats.use_gpu and not cpu))
    rgb = np.asarray(image.convert("RGB").resize((224, 224), Image.Resampling.BICUBIC), np.float32)
    tensor = ((rgb / 255.0 - MEAN) / STD).transpose(2, 0, 1)[None]
    embedding, = vision.run(["vision_embeds"], {"pixel_values": tensor})
    predictions = prime.run(None, {"vision_embeds": embedding, "input_ids": np.array([[1]], dtype=np.int64)})
    sequence, used, margins = [], {1}, []
    repeat, last = 0, 0
    valid = True
    position = embedding.shape[1] + 1
    for step in range(256):
        scores = predictions[0][0, -1].astype(np.float64)
        ids = list(used)
        scores[ids] = np.where(scores[ids] < 0, scores[ids] * 1.2, scores[ids] / 1.2)
        if last >= 4 and repeat >= 12:
            character = alphabet[last - 4]
            cap = 12 if character and character not in "ーｰ〜~" and unicodedata.category(character[0])[0] in "LN" else 16
            if repeat >= cap:
                scores[last] = -np.inf
        index = int(np.argmax(scores))
        if index == 2:
            margins.append(float(scores[index] - np.partition(scores, -2)[-2]))
            break
        if 4 <= index < len(alphabet) + 4 and alphabet[index - 4].strip():
            margins.append(float(scores[index] - np.partition(scores, -2)[-2]))
        if not 4 <= index < len(alphabet) + 4:
            valid = False
        sequence.append(index)
        used.add(index)
        repeat = repeat + 1 if index == last else 1
        last = index
        if step == 255:
            break
        feed = {"input_ids": np.array([[index]], dtype=np.int64),
                "position_ids": np.array([[position]], dtype=np.int64)}
        feed.update(zip(CACHE_KEYS, predictions[1:], strict=True))
        predictions = advance.run(None, feed)
        position += 1
    text = "".join(alphabet[index - 4] for index in sequence if 4 <= index < len(alphabet) + 4).strip()
    if stats is not None:
        stats.reads += 1
        stats.elapsed += perf_counter() - start
        stats.backend = vision.backend if stats.backend in (None, vision.backend) else "mixed"
    return ReadText(text, min(margins, default=0.0) if valid and step < 255 else 0.0)


def read_box(image, box, assets):
    x, y, w, h = box
    bounds = (max(0, x), max(0, y), min(image.width, x+w), min(image.height, y+h))
    if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
        raise ValueError("Der Rahmen liegt außerhalb des Bilds.")
    return read(image.crop(bounds), assets)

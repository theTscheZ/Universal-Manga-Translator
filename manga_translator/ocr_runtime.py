"""Optional, isolated CUDA runtime for the Koharu OCR detector."""

import importlib
import os
import platform
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path
from threading import RLock


CPU = "CPUExecutionProvider"
CUDA = "CUDAExecutionProvider"
ASSETS = Path(__file__).resolve().parents[1] / ".assets"
_RUNTIME_LOCK = RLock()
_CUDA_DLL_HANDLES = []
PACKAGES = (
    "onnxruntime-gpu==1.24.4",
    "nvidia-cuda-runtime-cu12==12.9.79", "nvidia-cuda-nvrtc-cu12==12.9.86",
    "nvidia-cublas-cu12==12.9.2.10", "nvidia-cudnn-cu12==9.29.0.40",
    "nvidia-cufft-cu12==11.4.1.4", "nvidia-curand-cu12==10.3.10.19",
)


def backend_label(analysis):
    """Only show engines that actually ran on this page."""
    devices = {"cuda": "CUDA", "cpu": "CPU", "mixed": "CUDA → CPU"}
    return " · ".join(f"{name} {devices[value]}" for name, key in
                      (("Koharu", "koharu_backend"), ("Baberu-Bild", "baberu_backend"))
                      if (value := analysis.get(key)) in devices)


def supported():
    return os.name == "nt" and platform.machine().casefold() in {"amd64", "x86_64"}


def bundle():
    return ASSETS / f"ocr-cuda-{sys.implementation.cache_tag}"


def installed():
    return (bundle() / ".ready").is_file()


def runtime():
    with _RUNTIME_LOCK:
        # Keep the regular CPU installation intact. Both distributions use
        # the same Python module name and must not be mixed in one process.
        if supported() and installed() and "onnxruntime" not in sys.modules:
            target = str(bundle())
            if target not in sys.path:
                sys.path.insert(0, target)
            try:
                return importlib.import_module("onnxruntime")
            except (ImportError, OSError):
                sys.path.remove(target)
                for name in tuple(sys.modules):
                    if name == "onnxruntime" or name.startswith("onnxruntime."):
                        sys.modules.pop(name, None)
        return importlib.import_module("onnxruntime")


def _register_bundle_dlls():
    """Expose CUDA's lazily loaded cuDNN engines to this Windows process."""
    with _RUNTIME_LOCK:
        if _CUDA_DLL_HANDLES:
            return
        directories = sorted(str(path.resolve()) for path in (bundle() / "nvidia").glob("*/bin")
                             if path.is_dir())
        handles = []
        try:
            for directory in directories:
                handles.append(os.add_dll_directory(directory))
        except OSError:
            for handle in handles:
                handle.close()
            raise
        if not handles:
            return
        _CUDA_DLL_HANDLES.extend(handles)
        # cuDNN loads some plugins by filename during the first convolution,
        # not when ORT preloads the top-level libraries. Its native search
        # also needs these wheel directories on this process's PATH.
        entries = directories + os.environ.get("PATH", "").split(os.pathsep)
        os.environ["PATH"] = os.pathsep.join(dict.fromkeys(entry for entry in entries if entry))


@lru_cache(maxsize=1)
def _prepare_cuda():
    active = runtime()
    if CUDA not in active.get_available_providers():
        return False
    if os.name == "nt":
        try:
            use_bundle = installed()
            if use_bundle:
                _register_bundle_dlls()
            if hasattr(active, "preload_dlls"):
                # Empty string selects NVIDIA runtime wheels; driver stays system-provided.
                active.preload_dlls(directory="" if use_bundle else None)
        except (ImportError, OSError, RuntimeError, ValueError):
            return False
    return True


def session(path, threads, use_gpu, *, release_gpu_memory=False):
    return ModelSession(path, threads, use_gpu, release_gpu_memory=release_gpu_memory)


class ModelSession:
    """Retry once on CPU if CUDA fails to initialize or process a page."""

    def __init__(self, path, threads, use_gpu, *, release_gpu_memory=False):
        self._runtime = runtime()
        self._path, self._threads = path, threads
        self._release_gpu_memory = release_gpu_memory
        self._lock = RLock()
        self._gpu = False
        self._engine = None
        if use_gpu and _prepare_cuda():
            try:
                self._engine = self._new([CUDA, CPU])
                self._gpu = CUDA in self._engine.get_providers()
                if not self._gpu:
                    self._engine = None
            except Exception:
                # The CPU constructor below still raises genuine model errors.
                self._engine = None
        if self._engine is None:
            self._engine = self._new([CPU])

    def _new(self, providers):
        options = self._runtime.SessionOptions()
        options.intra_op_num_threads = min(self._threads, os.cpu_count() or 1)
        options.inter_op_num_threads = 1
        engine = self._runtime.InferenceSession(str(self._path), sess_options=options, providers=providers)
        engine.disable_fallback()
        return engine

    @property
    def backend(self):
        return "cuda" if self._gpu else "cpu"

    def run(self, names, feed):
        with self._lock:
            try:
                if self._gpu and self._release_gpu_memory:
                    # High-res Koharu's transient tensors can fill an 8 GB
                    # Windows card when ORT keeps the arena across pages.
                    options = self._runtime.RunOptions()
                    options.add_run_config_entry("memory.enable_memory_arena_shrinkage", "gpu:0")
                    return self._engine.run(names, feed, options)
                return self._engine.run(names, feed)
            except Exception:
                if not self._gpu:
                    raise
                self._engine = self._new([CPU])
                self._gpu = False
                return self._engine.run(names, feed)


def install(update):
    if not supported():
        raise ValueError("CUDA-Einrichtung ist für Windows x64 mit NVIDIA-GPU verfügbar.")
    if installed():
        return
    target = bundle()
    if target.exists():
        raise ValueError("CUDA-Ziel ist schon vorhanden, aber nicht vollständig eingerichtet.")
    target.parent.mkdir(parents=True, exist_ok=True)
    python = Path(sys.executable)
    if python.name.casefold() == "pythonw.exe":
        python = python.with_name("python.exe")
    update("Lade NVIDIA-Laufzeit (ca. 1,8 GB) …")
    with tempfile.TemporaryDirectory(prefix=".ocr-cuda-", dir=target.parent) as temp:
        stage = Path(temp) / "runtime"
        result = subprocess.run(
            [str(python), "-m", "pip", "install", "--disable-pip-version-check", "--only-binary=:all:",
             "--no-deps", "--no-cache-dir", "--target", str(stage), *PACKAGES], capture_output=True,
            timeout=3600, check=False, creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:
            detail = result.stderr.decode("utf-8", "replace").strip().splitlines()
            raise ValueError("NVIDIA-Laufzeit konnte nicht installiert werden."
                             + (f" {detail[-1]}" if detail else ""))
        update("Prüfe NVIDIA-Laufzeit …")
        result = subprocess.run(
            [str(python), "-c",
             "import sys; sys.path.insert(0, sys.argv[1]); import onnxruntime as ort; "
             "sys.exit(0 if 'CUDAExecutionProvider' in ort.get_available_providers() else 1)", str(stage)],
            capture_output=True, timeout=60, check=False, creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:
            raise ValueError("Die installierte ONNX-Laufzeit stellt CUDA nicht bereit.")
        (stage / ".ready").touch()
        try:
            stage.rename(target)
        except OSError:
            if not installed():
                raise

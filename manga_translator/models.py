"""Discover local hardware and install an optional Ollama model on Windows."""

import ctypes
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

from .context import Ollama, _NoRedirect


BASE_URL = "http://127.0.0.1:11434"
MODEL_SIZES = {"gemma3:4b": "ca. 3,3 GB", "gemma3:12b": "ca. 8,1 GB",
               "qwen3:4b": "ca. 2,5 GB", "qwen3:8b": "ca. 5,2 GB"}
CLIENT = build_opener(ProxyHandler({}), _NoRedirect())
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def memory_gib():
    if os.name == "nt":
        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                        *[(name, ctypes.c_uint64) for name in
                          ("total", "available", "page", "page_available", "virtual", "virtual_available", "extended")]]

        status = Status()
        status.length = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return status.total / 2**30
    elif hasattr(os, "sysconf"):
        try:
            return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2**30
        except (OSError, ValueError):
            pass
    return None


def recommend(ram):
    if ram is not None and ram >= 15:
        return "qwen3:8b"
    if ram is None or ram >= 7:
        return "qwen3:4b"
    return ""


def validate_model(model):
    if model and (not re.fullmatch(r"[A-Za-z0-9._:/-]+", model) or model.lower().endswith((":cloud", "-cloud"))):
        raise ValueError("Bitte einen Namen für ein lokales Ollama-Modell eingeben.")
    return model


def _find_executable():
    executable = shutil.which("ollama")
    if executable:
        return executable
    if os.name == "nt":
        for environment, subpath in (("LOCALAPPDATA", ("Programs", "Ollama")),
                                     ("ProgramFiles", ("Ollama",))):
            directory = os.environ.get(environment)
            if directory and (path := Path(directory, *subpath, "ollama.exe")).is_file():
                return str(path)
    return None


def _request(route, value=None, timeout=4, method=None):
    request = Request(BASE_URL + route, None if value is None else json.dumps(value).encode("utf-8"),
                      {"Content-Type": "application/json"}, method=method)
    return CLIENT.open(request, timeout=timeout)


def installed_model_details():
    with _request("/api/tags") as response:
        return json.load(response)["models"]


def installed_models():
    return [model["name"] for model in installed_model_details()]


def remove_model(name):
    validate_model(name)
    if not name or name not in installed_models():
        raise ValueError("Dieses Ollama-Modell ist nicht mehr installiert.")
    with _request("/api/delete", {"model": name}, timeout=30, method="DELETE"):
        pass
    if name in installed_models():
        raise RuntimeError("Ollama meldet das Modell weiterhin als installiert.")


def ensure_server(install=False):
    try:
        return installed_models()
    except (OSError, URLError):
        pass
    executable = _find_executable()
    if not executable and install and os.name == "nt":
        winget = shutil.which("winget")
        if not winget:
            raise RuntimeError("WinGet fehlt. Installiere Ollama über ollama.com/download.")
        subprocess.run(
            [winget, "install", "--id", "Ollama.Ollama", "--exact", "--source", "winget", "--silent",
             "--disable-interactivity", "--accept-package-agreements", "--accept-source-agreements"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW, check=True, timeout=900,
        )
        executable = _find_executable()
    if not executable:
        raise RuntimeError("Ollama fehlt. Öffne in der App die Einstellungen und wähle „Modell einrichten“.")
    subprocess.Popen([executable, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=NO_WINDOW | getattr(subprocess, "DETACHED_PROCESS", 0),
                     start_new_session=os.name != "nt",
                     env={**os.environ, "OLLAMA_HOST": "127.0.0.1:11434"})
    for _ in range(30):
        try:
            return installed_models()
        except (OSError, URLError):
            time.sleep(0.5)
    raise RuntimeError("Der lokale Ollama-Dienst konnte nicht gestartet werden.")


def pull(model, update):
    validate_model(model)
    if not model:
        raise ValueError("Bitte ein Modell auswählen.")
    update("Starte Ollama …")
    available = ensure_server(install=True)
    if model in available:
        return
    try:
        finished = False
        with _request("/api/pull", {"model": model, "stream": True}, timeout=180) as response:
            for line in response:
                item = json.loads(line)
                if item.get("error"):
                    raise RuntimeError(item["error"])
                status = item.get("status", "Modell wird geladen")
                if item.get("total"):
                    percent = min(100, int(100 * item.get("completed", 0) / item["total"]))
                    update(f"Modell wird geladen · {percent} %")
                elif status != "success":
                    update(status)
                finished = status == "success"
        if not finished or model not in installed_models():
            raise RuntimeError("Der Download wurde nicht vollständig bestätigt.")
    except (OSError, ValueError) as error:
        raise RuntimeError(f"Modell konnte nicht geladen werden: {error}") from error


def test_model(model):
    validate_model(model)
    if model not in ensure_server():
        raise ValueError("Dieses Modell ist noch nicht installiert.")
    return Ollama(BASE_URL, model).translate("en", ["The lantern is still burning."], {})[0]

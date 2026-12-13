"""List and remove known local model downloads without starting a download."""

from dataclasses import dataclass
from pathlib import Path
from stat import FILE_ATTRIBUTE_REPARSE_POINT, S_ISREG
import shutil

from . import baberu, detector, koharu, models


@dataclass(frozen=True)
class Download:
    key: str
    name: str
    kind: str
    size: int
    restore: str


def _linked(path):
    attrs = getattr(path.lstat(), "st_file_attributes", 0)
    return path.is_symlink() or bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT)


def _safe_path(root, relative):
    """Reject symlinks and Windows junctions, including intermediate directories."""
    if _linked(root):
        raise ValueError(f"Verknüpfter Modellordner wird nicht verwaltet: {root.name}")
    current = root.resolve(strict=True)
    for part in relative.parts:
        current /= part
        try:
            linked = _linked(current)
        except FileNotFoundError:
            continue
        if linked:
            raise ValueError(f"Verknüpfte Modelldatei wird nicht verwaltet: {relative}")
    return current


def _catalog(assets):
    yield "baberu", "Baberu", "Texterkennung", "Einstellungen → Baberu einrichten", assets, (
        tuple(Path("baberu", filename) for filename in baberu.PATHS)), False
    yield "koharu", koharu.LABEL, "Textdetektor", "Einstellungen → Detektor einrichten", assets, (
        koharu.model_path(assets).relative_to(assets),), False
    yield "comic", "Comic-Textdetektor", "Textdetektor", "Einstellungen → Detektor einrichten", assets, (
        detector.model_path(assets).relative_to(assets),), False
    for pair in ("en-de", "ja-en", "ko-en", "zh-en"):
        yield f"bergamot:{pair}", f"Bergamot · {pair.upper()}", "Übersetzung", "setup.cmd (Bergamot)", assets.parent, (
            Path("node_modules", "@langle", f"mt-{pair}"),), True


def _present(root, relatives, package):
    if not root.is_dir():
        return []
    paths = []
    for relative in relatives:
        path = _safe_path(root, relative)
        if package and path.is_dir():
            paths.append(path)
        elif not package and path.exists() and S_ISREG(path.lstat().st_mode):
            paths.append(path)
    return paths


def list_downloads(assets):
    items, notices = [], []
    for key, name, kind, restore, root, relatives, package in _catalog(assets):
        try:
            paths = _present(root, relatives, package)
            if paths:
                size = sum(path.stat().st_size for path in paths) if not package else sum(
                    file.lstat().st_size for directory in paths for file in directory.rglob("*")
                    if S_ISREG(file.lstat().st_mode))
                items.append(Download(key, name, kind, size, restore))
        except (OSError, ValueError):
            notices.append(f"{name} nicht geprüft.")
    try:
        for record in models.installed_model_details():
            name = record.get("name", "")
            try:
                if not name or record.get("remote_host") or record.get("remote_model"):
                    continue
                models.validate_model(name)
                size = max(0, int(record.get("size") or 0))
            except (TypeError, ValueError):
                continue
            items.append(Download(f"ollama:{name}", name, "Ollama (systemweit geteilt)", size,
                                  "Einstellungen → Modell einrichten bzw. Lokalen OCR-Check einrichten"))
    except (OSError, ValueError, TypeError, KeyError):
        notices.append("Ollama antwortet nicht. Lokale App-Modelle sind trotzdem sichtbar.")
    return items, " ".join(notices)


def remove_download(assets, key):
    if key.startswith("ollama:"):
        models.remove_model(key.removeprefix("ollama:"))
        return
    for identifier, _, _, _, root, relatives, package in _catalog(assets):
        if identifier == key:
            paths = _present(root, relatives, package)
            if not paths:
                raise ValueError("Dieses Modell ist nicht mehr vorhanden.")
            for path in paths:
                if package:
                    shutil.rmtree(path)
                else:
                    path.unlink()
            if key == "baberu":
                baberu._load.cache_clear()
            elif key == "koharu":
                koharu._load.cache_clear()
            elif key == "comic":
                detector._load.cache_clear()
            return
    raise ValueError("Unbekanntes Modell.")

"""Public manga provider interfaces and the official MangaDex client."""

import io
import json
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID

from PIL import Image


LANGUAGES = {"de": "Deutsch", "en": "Englisch", "ja": "Japanisch", "ja-ro": "Japanisch (lateinisch)",
             "ko": "Koreanisch", "zh": "Chinesisch", "zh-hk": "Chinesisch (traditionell)"}
OCR_LANGUAGES = {"en": "en", "ja": "ja", "ko": "ko", "zh": "zh", "zh-hk": "zh"}


@dataclass(frozen=True)
class Manga:
    id: str
    title: str
    description: str
    cover: str | None
    language: str


@dataclass(frozen=True)
class Chapter:
    id: str
    manga: str
    number: str
    volume: str
    title: str
    language: str
    pages: int
    external: bool

    @property
    def label(self):
        heading = f"Kapitel {self.number}" if self.number else "Sonderkapitel"
        return f"{heading} · {self.title}" if self.title else heading


class Provider(Protocol):
    def search(self, title: str) -> list[Manga]: ...
    def resolve(self, link: str) -> tuple[Manga, Chapter | None]: ...
    def chapters(self, manga: str) -> list[Chapter]: ...
    def cover(self, manga: Manga) -> bytes | None: ...
    def download(self, chapter: str, folder: Path, update, active) -> bool: ...


def chapter_number(value):
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value or ""):
        return Decimal(value)
    return None


def _identifier(value):
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError) as error:
        raise ValueError("MangaDex-Link oder API-Antwort enthält eine ungültige ID.") from error


def _localized(values):
    return next((values[lang] for lang in ("de", "en", "ja-ro", "ja") if values.get(lang)),
                next(iter(values.values()), ""))


def _known_host(host):
    return host in {"api.mangadex.org", "uploads.mangadex.org"} or (
        host is not None and host.endswith(".mangadex.network")
    )


def _secure_url(url):
    address = urlsplit(url)
    return address.scheme == "https" and _known_host(address.hostname) and not address.username and not address.password


class _MangaDexRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, url):
        if not _secure_url(url):
            raise RuntimeError("MangaDex lieferte eine unerwartete Weiterleitung.")
        return super().redirect_request(request, response, code, message, headers, url)


class MangaDex:
    id = "mangadex"
    api = "https://api.mangadex.org"
    cover_base = "https://uploads.mangadex.org/covers"
    _request_lock = threading.Lock()
    _last_request = 0.0

    def __init__(self):
        self.opener = build_opener(_MangaDexRedirects())
        self.reporting_available = True

    def _get(self, url, maximum, telemetry=None):
        if not _secure_url(url):
            raise RuntimeError("MangaDex lieferte eine unerwartete Downloadadresse.")
        for attempt in range(3):
            with self._request_lock:
                time.sleep(max(0, 0.45 - (time.monotonic() - MangaDex._last_request)))
                MangaDex._last_request = time.monotonic()
            request = Request(url, headers={"User-Agent": "UniversalMangaTranslator/0.3 (local desktop)"})
            try:
                with self.opener.open(request, timeout=25) as response:
                    body = response.read(maximum + 1)
                    if telemetry is not None:
                        telemetry["cached"] = (response.headers.get("X-Cache") or "").upper().startswith("HIT")
                if len(body) > maximum:
                    raise RuntimeError("Antwort von MangaDex überschreitet die erlaubte Dateigröße.")
                return body
            except HTTPError as error:
                if error.code == 429 and attempt < 2:
                    delay = (error.headers.get("Retry-After") or "").strip()
                    try:
                        seconds = (int(delay) if delay.isdecimal() else
                                   (parsedate_to_datetime(delay) - datetime.now(timezone.utc)).total_seconds())
                    except (ValueError, TypeError, OverflowError):
                        seconds = 3
                    if seconds > 60:
                        raise RuntimeError("MangaDex hat das Anfragelimit erreicht. Versuche es später erneut.") from error
                    time.sleep(max(1, seconds))
                    continue
                if error.code >= 500 and attempt < 2:
                    time.sleep(2**attempt)
                    continue
                raise RuntimeError(f"MangaDex meldet HTTP {error.code}.") from error
            except (URLError, TimeoutError) as error:
                if attempt < 2 and "403" not in str(error):
                    time.sleep(2**attempt)
                    continue
                raise RuntimeError(f"MangaDex ist nicht erreichbar: {error.reason if isinstance(error, URLError) else error}") from error

    def _image(self, url):
        if not (urlsplit(url).hostname or "").endswith(".mangadex.network"):
            return self._get(url, 45 * 1024**2)
        telemetry = {"url": url, "success": False, "cached": False, "bytes": 0}
        started = time.monotonic()
        try:
            body = self._get(url, 45 * 1024**2, telemetry)
            telemetry.update(success=True, bytes=len(body))
            return body
        finally:
            if self.reporting_available:
                telemetry["duration"] = round((time.monotonic() - started) * 1000)
                request = Request("https://api.mangadex.network/report", json.dumps(telemetry).encode(),
                                  {"Content-Type": "application/json",
                                   "User-Agent": "UniversalMangaTranslator/0.3 (local desktop)"})
                try:
                    with self.opener.open(request, timeout=2):
                        pass
                except (OSError, RuntimeError):
                    self.reporting_available = False

    def _json(self, route, **parameters):
        query = urlencode(parameters, doseq=True)
        suffix = "?" + query if query else ""
        data = json.loads(self._get(f"{self.api}/{route}{suffix}", 8 * 1024**2))
        if not isinstance(data, dict) or data.get("result") != "ok":
            raise RuntimeError("MangaDex hat die Anfrage nicht abgeschlossen.")
        return data

    @staticmethod
    def _manga(document):
        attributes = document["attributes"]
        cover = next((item.get("attributes", {}).get("fileName") for item in document["relationships"]
                      if item["type"] == "cover_art"), None)
        manga_id = _identifier(document["id"])
        return Manga(manga_id, _localized(attributes.get("title", {})) or manga_id,
                     _localized(attributes.get("description", {})), cover, attributes.get("originalLanguage", ""))

    @staticmethod
    def _chapter(document):
        attributes = document["attributes"]
        manga = next((item["id"] for item in document["relationships"] if item["type"] == "manga"), None)
        return Chapter(_identifier(document["id"]), _identifier(manga), attributes.get("chapter") or "",
                       attributes.get("volume") or "", attributes.get("title") or "",
                       attributes.get("translatedLanguage") or "", attributes.get("pages") or 0,
                       bool(attributes.get("externalUrl")))

    def search(self, title):
        data = self._json("manga", title=title, limit=30, **{"includes[]": "cover_art", "order[relevance]": "desc"})
        return [self._manga(item) for item in data["data"]]

    def _manga_by_id(self, manga):
        return self._manga(self._json(f"manga/{manga}", **{"includes[]": "cover_art"})["data"])

    def resolve(self, link):
        url = urlsplit(link)
        if url.scheme != "https" or url.hostname not in {"mangadex.org", "www.mangadex.org"} or url.username or url.password:
            raise ValueError("Unterstützt werden HTTPS-Titel- und Kapitellinks von mangadex.org.")
        parts = url.path.strip("/").split("/")
        if len(parts) < 2 or parts[0] not in {"title", "chapter"}:
            raise ValueError("Bitte einen MangaDex-Titel- oder Kapitellink einfügen.")
        target = _identifier(parts[1])
        if parts[0] == "title":
            return self._manga_by_id(target), None
        chapter = self._chapter(self._json(f"chapter/{target}")["data"])
        return self._manga_by_id(chapter.manga), chapter

    def chapters(self, manga):
        chapters = []
        offset = 0
        while True:
            batch = self._json(f"manga/{_identifier(manga)}/feed", limit=100, offset=offset,
                               **{"order[chapter]": "asc"})
            data = batch["data"]
            chapters.extend(self._chapter(item) for item in data)
            offset += len(data)
            if not data or offset >= batch["total"]:
                return list({chapter.id: chapter for chapter in chapters}.values())

    def cover(self, manga):
        if not manga.cover or not re.fullmatch(r"[A-Za-z0-9._-]+", manga.cover):
            return None
        return self._get(f"{self.cover_base}/{_identifier(manga.id)}/{quote(manga.cover)}.256.jpg", 4 * 1024**2)

    @staticmethod
    def _page_paths(folder, names):
        expected = []
        for index, name in enumerate(names, 1):
            extension = Path(name).suffix.casefold()
            if not re.fullmatch(r"[A-Za-z0-9._-]+", name) or extension not in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
                raise RuntimeError("Unbekanntes Format in der MangaDex-Seitenliste.")
            expected.append((folder / f"{index:04d}{extension}", name))
        return expected

    def download(self, chapter, folder, update, active):
        folder.mkdir(parents=True, exist_ok=True)
        if not active():
            return False
        marker = folder / ".mangadex-pages.json"
        saved = json.loads(marker.read_text(encoding="utf-8")) if marker.is_file() else None
        if saved:
            cached = self._page_paths(folder, saved[1])
            if cached and all(path.is_file() for path, _ in cached):
                update(len(cached), len(cached), "Aus lokalem Cache")
                return active()

        data = self._json(f"at-home/server/{_identifier(chapter)}")
        chapter_data = data["chapter"]
        image_names = chapter_data["data"]
        version = chapter_data["hash"]
        if not image_names or not re.fullmatch(r"[A-Fa-f0-9]+", version):
            raise RuntimeError("Für dieses Kapitel sind auf MangaDex keine Seiten verfügbar.")
        source = data["baseUrl"].rstrip("/")
        expected = self._page_paths(folder, image_names)
        identity = [version, image_names]
        if saved is not None and saved != identity:
            raise RuntimeError("MangaDex hat die Seitenliste geändert. Bitte mit neuem Ziel erneut einreihen.")
        if saved is None:
            temporary = marker.with_suffix(".tmp")
            temporary.write_text(json.dumps(identity), encoding="utf-8")
            temporary.replace(marker)
        for index, (path, name) in enumerate(expected, 1):
            if not active():
                return False
            if not path.is_file():
                payload = self._image(f"{source}/data/{version}/{quote(name)}")
                with Image.open(io.BytesIO(payload)) as page:
                    page.verify()
                temporary = path.with_suffix(".part")
                temporary.write_bytes(payload)
                temporary.replace(path)
            update(index, len(expected), path.name)
        return True


PROVIDERS = {MangaDex.id: MangaDex}

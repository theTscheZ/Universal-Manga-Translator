"""Publish an explicitly selected app export to a private per-user catalog."""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import json
import os
import re
import sys
import uuid
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .exports import published_pdf
from .jobs import Queue, default_queue
from .pdf_upload import optimized_pdf
from .safe_unlink import file_stamp


class CloudCatalogError(RuntimeError):
    """A user-facing message that never includes credentials or server bodies."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _request(label, url, *, method="GET", headers=None, value=None, stream=None):
    if value is not None and stream is not None:
        raise ValueError("JSON and a stream are mutually exclusive.")
    headers = dict(headers or {})
    body = stream
    if value is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
    req = Request(url, data=body, headers=headers, method=method)
    try:
        with build_opener(_NoRedirect()).open(req, timeout=90) as response:
            raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise CloudCatalogError(f"{label}: Antwort ist zu groß.")
            return json.loads(raw) if raw else None
    except HTTPError as error:
        if label == "Supabase-Anmeldung":
            try:
                reply = json.loads(error.read(4096))
                code = reply.get("error_code") or reply.get("code")
            except (OSError, ValueError, AttributeError):
                code = None
            hint = {
                "invalid_credentials": "E-Mail oder App-Passwort stimmt nicht. Nicht den B2-Schlüssel eingeben.",
                "email_not_confirmed": "Der App-Benutzer hat seine E-Mail noch nicht bestätigt.",
                "over_request_rate_limit": "Zu viele Versuche. Bitte später erneut versuchen.",
            }.get(code) if isinstance(code, str) else None
            if hint:
                raise CloudCatalogError(f"{label}: {hint}") from None
        raise CloudCatalogError(f"{label}: HTTP {error.code}.") from None
    except (OSError, URLError, ValueError):
        raise CloudCatalogError(f"{label}: keine gültige Serverantwort.") from None


def _origin(url, suffix):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.netloc != parsed.hostname
            or not parsed.hostname.endswith(suffix) or parsed.path not in ("", "/")
            or parsed.query or parsed.fragment):
        raise CloudCatalogError("Ungültige Adresse des Cloud-Dienstes.")
    return f"https://{parsed.hostname}"


def _upload_url(url, bucket):
    error = "Backblaze lieferte keine gültige Upload-Adresse."
    try:
        parsed = urlsplit(url)
        query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
    except (TypeError, ValueError):
        raise CloudCatalogError(error) from None
    # The Native API is on backblazeb2.com, but upload pods also live on
    # backblaze.com. Accept only the pod hosts, not the whole parent domain.
    if (parsed.scheme != "https" or parsed.netloc != parsed.hostname
            or not re.fullmatch(r"pod-[0-9]+-[0-9]+-[0-9]+[.]backblaze(?:b2)?[.]com", parsed.hostname or "")
            or parsed.fragment):
        raise CloudCatalogError(error)
    endpoint = "/b2api/v4/b2_upload_file"
    # Backblaze returns both v4 forms; both must refer to the requested bucket.
    def valid_ticket(ticket):
        return bool(re.fullmatch(r"[a-zA-Z0-9_]+", ticket))

    if parsed.path == endpoint:
        tokens = query.get("cvt", [])
        valid = query.get("bucket") == [bucket] and len(tokens) == 1 and valid_ticket(tokens[0])
    else:
        path_bucket, separator, ticket = parsed.path.removeprefix(endpoint + "/").partition("/")
        valid = (parsed.path.startswith(endpoint + "/") and not parsed.query
                 and separator and path_bucket == bucket and valid_ticket(ticket))
    if not valid:
        raise CloudCatalogError(error)
    return url


def _id(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def _digests(path):
    sha256, sha1 = hashlib.sha256(), hashlib.sha1()
    size = 0
    with path.open("rb") as file:
        while chunk := file.read(1024 * 1024):
            sha256.update(chunk)
            sha1.update(chunk)
            size += len(chunk)
    return size, sha256.hexdigest(), sha1.hexdigest()


class Catalog:
    table = "/rest/v1/manga_catalog_chapters"

    def __init__(self, base, key, email, password, request=_request):
        self.base = _origin(base, ".supabase.co")
        if not key.startswith("sb_publishable_"):
            raise CloudCatalogError("Nutze den Publishable Key, keinen Admin- oder Secret Key.")
        self.request = request
        self.headers = {"apikey": key}
        result = self.request("Supabase-Anmeldung", self.base + "/auth/v1/token?grant_type=password",
                              method="POST", headers=self.headers, value={"email": email, "password": password})
        try:
            self.owner = str(uuid.UUID(result["user"]["id"]))
            token = result["access_token"]
            if not isinstance(token, str) or not token or re.search(r"\s", token):
                raise ValueError
        except (KeyError, ValueError, TypeError, AttributeError):
            raise CloudCatalogError("Supabase hat keinen gültigen Benutzer bestätigt.") from None
        self.headers["Authorization"] = f"Bearer {token}"

    def _select(self, **params):
        rows = self.request("Supabase-Katalog", self.base + self.table + "?" + urlencode(params),
                            headers=self.headers)
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise CloudCatalogError("Supabase hat keine gültigen Katalogdaten geliefert.")
        return rows

    def check(self):
        self._select(select="chapter_key", limit="1")

    def get(self, chapter_key):
        rows = self._select(select="chapter_key,source_sha256,pdf_sha256,file_bytes,b2_file_id,b2_object_key",
                            chapter_key="eq." + chapter_key, limit="1")
        return rows[0] if rows else None

    def save(self, data):
        url = self.base + self.table + "?" + urlencode({"on_conflict": "owner_id,chapter_key"})
        rows = self.request("Katalogeintrag speichern", url, method="POST",
                            headers={**self.headers, "Prefer": "resolution=merge-duplicates,return=representation"},
                            value=data)
        if (not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict)
                or any(rows[0].get(field) != data[field] for field in
                       ("owner_id", "chapter_key", "b2_file_id", "pdf_sha256"))):
            raise CloudCatalogError("Supabase hat den gespeicherten Katalogeintrag nicht bestätigt.")


class B2:
    def __init__(self, bucket, key_id, key, request=_request):
        self.request = request
        encoded = base64.b64encode(f"{key_id}:{key}".encode()).decode("ascii")
        result = self.request("B2-Anmeldung", "https://api.backblazeb2.com/b2api/v4/b2_authorize_account",
                              headers={"Authorization": f"Basic {encoded}"})
        try:
            storage = result["apiInfo"]["storageApi"]
            self.base = _origin(storage["apiUrl"], ".backblazeb2.com")
            self.headers = {"Authorization": result["authorizationToken"]}
            self.account = result["accountId"]
            allowed = storage["allowed"]
            scope = allowed["buckets"]
            self.prefix = allowed.get("namePrefix") or ""
            if len(scope) != 1 or scope[0]["name"] != bucket:
                raise CloudCatalogError("Der B2-Schlüssel muss auf genau den gewählten privaten Bucket beschränkt sein.")
            self.bucket_id = scope[0]["id"]
            self.capabilities = set(allowed["capabilities"])
            if not {"listBuckets", "listFiles", "writeFiles"} <= self.capabilities:
                raise CloudCatalogError("Der B2-Uploadschlüssel braucht Zugriff zum Auflisten und Hochladen.")
        except (KeyError, ValueError, TypeError, AttributeError):
            raise CloudCatalogError("Backblaze hat keinen gültigen, auf einen Bucket beschränkten Zugang bestätigt.") from None
        buckets = self._call("b2_list_buckets", accountId=self.account, bucketId=self.bucket_id)
        found = buckets.get("buckets", []) if isinstance(buckets, dict) else []
        if not isinstance(found, list) or not any(isinstance(row, dict) and row.get("bucketId") == self.bucket_id
                                                   and row.get("bucketType") == "allPrivate" for row in found):
            raise CloudCatalogError("Uploads sind nur in einen bestätigten privaten B2-Bucket möglich.")

    def _call(self, name, **params):
        return self.request(name, self.base + "/b2api/v4/" + name, method="POST", headers=self.headers, value=params)

    def find(self, object_key):
        if not object_key.startswith(self.prefix):
            raise CloudCatalogError("Der B2-Schlüssel erlaubt diesen Dateipfad nicht.")
        result = self._call("b2_list_file_names", bucketId=self.bucket_id, prefix=object_key, maxFileCount=1)
        if not isinstance(result, dict) or not isinstance(result.get("files"), list):
            raise CloudCatalogError("Backblaze konnte die vorhandenen Dateien nicht prüfen.")
        return next((item for item in result["files"] if isinstance(item, dict)
                     and item.get("fileName") == object_key), None)

    def upload(self, path, object_key, size, sha1):
        if existing := self.find(object_key):
            return self._verified(existing, object_key, size, sha1)
        slot = self._call("b2_get_upload_url", bucketId=self.bucket_id)
        if (not isinstance(slot, dict) or slot.get("bucketId") != self.bucket_id
                or not isinstance(slot.get("authorizationToken"), str) or not slot["authorizationToken"]
                or not isinstance(slot.get("uploadUrl"), str)):
            raise CloudCatalogError("Backblaze hat keinen gültigen Upload für den privaten Bucket bestätigt.")
        url = _upload_url(slot["uploadUrl"], self.bucket_id)
        with path.open("rb") as stream:
            reply = self.request("PDF zu B2 hochladen", url, method="POST", stream=stream, headers={
                "Authorization": slot["authorizationToken"], "Content-Length": str(size),
                "Content-Type": "application/pdf", "X-Bz-File-Name": quote(object_key, safe=""),
                "X-Bz-Content-Sha1": sha1,
            })
        return self._verified(reply, object_key, size, sha1)

    @staticmethod
    def _verified(item, object_key, size, sha1):
        if (not isinstance(item, dict) or item.get("fileName") != object_key or item.get("contentLength") != size
                or item.get("contentSha1") != sha1 or not isinstance(item.get("fileId"), str) or not item["fileId"]):
            raise CloudCatalogError("Backblaze hat Name, Größe und Prüfsumme der PDF nicht bestätigt.")
        return item["fileId"]


def load_export(database, identifier, *, expected_token=None):
    if not database.is_file():
        raise CloudCatalogError("Die lokale Warteschlange fehlt.")
    with Queue(database) as queue:
        row = dict(queue.get(identifier))
    if expected_token is not None and row["token"] != expected_token:
        raise CloudCatalogError("Der ausgewählte Auftrag wurde geändert. Wähle ihn erneut aus.")
    if row["status"] not in {"completed", "completed_with_warnings"}:
        raise CloudCatalogError("Warte, bis das Kapitel fertig als PDF exportiert ist.")
    settings = json.loads(row["settings"])
    if settings.get("replay_origin") is not None:
        raise CloudCatalogError("Alte Testkopien werden nicht als aktuelles Kapitel hochgeladen.")
    output = Path(row["output"])
    report_file = output / "report.json"
    try:
        file_stamp(report_file)
        report = json.loads(report_file.read_text(encoding="utf-8"))
        pdf = published_pdf(output, report)
        if report["job_token"] != row["token"] or not report["pages"] or pdf is None:
            raise ValueError
        stamp = file_stamp(pdf)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise CloudCatalogError("Das fertige PDF ist nicht eindeutig diesem Auftrag zugeordnet.") from None
    info = settings.get("catalog") or {}
    # Local CLI jobs can supply series metadata without a provider catalog.
    # Never substitute the integer context boundary for a provider's number.
    if not info and (series := (settings.get("series") or "").strip()):
        info = {"manga": series}
        if (chapter := settings.get("chapter")) is not None:
            info.update(chapter=f"Kapitel {chapter}", chapter_number=str(chapter))
    title = str(info.get("manga") or output.parent.name)[:200]
    label = str(info.get("chapter") or output.name)[:200]
    provider = str(info.get("provider") or "local")[:32]
    number = str(info.get("chapter_number") or "")[:32]
    manga_key = _id(provider, info.get("manga_id") or title.casefold())
    chapter_key = _id(manga_key, info.get("chapter_id") or number or label.casefold(), "de")
    return pdf, stamp, {
        "manga_title": title, "chapter_label": label, "chapter_number": number,
        "provider": provider, "source_chapter_id": info.get("chapter_id"), "language": "de",
        "manga_key": manga_key, "chapter_key": chapter_key, "page_count": len(report["pages"]),
        "pdf_name": pdf.name, "_pdf_lossless_compacted": report.get("pdf_lossless_compacted") is True,
    }


def publish(catalog, storage, pdf, stamp, info):
    info = dict(info)
    compacted = info.pop("_pdf_lossless_compacted", False)
    if file_stamp(pdf) != stamp:
        raise CloudCatalogError("Die PDF wurde geändert. Wähle die fertige Datei erneut aus.")
    original_size, source_sha, _ = _digests(pdf)
    saved = catalog.get(info["chapter_key"])
    if saved and saved.get("source_sha256") == source_sha:
        saved_sha = saved.get("pdf_sha256") or ""
        prefix = f"manga/{catalog.owner}/{info['chapter_key']}/"
        if re.fullmatch(r"[a-f0-9]{64}", saved_sha) and saved.get("b2_object_key") == prefix + saved_sha + ".pdf":
            existing = storage.find(saved["b2_object_key"])
            if (existing and existing.get("fileId") == saved.get("b2_file_id")
                    and existing.get("contentLength") == saved.get("file_bytes")):
                return None, original_size, saved["file_bytes"]
    with (nullcontext(pdf) if compacted else optimized_pdf(pdf)) as candidate:
        size, packed_sha, sha1 = _digests(candidate)
        object_key = f"manga/{catalog.owner}/{info['chapter_key']}/{packed_sha}.pdf"
        if file_stamp(pdf) != stamp:
            raise CloudCatalogError("Die PDF wurde während der Vorbereitung ersetzt.")
        file_id = storage.upload(candidate, object_key, size, sha1)
    if file_stamp(pdf) != stamp:
        raise CloudCatalogError("Die PDF wurde während des Uploads ersetzt. Der Katalog wurde nicht geändert.")
    catalog.save({**info, "owner_id": catalog.owner, "source_sha256": source_sha, "pdf_sha256": packed_sha,
                  "file_bytes": size, "b2_file_id": file_id, "b2_object_key": object_key,
                  "updated_at": datetime.now(timezone.utc).isoformat()})
    return file_id, original_size, size


def _secret(variable, prompt):
    if value := os.environ.get(variable):
        return value
    if not sys.stdin.isatty():
        raise CloudCatalogError("Starte den Befehl für die sichere Eingabe in einem Terminal.")
    return getpass.getpass(prompt)


def main():
    parser = argparse.ArgumentParser(description="Fertige Manga-PDFs in den privaten Online-Katalog übernehmen.")
    parser.add_argument("--supabase-url", default=os.environ.get("MANGA_SUPABASE_URL"))
    parser.add_argument("--supabase-key", default=os.environ.get("MANGA_SUPABASE_PUBLISHABLE_KEY"))
    parser.add_argument("--email", default=os.environ.get("MANGA_SUPABASE_EMAIL"))
    parser.add_argument("--b2-bucket", default=os.environ.get("MANGA_B2_BUCKET"))
    parser.add_argument("--b2-key-id", default=os.environ.get("MANGA_B2_KEY_ID"))
    parser.add_argument("--queue-file", type=Path, default=default_queue())
    cmds = parser.add_subparsers(dest="action", required=True)
    cmds.add_parser("check", help="Login, Leserechte des Katalogs und privaten B2-Bucket prüfen; lädt nichts hoch.")
    cmd = cmds.add_parser("publish", help="Ein ausgewähltes fertiges Kapitel veröffentlichen (privat).")
    cmd.add_argument("--job", type=int, required=True)
    args = parser.parse_args()
    if not all((args.supabase_url, args.supabase_key, args.email, args.b2_bucket, args.b2_key_id)):
        parser.error("Supabase-Projekt, Publishable Key, Login-E-Mail, B2-Bucket und Schlüssel-ID sind erforderlich.")
    try:
        if args.action == "publish":
            pdf, stamp, info = load_export(args.queue_file, args.job)
            print(f"Privater Upload: {info['manga_title']} · {info['chapter_label']}", flush=True)
        password = _secret("MANGA_SUPABASE_PASSWORD", "Supabase-App-Passwort: ")
        catalog = Catalog(args.supabase_url, args.supabase_key, args.email, password)
        del password
        catalog.check()
        secret = _secret("MANGA_B2_APP_KEY", "B2-Anwendungsschlüssel: ")
        storage = B2(args.b2_bucket, args.b2_key_id, secret)
        del secret
        if args.action == "check":
            print("Privater Katalog und B2-Bucket erreichbar. Keine Daten hochgeladen.")
        else:
            file_id, before, after = publish(catalog, storage, pdf, stamp, info)
            if file_id is None:
                print("Dieselbe PDF ist bereits im Katalog. Nichts erneut hochgeladen.")
            else:
                print(f"PDF und Katalog bestätigt. Upload: {after:,} statt {before:,} Bytes.")
        return 0
    except (CloudCatalogError, OSError, ValueError) as error:
        # Keep I/O problems separate from provider errors; don't print paths or credentials.
        print(str(error) if isinstance(error, CloudCatalogError) else "Der lokale Auftrag konnte nicht gelesen werden.",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

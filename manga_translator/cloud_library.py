"""Private desktop cloud profile, upload receipts, and optional post-export upload."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from .cloud_catalog import B2, Catalog, CloudCatalogError, load_export, publish
from .jobs import worker_lock
from .safe_unlink import file_stamp


PROFILE_FIELDS = ("supabase_url", "supabase_key", "email", "bucket", "key_id")
FINISHED = {"completed", "completed_with_warnings"}


def _dpapi(data, *, decrypt=False):
    """Encrypt for this Windows account. No plaintext fallback."""
    if os.name != "nt":
        raise CloudCatalogError("Cloud-Zugangsdaten können nur unter Windows für das Benutzerkonto gespeichert werden.")
    import ctypes as ct
    from ctypes import wintypes as wt

    class Blob(ct.Structure):
        _fields_ = [("length", wt.DWORD), ("data", ct.POINTER(ct.c_ubyte))]

    crypt = ct.WinDLL("crypt32", use_last_error=True)
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes = [ct.POINTER(Blob), ct.c_void_p, ct.POINTER(Blob), ct.c_void_p, ct.c_void_p,
                         wt.DWORD, ct.POINTER(Blob)]
    function.restype = wt.BOOL
    kernel.LocalFree.argtypes = [ct.c_void_p]
    kernel.LocalFree.restype = ct.c_void_p
    raw = (ct.c_ubyte * len(data)).from_buffer_copy(data)
    source, result = Blob(len(raw), raw), Blob()
    try:
        # CRYPTPROTECT_UI_FORBIDDEN; deliberately do not use LOCAL_MACHINE.
        if not function(ct.byref(source), None, None, None, None, 1, ct.byref(result)):
            raise CloudCatalogError("Windows konnte die gespeicherten Cloud-Zugangsdaten nicht verarbeiten.")
        return ct.string_at(result.data, result.length)
    finally:
        ct.memset(raw, 0, len(raw))
        if result.data:
            ct.memset(result.data, 0, result.length)
            kernel.LocalFree(result.data)


def _read(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", prefix=".tmp-", dir=path.parent, delete=False) as file:
            pending = Path(file.name)
            json.dump(value, file, ensure_ascii=False)
        pending.replace(path)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


class CloudLibrary:
    def __init__(self, queue_path):
        self.queue = Path(queue_path)
        self.profile_path = self.queue.parent / "cloud-profile.json"
        self.receipts = self.queue.parent / "cloud-receipts"

    def _profile(self):
        value = _read(self.profile_path)
        if value.get("version") == 1 and isinstance(value.get("protected"), str) and all(
                isinstance(value.get(key), str) and value[key] for key in PROFILE_FIELDS):
            return value
        return {}

    def settings(self):
        saved = self._profile()
        return {**{field: saved.get(field, "") for field in PROFILE_FIELDS},
                "configured": bool(saved), "auto_upload": saved.get("auto_upload") is True}

    @staticmethod
    def _credentials(profile):
        try:
            secret = json.loads(_dpapi(base64.b64decode(profile["protected"], validate=True), decrypt=True))
            if not isinstance(secret["password"], str) or not isinstance(secret["app_key"], str):
                raise ValueError
            return secret["password"], secret["app_key"]
        except (KeyError, ValueError, TypeError):
            raise CloudCatalogError("Speichere die Cloud-Zugangsdaten für dieses Windows-Konto erneut.") from None

    @staticmethod
    def _connect(profile, password, app_key):
        catalog = Catalog(profile["supabase_url"], profile["supabase_key"], profile["email"], password)
        catalog.check()
        storage = B2(profile["bucket"], profile["key_id"], app_key)
        return catalog, storage

    def save(self, values, password, app_key):
        public = {key: values.get(key, "").strip() for key in PROFILE_FIELDS}
        if not all(public.values()):
            raise CloudCatalogError("Fülle Projektadresse, Publishable Key, E-Mail, Bucket und keyID aus.")
        before = self._profile()
        same_target = all(public[field] == before.get(field) for field in PROFILE_FIELDS)
        if same_target and (not password or not app_key):
            old_password, old_key = self._credentials(before)
            password = password or old_password
            app_key = app_key or old_key
        if not password or not app_key:
            raise CloudCatalogError("Für dieses Ziel bitte App-Passwort und B2 Application Key eingeben.")
        protected = _dpapi(json.dumps({"password": password, "app_key": app_key}).encode())
        self._connect(public, password, app_key)
        _atomic_json(self.profile_path, {**public, "version": 1,
                                        "protected": base64.b64encode(protected).decode("ascii"),
                                        "auto_upload": same_target and before.get("auto_upload") is True})
        return self.settings()

    def set_auto(self, enabled):
        current = self._profile()
        if not current:
            raise CloudCatalogError("Richte zuerst den privaten Cloud-Zugang ein.")
        if enabled:
            self._credentials(current)
        _atomic_json(self.profile_path, {**current, "auto_upload": bool(enabled)})
        return self.settings()

    @staticmethod
    def _target(profile):
        return hashlib.sha256(json.dumps([profile[key] for key in PROFILE_FIELDS]).encode()).hexdigest()

    def _receipt(self, token):
        if not re.fullmatch(r"[a-f0-9]{32}", token):
            raise CloudCatalogError("Dieser Auftrag hat keine gültige Kennung.")
        return self.receipts / f"{token}.json"

    def statuses(self, jobs):
        profile = self._profile()
        target = self._target(profile) if profile else None
        result = {}
        for job in jobs:
            identifier = job["id"]
            settings = job.get("options", {})
            if job["status"] not in FINISHED or settings.get("replay_origin") is not None:
                result[identifier] = ""
                continue
            if target is None:
                result[identifier] = "Nicht verbunden"
                continue
            try:
                entry = _read(self._receipt(job["token"]))
                if entry.get("target") != target:
                    result[identifier] = "Nicht geprüft"
                    continue
                if entry.get("outcome") == "error":
                    result[identifier] = "Upload fehlgeschlagen"
                    continue
                name = entry.get("filename")
                if not isinstance(name, str) or Path(name).name != name or not name.lower().endswith(".pdf"):
                    result[identifier] = "Nicht geprüft"
                    continue
                same = list(file_stamp(Path(job["output"]) / name)) == entry.get("stamp")
                result[identifier] = "Online" if same else "Geändert"
            except (OSError, ValueError, CloudCatalogError):
                result[identifier] = "Geändert"
        return result

    def upload(self, ids, *, automatic=False):
        selected = tuple(dict.fromkeys(ids))
        uploaded, already, failed = [], [], []
        profile = self._profile()
        if automatic and profile.get("auto_upload") is not True:
            return uploaded, already, failed
        if not profile:
            raise CloudCatalogError("Richte zuerst den privaten Cloud-Zugang ein.")
        target = self._target(profile)
        from .jobs import Queue
        tokens = {}
        with Queue(self.queue) as queue:
            for identifier in selected:
                try:
                    tokens[identifier] = queue.get(identifier)["token"]
                except ValueError:
                    failed.append((identifier, "Dieser Auftrag existiert nicht mehr."))
        selected = tuple(tokens)
        if not selected:
            return uploaded, already, failed

        def failed_upload(identifier, error):
            message = str(error) if isinstance(error, CloudCatalogError) else "Der lokale Auftrag konnte nicht gelesen werden."
            failed.append((identifier, message))
            try:
                _atomic_json(self._receipt(tokens[identifier]), {"target": target, "outcome": "error"})
            except (OSError, ValueError, RuntimeError, sqlite3.Error):
                pass

        # A manual batch and the background chapter worker must not duplicate
        # an in-flight upload. Different library instances share this lock.
        lock = self.profile_path.with_suffix(".uploads")
        try:
            with worker_lock(lock):
                if automatic:
                    current = self._profile()
                    if current.get("auto_upload") is not True or self._target(current) != target:
                        return uploaded, already, failed
                try:
                    catalog, storage = self._connect(profile, *self._credentials(profile))
                except (CloudCatalogError, OSError, ValueError) as error:
                    for identifier in selected:
                        failed_upload(identifier, error)
                    return uploaded, already, failed
                for identifier in selected:
                    try:
                        token = tokens[identifier]
                        pdf, stamp, info = load_export(self.queue, identifier, expected_token=token)
                        file_id, before, after = publish(catalog, storage, pdf, stamp, info)
                        if file_stamp(pdf) != stamp:
                            raise CloudCatalogError("Die lokale PDF wurde während des Uploads ersetzt.")
                        _atomic_json(self._receipt(token), {"target": target, "outcome": "online",
                                                          "filename": pdf.name, "stamp": stamp,
                                                          "original_bytes": before, "online_bytes": after})
                        (uploaded if file_id is not None else already).append(identifier)
                    except (CloudCatalogError, OSError, ValueError, sqlite3.Error) as error:
                        failed_upload(identifier, error)
        except RuntimeError as error:
            if isinstance(error, CloudCatalogError):
                raise
            if not automatic:
                raise CloudCatalogError("Ein Cloud-Upload läuft bereits. Warte kurz und versuche es erneut.") from None
            for identifier in selected:
                failed_upload(identifier, CloudCatalogError("Ein anderer Cloud-Upload lief bereits."))
        return uploaded, already, failed


def upload_after_export(queue_path, identifier, settings):
    if settings.get("replay_origin") is not None:
        return
    try:
        done, already, failed = CloudLibrary(queue_path).upload([identifier], automatic=True)
        if done or already:
            print("Online-Katalog: PDF bestätigt.", flush=True)
        if failed:
            print(f"Online-Upload fehlgeschlagen · {failed[0][1]}", file=sys.stderr, flush=True)
    except Exception:
        # External publishing is optional. No error from the provider or the
        # credential/receipt store can turn a committed export into a failed one.
        print("Online-Upload fehlgeschlagen. Die lokale PDF ist fertig.", file=sys.stderr, flush=True)

"""Private catalog upload exercises both provider protocols without using accounts."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, unquote, urlsplit

from PIL import Image

from manga_translator.cloud_catalog import B2, Catalog, CloudCatalogError, load_export, publish, _upload_url
from manga_translator.formats import write_pdf
from manga_translator.jobs import Queue, job_settings


OWNER = "98ee0053-11d3-4fdb-b8d6-3374f1156879"


class UploadAddressTests(TestCase):
    def test_documented_pod_urls_and_bucket_binding(self):
        bucket = "4a48fe8875c6214145260818"
        ticket = "c001_v0001005_t0027"
        endpoint = "/b2api/v4/b2_upload_file"
        for host in ("pod-000-1005-03.backblaze.com", "pod-000-1005-03.backblazeb2.com"):
            for path in (f"{endpoint}?cvt={ticket}&bucket={bucket}", f"{endpoint}/{bucket}/{ticket}"):
                url = f"https://{host}{path}"
                with self.subTest(url=url):
                    self.assertEqual(_upload_url(url, bucket), url)
                    with self.assertRaises(CloudCatalogError):
                        _upload_url(url, "another-bucket")

    def test_rejects_non_pod_and_unexpected_endpoints(self):
        pod = "pod-000-1005-03.backblaze.com"
        endpoint = "/b2api/v4/b2_upload_file"
        for url in (
                f"http://{pod}{endpoint}?cvt=c001&bucket=bucket",
                f"https://{pod}.example{endpoint}?cvt=c001&bucket=bucket",
                f"https://www.backblaze.com{endpoint}?cvt=c001&bucket=bucket",
                f"https://{pod}:{8443}{endpoint}?cvt=c001&bucket=bucket",
                f"https://{pod}{endpoint}?cvt=c001&bucket=bucket&bucket=bucket",
                f"https://{pod}/other/bucket/c001",
                f"https://{pod}{endpoint}/bucket/../other"):
            with self.subTest(url=url), self.assertRaises(CloudCatalogError):
                _upload_url(url, "bucket")


class Cloud:
    def __init__(self):
        self.events = []
        self.rows = {}
        self.objects = {}
        self.private = True
        self.fail_catalog = False
        self.damaged_upload = False
        self.upload_host = "pod-000-1005-03.backblaze.com"

    def __call__(self, label, url, *, method="GET", headers=None, value=None, stream=None):
        parsed = urlsplit(url)
        path = parsed.path.rsplit("/", 1)[-1]
        params = parse_qs(parsed.query)
        self.events.append(path)
        if path == "token":
            assert method == "POST" and params == {"grant_type": ["password"]}
            assert "Authorization" not in headers
            return {"user": {"id": OWNER}, "access_token": "my-access-token"}
        if path == "manga_catalog_chapters":
            assert headers["Authorization"] == "Bearer my-access-token"
            if method == "POST":
                assert params["on_conflict"] == ["owner_id,chapter_key"]
                assert value["b2_object_key"] in self.objects
                if self.fail_catalog:
                    raise CloudCatalogError("Simuliertes Supabase-Problem.")
                self.rows[value["chapter_key"]] = dict(value)
                return [dict(value)]
            chapter = params.get("chapter_key", [None])[0]
            key = chapter.removeprefix("eq.") if chapter else None
            return [self.rows[key]] if key in self.rows else []
        if path == "b2_authorize_account":
            assert method == "GET" and headers["Authorization"].startswith("Basic ")
            return {"accountId": "account", "authorizationToken": "b2-account-token",
                    "apiInfo": {"storageApi": {"apiUrl": "https://api001.backblazeb2.com", "allowed": {
                        "capabilities": ["listBuckets", "listFiles", "writeFiles"],
                        "buckets": [{"id": "bucket", "name": "private-manga"}], "namePrefix": "manga/"}}}}
        if path == "b2_list_buckets":
            assert value["bucketId"] == "bucket" and value["accountId"] == "account"
            return {"buckets": [{"bucketId": "bucket", "bucketType": "allPrivate" if self.private else "allPublic"}]}
        if path == "b2_list_file_names":
            assert value["bucketId"] == "bucket" and value["maxFileCount"] == 1
            existing = self.objects.get(value["prefix"])
            return {"files": [dict(existing)] if existing else []}
        if path == "b2_get_upload_url":
            return {"bucketId": "bucket", "authorizationToken": "upload-token",
                    "uploadUrl": f"https://{self.upload_host}/b2api/v4/b2_upload_file?cvt=c001&bucket=bucket"}
        if path == "b2_upload_file":
            assert headers["Authorization"] == "upload-token"
            body = stream.read()
            assert body.startswith(b"%PDF")
            assert len(body) == int(headers["Content-Length"])
            assert hashlib.sha1(body).hexdigest() == headers["X-Bz-Content-Sha1"]
            name = unquote(headers["X-Bz-File-Name"])
            result = {"fileId": "file1", "fileName": name, "contentLength": len(body),
                      "contentSha1": "wrong-digest" if self.damaged_upload else hashlib.sha1(body).hexdigest()}
            self.objects[name] = result.copy()
            return result
        raise AssertionError(path)


class CatalogTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.db = self.folder / "queue.sqlite3"
        self.output = self.folder / "finished"
        self.output.mkdir()
        image = self.folder / "page.png"
        Image.new("RGB", (36, 54), (0, 64, 90)).save(image)
        write_pdf([image], self.output / "chapter.pdf")
        self.source_bytes = (self.output / "chapter.pdf").read_bytes()
        with Queue(self.db) as queue:
            # Add first, then simulate a report published by the local worker.
            slot = self.folder / "other-output"
            self.id = queue.add(image, slot, job_settings(catalog={
                "manga": "Example", "manga_id": "id", "chapter": "Kapitel 2.5",
                "chapter_number": "2.5", "chapter_id": "source-chapter", "provider": "mangadex",
            }))
            queue.move(self.id, "completed", ("queued",))
            with queue.db:
                queue.db.execute("update jobs set output=? where id=?", (str(self.output), self.id))
            self.token = queue.get(self.id)["token"]
        (self.output / "report.json").write_text(json.dumps({
            "pdf": "chapter.pdf", "pages": [{"number": 1}], "job_token": self.token,
        }), encoding="utf-8")
        self.cloud = Cloud()

    def catalog(self):
        return Catalog("https://manga.supabase.co", "sb_publishable_fake", "test@example.com", "fake", self.cloud)

    def storage(self):
        return B2("private-manga", "key", "secret", self.cloud)

    def test_end_to_end_and_same_export_is_not_reuploaded(self):
        catalog, storage = self.catalog(), self.storage()
        catalog.check()
        pdf, stamp, info = load_export(self.db, self.id)
        result = publish(catalog, storage, pdf, stamp, info)
        self.assertEqual(result[0], "file1")
        self.assertLessEqual(result[2], result[1])
        [row] = self.cloud.rows.values()
        self.assertEqual(row["chapter_number"], "2.5")
        self.assertEqual(row["owner_id"], OWNER)
        self.assertTrue(row["b2_object_key"].startswith(f"manga/{OWNER}/"))
        self.assertNotIn(str(self.folder), json.dumps(row))
        self.assertEqual(pdf.read_bytes(), self.source_bytes)
        self.assertIsNone(publish(catalog, storage, pdf, stamp, info)[0])
        self.assertEqual(self.cloud.events.count("b2_upload_file"), 1)

    def test_local_export_uses_explicit_series_and_chapter_including_zero(self):
        def metadata(**settings):
            with Queue(self.db) as queue, queue.db:
                queue.db.execute("UPDATE jobs SET settings=? WHERE id=?",
                                 (json.dumps(job_settings(**settings)), self.id))
            return load_export(self.db, self.id)[2]

        plain = metadata()
        self.assertEqual(plain["chapter_label"], self.output.name)
        first = metadata(series="Garden", chapter=0)
        second = metadata(series="Garden", chapter=1)
        self.assertEqual(first["manga_title"], "Garden")
        self.assertEqual(first["chapter_number"], "0")
        self.assertEqual(first["chapter_label"], "Kapitel 0")
        self.assertEqual(first["manga_key"], second["manga_key"])
        self.assertNotEqual(first["chapter_key"], second["chapter_key"])
        provider = metadata(series="Other", chapter=3, catalog={
            "manga": "Original", "chapter": "Bonus", "chapter_number": "2.5"})
        self.assertEqual((provider["manga_title"], provider["chapter_label"], provider["chapter_number"]),
                         ("Original", "Bonus", "2.5"))

    def test_reuses_object_if_catalog_update_failed(self):
        catalog, storage = self.catalog(), self.storage()
        chapter = load_export(self.db, self.id)
        self.cloud.fail_catalog = True
        with self.assertRaisesRegex(CloudCatalogError, "Supabase"):
            publish(catalog, storage, *chapter)
        self.assertFalse(self.cloud.rows)
        self.cloud.fail_catalog = False
        self.assertEqual(publish(catalog, storage, *chapter)[0], "file1")
        self.assertEqual(self.cloud.events.count("b2_upload_file"), 1)

    def test_public_bucket_and_false_digest_never_publish(self):
        self.cloud.private = False
        with self.assertRaisesRegex(CloudCatalogError, "privaten"):
            self.storage()
        self.cloud.private = True
        self.cloud.damaged_upload = True
        with self.assertRaisesRegex(CloudCatalogError, "Prüfsumme"):
            publish(self.catalog(), self.storage(), *load_export(self.db, self.id))
        self.assertFalse(self.cloud.rows)

    def test_never_returns_credentials_to_wrong_origins_or_accepts_admin_key(self):
        with self.assertRaises(CloudCatalogError):
            Catalog("https://foo.supabase.co.unrelated.example", "sb_publishable_fake", "hidden", "hidden", self.cloud)
        with self.assertRaises(CloudCatalogError):
            Catalog("https://manga.supabase.co", "sb_secret_fake", "hidden", "hidden", self.cloud)
        self.assertFalse(self.cloud.events)
        self.cloud.upload_host = "backblazeb2.com.example"
        with self.assertRaises(CloudCatalogError):
            publish(self.catalog(), self.storage(), *load_export(self.db, self.id))
        self.assertNotIn("b2_upload_file", self.cloud.events)

    def test_only_completed_owned_output_can_be_uploaded(self):
        with Queue(self.db) as queue:
            queue.move(self.id, "waiting", ("completed",))
        with self.assertRaisesRegex(CloudCatalogError, "fertig"):
            load_export(self.db, self.id)
        with Queue(self.db) as queue:
            queue.move(self.id, "completed", ("waiting",))
        (self.output / "report.json").write_text('{"job_token":"not-this-chapter","pdf":"chapter.pdf","pages":[{}]}')
        with self.assertRaisesRegex(CloudCatalogError, "nicht eindeutig"):
            load_export(self.db, self.id)

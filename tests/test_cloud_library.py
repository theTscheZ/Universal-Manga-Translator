"""Desktop cloud profile and local-first PDF workflow."""
import hashlib
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from manga_translator import cloud_catalog
from manga_translator.cloud_library import CloudLibrary, upload_after_export
from manga_translator.desktop_service import DesktopService
from manga_translator.jobs import Queue
from manga_translator.staged_chapter import _export

import test_cloud_catalog as protocol


class CloudLibraryTests(TestCase):
    catalog = protocol.CatalogTests.catalog
    storage = protocol.CatalogTests.storage

    def setUp(self):
        protocol.CatalogTests.setUp(self)
        self.library = CloudLibrary(self.db)
        self.service = DesktopService(self.db)
        cipher = {}

        def dpapi(value, *, decrypt=False):
            if decrypt:
                return cipher[value]
            token = hashlib.sha256(value).digest()
            cipher[token] = value
            return token

        protect = patch("manga_translator.cloud_library._dpapi", side_effect=dpapi)
        connect = patch.object(CloudLibrary, "_connect", side_effect=lambda *unused: (self.catalog(), self.storage()))
        protect.start()
        self.connect = connect.start()
        self.addCleanup(protect.stop)
        self.addCleanup(connect.stop)
        self.profile = {"supabase_url": "https://manga.supabase.co", "supabase_key": "sb_publishable_fake",
                        "email": "test@example.com", "bucket": "private-manga", "key_id": "key"}

    def test_setup_stores_no_plain_secrets_and_default_never_autouploads(self):
        settings = self.service.save_cloud_settings(self.profile, "example-password", "example-b2-secret")
        self.assertTrue(settings["configured"])
        self.assertFalse(settings["auto_upload"])
        raw = self.library.profile_path.read_text(encoding="utf-8")
        self.assertNotIn("example-password", raw)
        self.assertNotIn("example-b2-secret", raw)
        self.connect.reset_mock()
        upload_after_export(self.db, self.id, {})
        self.connect.assert_not_called()
        self.assertFalse(self.cloud.objects)

    def test_manual_upload_checks_remote_tracks_changes_and_dedupes(self):
        self.service.save_cloud_settings(self.profile, "password", "key")
        current = self.output / "chapter.pdf"
        data = current.read_bytes()
        self.assertEqual(self.service.cloud_statuses(self.service.jobs()), {self.id: "Nicht geprüft"})
        self.assertEqual(self.service.upload_cloud([self.id]), (1, 0, []))
        self.assertEqual(self.service.cloud_statuses(self.service.jobs()), {self.id: "Online"})
        self.assertEqual(self.service.upload_cloud([self.id]), (0, 1, []))
        self.assertEqual(current.read_bytes(), data)
        current.write_bytes(data + b"\n")
        self.assertEqual(self.service.cloud_statuses(self.service.jobs()), {self.id: "Geändert"})

    def test_auto_runs_only_after_export_is_published_and_never_fails_local_pdf(self):
        self.service.save_cloud_settings(self.profile, "password", "key")
        self.service.set_cloud_auto(True)
        self.assertFalse(self.cloud.objects)
        # Exercise the actual staged export entry point with a small image and
        # a synthetic report. Login and B2 remain protocol fakes.
        with Queue(self.db) as queue:
            with queue.db:
                queue.db.execute("UPDATE jobs SET output=?, status='running' WHERE id=?",
                                 (str(self.folder / "published"), self.id))
            job = queue.get(self.id)
            work = self.folder / "work"
            stage, images = work / "result", work / "pages"
            stage.mkdir(parents=True)
            images.mkdir()
            (images / "0001.png").write_bytes((self.folder / "page.png").read_bytes())
            report = {"status": "completed", "job_token": self.token, "pages": [
                {"output": "0001.png", "language": "en", "regions": []},
            ], "failed_pages": []}
            self.cloud.fail_catalog = True
            with patch("manga_translator.staged_chapter._report", return_value=report):
                _export(queue, job, json.loads(job["settings"]), 0, images, work, stage,
                        Path(job["output"]))
            self.assertEqual(queue.get(self.id)["status"], "completed")
            self.assertTrue(list((self.folder / "published").glob("*.pdf")))
        self.assertEqual(self.service.cloud_statuses(self.service.jobs()), {self.id: "Upload fehlgeschlagen"})
        self.assertEqual(self.cloud.events.count("b2_upload_file"), 1)
        self.cloud.fail_catalog = False
        self.assertEqual(self.service.upload_cloud([self.id]), (1, 0, []))
        self.assertEqual(self.cloud.events.count("b2_upload_file"), 1)

    def test_edited_target_needs_new_secrets_and_auto_resets(self):
        self.service.save_cloud_settings(self.profile, "password", "key")
        self.service.set_cloud_auto(True)
        self.service.save_cloud_settings(self.profile, "", "")
        self.assertTrue(self.service.cloud_settings()["auto_upload"])
        changed = {**self.profile, "key_id": "new-key-id"}
        with self.assertRaisesRegex(cloud_catalog.CloudCatalogError, "App-Passwort"):
            self.service.save_cloud_settings(changed, "", "")
        self.service.save_cloud_settings(changed, "new-password", "new-key")
        self.assertFalse(self.service.cloud_settings()["auto_upload"])

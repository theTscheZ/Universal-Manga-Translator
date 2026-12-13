"""Reviewed media removal operates only on synthetic app-owned chapter files."""

import json
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from manga_translator.desktop_service import DesktopService
from manga_translator.exports import chapter_filename
from manga_translator.jobs import Queue, job_settings, media_lock, worker_lock
from manga_translator.workflow import work_directory


class LibraryFileTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.service = DesktopService(self.root / "queue.sqlite3")

    def add(self, name, status="completed", *, remote=False, source=None, replay_sources=None):
        output = self.root / name
        options = job_settings(catalog={"chapter_number": name, "chapter_title": "The example"})
        if remote:
            options["remote"] = {"provider": "mangadex", "chapter": name}
            source = f"https://mangadex.org/chapter/{name}"
        if replay_sources:
            options["replay_sources"] = list(map(str, replay_sources))
        source = source or self.root / (name + ".cbz")
        with Queue(self.service.queue) as queue:
            identifier = queue.add(source, output, options)
            if status != "queued":
                queue.move(identifier, status, ("queued",))
            job = dict(queue.get(identifier))
        return job, options

    @staticmethod
    def file(path, data=b"media"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def originals(self, directory):
        self.file(directory / ".mangadex-pages.json", json.dumps(["0acc", ["a.jpg", "b.jpg"]]).encode())
        return (self.file(directory / "0001.jpg"), self.file(directory / "0002.jpg"))

    def rendered(self, job, directory):
        with Queue(self.service.queue) as queue:
            queue.prepare(job["id"], "fingerprint", ["0001.jpg"])
            queue.store_result(job["id"], 1, {"regions": []})
        return self.file(directory / "0001.png")

    def pdf(self, job, settings, *, legacy=False):
        directory = Path(job["output"])
        name = "manga.de.pdf" if legacy else chapter_filename(settings, job["source"])
        if not legacy:
            self.file(directory / "report.json", json.dumps({"job_token": job["token"], "pdf": name}).encode())
        return self.file(directory / name)

    def test_inventory_and_plan_remove_mixed_media_but_never_unrelated_files(self):
        job, options = self.add("21", remote=True)
        folder = Path(job["output"])
        originals = self.originals(folder / "Originalseiten")
        rendered = self.rendered(job, folder / "pages")
        pdf = self.pdf(job, options)
        unknown_jpg = self.file(folder / "Originalseiten" / "0010.jpg")
        unknown_render = self.file(folder / "pages" / "0002.png")
        memo_pdf = self.file(folder / "family.pdf")
        media = self.service.library_inventory()[job["id"]]
        self.assertEqual((media.token, media.pdf, media.originals, media.rendered),
                         (job["token"], pdf, originals[0].parent, rendered.parent))
        plan = self.service.plan_library_deletion([job["id"]], expected_tokens={job["id"]: job["token"]})
        self.assertEqual(plan.file_count, 4)
        self.assertEqual(plan.byte_count, 20)
        with self.assertRaises(FrozenInstanceError):
            plan.files = ()
        result = self.service.delete_library_files(plan)
        self.assertCountEqual([entry.path for entry in result.deleted], [pdf, rendered, *originals])
        self.assertFalse(result.failed or result.skipped)
        for kept in (unknown_jpg, unknown_render, memo_pdf, folder / "report.json"):
            self.assertTrue(kept.is_file())
        self.assertNotIn(job["id"], self.service.library_inventory())
        self.assertEqual(self.service.jobs()[0]["status"], "missing")

    def test_clean_chapter_prunes_only_owned_output_and_work_folders(self):
        job, options = self.add("22", remote=True)
        folder = Path(job["output"])
        work = work_directory(job)
        originals = self.originals(work / "result" / "Originalseiten")
        rendered = self.rendered(job, folder / "pages")
        pdf = self.pdf(job, options)
        self.file(work / "report.json", json.dumps({"job_token": job["token"]}).encode())
        sibling = self.file(folder.parent / "other" / "keep.txt")

        plan = self.service.plan_library_deletion([job["id"]])
        self.assertEqual({item.path for item in plan.folders},
                         {folder, folder / "pages", work, work / "result", originals[0].parent})
        result = self.service.delete_library_files(plan)
        self.assertCountEqual([item.path for item in result.deleted], [pdf, rendered, *originals])
        self.assertCountEqual(result.folders, [item.path for item in plan.folders])
        self.assertFalse(result.skipped or result.failed)
        self.assertFalse(folder.exists() or work.exists())
        self.assertTrue(sibling.is_file())

    def test_new_file_after_preview_preserves_folder_and_its_report(self):
        job, options = self.add("23", remote=True)
        pdf = self.pdf(job, options)
        folder = pdf.parent
        plan = self.service.plan_library_deletion([job["id"]])
        self.assertEqual([item.path for item in plan.folders], [folder])
        unexpected = self.file(folder / "note.txt")
        result = self.service.delete_library_files(plan)
        self.assertFalse(pdf.exists())
        self.assertTrue(unexpected.is_file() and (folder / "report.json").is_file())
        self.assertFalse(result.folders)

    def test_unrelated_folder_and_unowned_report_block_cleanup(self):
        job, options = self.add("24", remote=True)
        folder = Path(job["output"])
        self.originals(folder / "Originalseiten")
        (folder / "unbekannt").mkdir()
        self.file(folder / "report.json", b'{"note": "leave me alone"}')
        plan = self.service.plan_library_deletion([job["id"]])
        self.assertEqual([item.path for item in plan.folders], [folder / "Originalseiten"])
        result = self.service.delete_library_files(plan)
        self.assertEqual(result.folders, (folder / "Originalseiten",))
        self.assertTrue((folder / "unbekannt").is_dir() and (folder / "report.json").is_file())

    def test_only_the_same_empty_folder_can_be_removed(self):
        from manga_translator.safe_unlink import UnsafePath, directory_stamp, rmdir_verified

        directory = self.root / "owned"
        directory.mkdir()
        stamp = directory_stamp(directory)
        note = self.file(directory / "keep.txt")
        with self.assertRaises(OSError):
            rmdir_verified(directory, stamp)
        self.assertTrue(note.exists())
        directory.rename(self.root / "retained")
        directory.mkdir()
        with self.assertRaises(UnsafePath):
            rmdir_verified(directory, stamp)
        self.assertTrue(directory.is_dir())
        rmdir_verified(directory, directory_stamp(directory))
        self.assertFalse(directory.exists())

    def test_working_markers_expose_partial_originals_and_cancel_paused_job_on_delete(self):
        job, _ = self.add("25", "paused", remote=True)
        folder = work_directory(job) / "original"
        original, _ = self.originals(folder)
        self.assertEqual(self.service.library_inventory()[job["id"]].originals, folder)
        plan = self.service.plan_library_deletion([job["id"]], kinds=["originals"])
        self.assertEqual(len(self.service.delete_library_files(plan).deleted), 2)
        self.assertFalse(original.exists())
        self.assertEqual(self.service.change(job["id"], "resume"), [])
        self.assertIsNone(self.service.jobs()[0]["catalog_status"])
        self.assertEqual(self.service.jobs()[0]["status"], "cancelled")

    def test_external_input_preserved_even_if_its_path_matches_another_jobs_manifest(self):
        owner, _ = self.add("31", "waiting", remote=True)
        protected, remove = self.originals(work_directory(owner) / "result" / "Originalseiten")
        imported, options = self.add("32", source=protected)
        finished = self.pdf(imported, options, legacy=True)
        media = self.service.library_inventory()[imported["id"]]
        self.assertEqual(media.local_source, protected)
        self.assertIsNone(media.originals)
        plan = self.service.plan_library_deletion([owner["id"], imported["id"]])
        self.assertEqual({entry.path for entry in plan.files}, {finished, remove})
        self.assertTrue(any(issue.path == protected for issue in plan.skipped))
        self.service.delete_library_files(plan)
        self.assertTrue(protected.is_file())
        self.assertFalse(finished.exists())

    def test_replay_created_after_preview_blocks_shared_originals_and_not_pdf(self):
        owner, options = self.add("41", remote=True)
        images = self.originals(Path(owner["output"]) / "Originalseiten")
        pdf = self.pdf(owner, options)
        plan = self.service.plan_library_deletion([owner["id"]])
        replay, _ = self.add("42", "paused", source=images[0].parent, replay_sources=[images[0].parent])
        outcome = self.service.delete_library_files(plan)
        self.assertEqual([entry.path for entry in outcome.deleted], [pdf])
        self.assertEqual({issue.path for issue in outcome.skipped}, set(images))
        complete = self.service.plan_library_deletion([owner["id"], replay["id"]], kinds=("originals",))
        self.assertEqual(len(self.service.delete_library_files(complete).deleted), 2)
        self.assertEqual({job["id"]: job["status"] for job in self.service.jobs()}[replay["id"]], "cancelled")

    def test_active_jobs_and_both_locks_block_deletion_until_idle(self):
        active, _ = self.add("51", "queued", remote=True)
        pending, _ = self.add("52", "paused", remote=True)
        active_files = self.originals(work_directory(active) / "original")
        paused_files = self.originals(work_directory(pending) / "original")
        plan = self.service.plan_library_deletion([active["id"], pending["id"]])
        self.assertEqual({entry.path for entry in plan.files}, set(paused_files))
        for lock in worker_lock, media_lock:
            with lock(self.service.queue):
                outcome = self.service.delete_library_files(plan)
                self.assertFalse(outcome.deleted)
                self.assertTrue(all(path.is_file() for path in (*active_files, *paused_files)))
        with Queue(self.service.queue) as queue:
            queue.move(pending["id"], "queued", ("paused",))
        outcome = self.service.delete_library_files(plan)
        self.assertFalse(outcome.deleted)
        self.assertTrue(all(path.is_file() for path in (*active_files, *paused_files)))

    def test_file_replacements_and_stale_tokens_are_not_removed(self):
        job, options = self.add("61")
        pdf = self.pdf(job, options)
        self.assertFalse(self.service.plan_library_deletion([job["id"]], expected_tokens={job["id"]: "stale"}).files)
        plan = self.service.plan_library_deletion([job["id"]])
        replacement = self.file(pdf.with_suffix(".replacement"), b"keep")
        replacement.replace(pdf)
        outcome = self.service.delete_library_files(plan)
        self.assertTrue(outcome.skipped and not outcome.deleted)
        self.assertEqual(pdf.read_bytes(), b"keep")
        fresh = self.service.plan_library_deletion([job["id"]])
        unowned = self.file(self.root / "personal.pdf")
        bad = replace(fresh, files=(replace(fresh.files[0], path=unowned),))
        self.assertFalse(self.service.delete_library_files(bad).deleted)
        self.assertTrue(unowned.is_file())

    def test_junction_or_symlink_ancestor_is_not_followed(self):
        job, options = self.add("71")
        pdf = self.pdf(job, options)
        plan = self.service.plan_library_deletion([job["id"]])
        old = self.root / "preserved"
        pdf.parent.rename(old)
        try:
            pdf.parent.symlink_to(old, target_is_directory=True)
        except OSError:
            self.skipTest("Test needs directory symlink privileges")
        outcome = self.service.delete_library_files(plan)
        self.assertFalse(outcome.deleted)
        self.assertTrue(outcome.skipped and (old / pdf.name).is_file())

    def test_per_file_failure_report_does_not_claim_failed_path_was_deleted(self):
        job, _ = self.add("81", "paused", remote=True)
        paths = self.originals(work_directory(job) / "original")
        plan = self.service.plan_library_deletion([job["id"]])
        from manga_translator.safe_unlink import unlink_verified

        def delete(path, stamp):
            if path == paths[0]:
                raise PermissionError("locked")
            unlink_verified(path, stamp)

        with patch("manga_translator.library_files.unlink_verified", side_effect=delete):
            result = self.service.delete_library_files(plan)
        self.assertEqual([item.path for item in result.failed], [paths[0]])
        self.assertEqual([item.path for item in result.deleted], [paths[1]])
        self.assertTrue(paths[0].is_file())

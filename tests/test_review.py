import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFont

from manga_translator import formats
from manga_translator.__main__ import _run
from manga_translator.bubble_lettering import manual_candidate
from manga_translator.comparison import load_page
from manga_translator.corrections import corrected, effective, preview, revision
from manga_translator.desktop_service import DesktopService
from manga_translator.jobs import Queue
from manga_translator.review import catalogue


class ReviewTests(TestCase):
    def setUp(self):
        self.analysis = {"language": "en", "seconds": {}, "regions": [
            {"box": [20, 20, 150, 50], "status": "ocr_unsicher", "original": "Helo"},
            {"box": [20, 100, 150, 50], "status": "offen", "original": "Thanks"}]}
        self.draft = dict(translations=["Danke"], tight=False, timing=0, learned=[],
                          transcript=[dict(index=1, group=1, source="Thanks")])
        self.job = {"token": "test"}
        self.row = dict(analysis=json.dumps(self.analysis), result=None)
        self.change = dict(index=0, source="Hello", target="Hallo", keep=False, box=[20, 20, 150, 50],
                           revision=revision(self.job, self.row, self.draft))

    def test_promote_and_restore_preserve_automatic_draft(self):
        saved = corrected(self.job, self.row, self.draft, self.change, (200, 200))
        analysis, draft = effective(self.analysis, saved)
        self.assertEqual(["Hallo", "Danke"], draft["translations"])
        self.assertEqual(["Hello", "Thanks"], [r["source"] for r in draft["transcript"]])
        self.assertEqual("manual", analysis["regions"][0]["glyph_mask"])
        self.assertEqual("Helo", self.analysis["regions"][0]["original"])
        self.assertEqual(["Danke"], saved["translations"])
        reset = dict(self.change, reset=True, revision=revision(self.job, self.row, saved))
        restored = corrected(self.job, self.row, saved, reset, (200, 200))
        self.assertEqual(self.analysis, effective(self.analysis, restored)[0])

    def test_keep_one_does_not_shift_the_next(self):
        draft = dict(self.draft, corrections={"0": self.change, "1": dict(self.change, keep=True)})
        analysis, result = effective(self.analysis, draft)
        self.assertEqual("manuell_beibehalten", analysis["regions"][1]["status"])
        self.assertEqual(["Hallo"], result["translations"])
        self.assertEqual(1, len(result["transcript"]))

    def test_invalid_requests(self):
        for values in (dict(box=[-1, 0, 100, 100]), dict(box=[10, 20, 150, 100]),
                       dict(revision="old"), dict(target="  "), dict(index=-1)):
            with self.subTest(values), self.assertRaises(ValueError):
                corrected(self.job, self.row, self.draft, dict(self.change, **values), (200, 200))

    def test_ink_cut_or_crossing_or_color_blocked(self):
        image = np.full((100, 180, 3), 255, np.uint8)
        for x in range(20, 130, 12):
            image[30:44, x:x+6] = 0
        box = [10, 10, 145, 50]
        self.assertIsNotNone(manual_candidate(image, box))
        self.assertIsNone(manual_candidate(image, [40, 10, 115, 50], box))
        image[20:21, 20:90, 0] = 0
        self.assertIsNone(manual_candidate(image, box))
        image[20:21, :, :] = 0
        self.assertIsNone(manual_candidate(image, box))

    def test_preview_commit_and_stale_editor(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "input"
            src.mkdir()
            image = Image.new("RGB", (240, 240), "white")
            ImageDraw.Draw(image).text((39, 27), "Hello there", fill="black", font=ImageFont.load_default(size=20))
            for n in (1, 2):
                image.save(src / f"{n}.png")
            service = DesktopService(root / "jobs.db")
            service.save(dict(service.settings(), library=str(root / "library"), keep_pages=True))
            job = service.add_local(src, "Review", "en", False, "1")
            with Queue(service.queue) as queue:
                queue.prepare(job, formats.fingerprint(src), ["1.png", "2.png"])
                for n in (1, 2):
                    queue.store_analysis(job, n, dict(self.analysis, regions=self.analysis["regions"][:1]))
                    queue.store_draft(job, n, dict(self.draft, translations=[], transcript=[]))
                queue.move(job, "waiting", ("queued",))
            version = catalogue(service.queue, job, [1])[1, 0][1]
            change = dict(self.change, revision=version, source="Hello there", target="Guten Tag", force_text_at_edge=True)
            proof, _ = preview(service.queue, job, 1, change)
            self.assertIsNotNone(ImageChops.difference(image, proof).getbbox())
            service.restart_stage(job, "render", "1", change)
            with (Queue(service.queue) as queue,
                  patch("manga_translator.staged_chapter._recognize_pages", side_effect=AssertionError),
                  patch("manga_translator.staged_chapter._translate", side_effect=AssertionError)):
                with patch("manga_translator.cloud_library.upload_after_export") as upload:
                    _run(queue, queue.get(job))
                    upload.assert_not_called()
                self.assertNotIn("corrections", queue.drafts(job)[2])
                self.assertTrue(queue.drafts(job)[1]["force_text_at_edge"])
                self.assertNotIn("force_text_at_edge", queue.drafts(job)[2])
            page = load_page(service.queue, job, 1)
            self.assertEqual("Guten Tag", page.spots[0].german)
            self.assertIsNone(ImageChops.difference(page.german, proof).getbbox())
            with self.assertRaisesRegex(ValueError, "Seitenstand"):
                service.restart_stage(job, "render", "1", change)

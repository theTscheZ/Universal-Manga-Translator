"""Upload optimization changes encoding only, not PDF pixels or source files."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from contextlib import closing

import pikepdf
import pypdfium2
from PIL import Image, ImageDraw

from manga_translator.formats import write_pdf
from manga_translator.pdf_upload import compact_export, optimized_pdf


class PdfUploadTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def test_lossless_smaller_temporary_upload(self):
        pages = []
        for number, suffix in enumerate(("jpg", "png")):
            path = self.directory / f"Page {number}.{suffix}"
            image = Image.new("RGB", (95, 165), "white")
            ImageDraw.Draw(image).rectangle((5, 15, 70, 50+number), fill=(20, 92, 130))
            image.save(path)
            pages.append(path)
        source = self.directory / "Kapitel 7.pdf"
        write_pdf(pages, source)
        # PDF pages and image streams are real app exports. Add a compressible
        # content stream so the test doesn't depend on a particular qpdf version.
        padded = self.directory / "Kapitel 7 – upload.pdf"
        with pikepdf.open(source) as pdf:
            stream = pdf.pages[0].obj["/Contents"].read_bytes() + b"\n% " + b"padding " * 4000 + b"\n"
            pdf.pages[0].obj["/Contents"] = pdf.make_stream(stream)
            pdf.docinfo["/Title"] = "Upload-Test"
            pdf.save(padded, compress_streams=False, stream_decode_level=pikepdf.StreamDecodeLevel.none)
        source_bytes = padded.read_bytes()
        with optimized_pdf(padded) as upload:
            self.assertNotEqual(upload, padded)
            self.assertEqual(upload.name, padded.name)
            self.assertLess(upload.stat().st_size, len(source_bytes))
            original_document = pypdfium2.PdfDocument(padded)
            upload_document = pypdfium2.PdfDocument(upload)
            try:
                self.assertEqual(len(original_document), len(upload_document))
                for i in range(len(original_document)):
                    with closing(original_document[i]) as before, closing(upload_document[i]) as after:
                        self.assertEqual(before.get_size(), after.get_size())
                        with closing(before.render(scale=3)) as original_bitmap, closing(after.render(scale=3)) as result_bitmap:
                            self.assertEqual(original_bitmap.to_pil().tobytes(), result_bitmap.to_pil().tobytes())
            finally:
                original_document.close()
                upload_document.close()
            with pikepdf.open(upload) as optimized, pikepdf.open(padded) as original:
                self.assertEqual(optimized.docinfo["/Title"], original.docinfo["/Title"])
                before = next(iter(original.pages[0].obj["/Resources"]["/XObject"].values()))
                after = next(iter(optimized.pages[0].obj["/Resources"]["/XObject"].values()))
                self.assertEqual(str(before.Filter), "/DCTDecode")
                self.assertEqual(before.read_raw_bytes(), after.read_raw_bytes())
        self.assertFalse(upload.exists())
        self.assertEqual(padded.read_bytes(), source_bytes)

    def test_missing_optimizer_and_invalid_input_fall_back(self):
        source = self.directory / "invalid.pdf"
        source.write_bytes(b"not a PDF")
        with optimized_pdf(source) as upload:
            self.assertEqual(upload, source)
        with patch.dict("sys.modules", {"pikepdf": None}):
            with optimized_pdf(source) as upload:
                self.assertEqual(upload, source)

        with patch("manga_translator.pdf_upload.TemporaryDirectory", side_effect=OSError("temp inaccessible")):
            with optimized_pdf(source) as upload:
                self.assertEqual(upload, source)

    def test_not_smaller_keeps_source_and_body_errors_propagate(self):
        source = self.directory / "compact.pdf"
        with pikepdf.new() as pdf:
            pdf.add_blank_page()
            pdf.save(source)
        data = source.read_bytes()

        def no_savings(_pdf, candidate, **kwargs):
            candidate.write_bytes(data)

        with patch.object(pikepdf.Pdf, "save", autospec=True, side_effect=no_savings):
            with self.assertRaisesRegex(RuntimeError, "upload failed"):
                with optimized_pdf(source) as upload:
                    self.assertEqual(upload, source)
                    raise RuntimeError("upload failed")
        self.assertEqual(source.read_bytes(), data)

    def test_local_export_keeps_the_smaller_copy_without_a_second_file(self):
        image = self.directory / "page.png"
        Image.new("RGB", (240, 300), "white").save(image)
        original = self.directory / "export.pdf"
        write_pdf([image], original)
        size = original.stat().st_size
        with closing(pypdfium2.PdfDocument(original)) as doc, closing(doc[0]) as page:
            with closing(page.render(scale=3)) as bitmap:
                expected = bitmap.to_pil().tobytes()
        self.assertTrue(compact_export(original))
        self.assertLess(original.stat().st_size, size)
        with closing(pypdfium2.PdfDocument(original)) as doc, closing(doc[0]) as page:
            with closing(page.render(scale=3)) as bitmap:
                self.assertEqual(bitmap.to_pil().tobytes(), expected)
        self.assertEqual(set(self.directory.iterdir()), {original, image})

"""Lossless optimization of a temporary PDF copy for uploads."""

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterator


@contextmanager
def optimized_pdf(path: str | Path) -> Iterator[Path]:
    """Yield the strictly smaller upload copy, if any, without changing the original."""
    original = Path(path)
    try:
        # img2pdf already installs pikepdf; tolerate incomplete installations.
        import pikepdf
    except (ImportError, OSError):
        yield original
        return

    try:
        temporary_dir = TemporaryDirectory(prefix="manga-pdf-upload-", ignore_cleanup_errors=True)
    except OSError:
        yield original
        return

    with temporary_dir as temporary:
        candidate = Path(temporary) / original.name
        upload = original
        try:
            original_size = original.stat().st_size
            with pikepdf.open(original, attempt_recovery=False) as pdf:
                form = pdf.Root.get("/AcroForm")
                signed = "/Perms" in pdf.Root or (form is not None and int(form.get("/SigFlags", 0)) != 0)
                if not pdf.is_encrypted and not signed:
                    pdf.save(candidate, compress_streams=True, recompress_flate=True,
                             stream_decode_level=pikepdf.StreamDecodeLevel.none,
                             object_stream_mode=pikepdf.ObjectStreamMode.generate,
                             fix_metadata_version=False, deterministic_id=True)
            if candidate.is_file() and 0 < candidate.stat().st_size < original_size:
                upload = candidate
        except (OSError, RuntimeError, TypeError, ValueError, pikepdf.PdfError):
            # A damaged PDF, unavailable optimizer or failed temp write must
            # never prevent the caller from using the untouched original.
            pass
        yield upload

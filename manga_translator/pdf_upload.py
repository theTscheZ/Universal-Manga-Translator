"""Lossless optimization of a temporary PDF copy for uploads."""

from contextlib import contextmanager
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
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


def compact_export(path: Path) -> bool:
    """Replace a freshly generated local export only with a smaller lossless copy."""
    pending = None
    with optimized_pdf(path) as candidate:
        if candidate == path:
            return False
        try:
            # The optimizer may use a different disk. Rename only on the same
            # filesystem so a failed copy never harms the local export.
            with NamedTemporaryFile(prefix=".pdf-", suffix=".tmp", dir=path.parent, delete=False) as file:
                pending = Path(file.name)
                with candidate.open("rb") as source:
                    shutil.copyfileobj(source, file)
            if not 0 < pending.stat().st_size < path.stat().st_size:
                return False
            pending.replace(path)
            return True
        except OSError:
            return False
        finally:
            if pending is not None:
                try:
                    pending.unlink(missing_ok=True)
                except OSError:
                    pass

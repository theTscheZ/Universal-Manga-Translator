"""Read local pages and make a lossless, image-based PDF."""

import re
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

import img2pdf
import pypdfium2 as pdfium
from PIL import Image, ImageOps

IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
MAX_PAGE_PIXELS = 28_000_000
MAX_MEMBER_BYTES = 90 * 1024**2
Image.MAX_IMAGE_PIXELS = MAX_PAGE_PIXELS


def _order(name):
    parts = re.split(r"(\d+)", str(name).casefold())
    return tuple(int(part) if index % 2 else part for index, part in enumerate(parts))


def _rgb(image):
    if image.width * image.height > MAX_PAGE_PIXELS:
        raise ValueError(f"Seite überschreitet {MAX_PAGE_PIXELS:,} Pixel.")
    rotated = ImageOps.exif_transpose(image)
    if "A" in rotated.getbands() or "transparency" in rotated.info:
        layer = rotated.convert("RGBA")
        paper = Image.new("RGB", layer.size, "white")
        paper.paste(layer, mask=layer.getchannel("A"))
        return paper
    return rotated.convert("RGB")


def pages(path: Path):
    extension = path.suffix.casefold()
    if path.is_dir() or extension in IMAGE_TYPES:
        files = sorted(
            (file for file in path.iterdir() if file.is_file() and file.suffix.casefold() in IMAGE_TYPES),
            key=lambda file: (_order(file.name), file.name),
        ) if path.is_dir() else [path]
        for file in files:
            with Image.open(file) as image:
                yield file.name, _rgb(image)
    elif extension in {".cbz", ".zip"}:
        with ZipFile(path) as archive:
            members = []
            for entry in archive.infolist():
                name = PurePosixPath(entry.filename)
                if (not entry.is_dir() and name.suffix.casefold() in IMAGE_TYPES
                        and not any(part.startswith((".", "__MACOSX")) for part in name.parts)):
                    members.append(entry)
            for entry in sorted(members, key=lambda member: (_order(member.filename), member.filename)):
                if entry.file_size > MAX_MEMBER_BYTES:
                    raise ValueError(f"Archivseite zu groß: {entry.filename}")
                with archive.open(entry) as stream, Image.open(stream) as image:
                    yield entry.filename, _rgb(image)
    elif extension == ".pdf":
        scale = 150 / 72
        with pdfium.PdfDocument(path) as document:
            for index in range(len(document)):
                with _pdf_page(document, index) as page:
                    width, height = page.get_size()
                    if width * height * scale**2 > MAX_PAGE_PIXELS:
                        raise ValueError(f"PDF-Seite {index + 1} überschreitet das Pixellimit.")
                    bitmap = page.render(scale=scale)
                    try:
                        result = _rgb(bitmap.to_pil())
                    finally:
                        bitmap.close()
                    yield f"{path.name} · {index + 1}", result
    else:
        raise ValueError(f"Unbekanntes Eingabeformat: {path}")


@contextmanager
def _pdf_page(document, index):
    page = document[index]
    try:
        yield page
    finally:
        page.close()


def write_pdf(images: list[Path], destination: Path):
    with destination.open("wb") as stream:
        img2pdf.convert(
            [str(image) for image in images], outputstream=stream, nodate=True,
            layout_fun=img2pdf.get_fixed_dpi_layout_fun((150, 150)),
        )

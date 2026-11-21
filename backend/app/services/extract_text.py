"""CV file -> plain text. Text PDFs, Word files, and OCR for scans and images."""

import io
import zipfile

MIN_TEXT_CHARS = 100  # below this a PDF is treated as scanned and sent to OCR
MAX_PAGES = 30
MAX_UNZIPPED_BYTES = 100 * 1024 * 1024
OCR_LANG = "eng+urd"

PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
SUPPORTED_EXT = {".pdf", ".docx", *IMAGE_EXT}


class ExtractionError(Exception):
    """A file that cannot be read. The message is shown to the recruiter."""


def ext_of(filename: str) -> str:
    return "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def mime_of(filename: str) -> str:
    ext = ext_of(filename)
    if ext == ".pdf":
        return PDF_MIME
    if ext == ".docx":
        return DOCX_MIME
    if ext in IMAGE_EXT:
        return "image/" + ext[1:].replace("jpg", "jpeg")
    return "application/octet-stream"


def _ocr_image(image) -> str:
    import pytesseract

    try:
        return pytesseract.image_to_string(image, lang=OCR_LANG)
    except pytesseract.TesseractError:
        return pytesseract.image_to_string(image, lang="eng")


def _pdf(data: bytes) -> str:
    import pymupdf as fitz
    from PIL import Image

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception:
        raise ExtractionError("This PDF is corrupt or not a real PDF file.")
    with doc:
        if doc.needs_pass:
            raise ExtractionError("This PDF is password-protected. Ask the candidate for an unlocked copy.")
        pages = list(doc)[:MAX_PAGES]
        # sort=True reads blocks top-to-bottom, left-to-right: better for two-column layouts
        text = "\n".join(page.get_text("text", sort=True) for page in pages)
        if len(text.strip()) >= MIN_TEXT_CHARS:
            return text
        ocr_parts = []
        for page in pages[:10]:
            pix = page.get_pixmap(dpi=200)
            ocr_parts.append(_ocr_image(Image.open(io.BytesIO(pix.tobytes("png")))))
        return "\n".join(ocr_parts)


def _docx(data: bytes) -> str:
    import docx

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception:
        raise ExtractionError("This Word file is corrupt or not a .docx file.")
    parts = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            cells = list(dict.fromkeys(c.text.strip() for c in row.cells if c.text.strip()))
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def _image(data: bytes) -> str:
    from PIL import Image

    try:
        return _ocr_image(Image.open(io.BytesIO(data)))
    except ExtractionError:
        raise
    except Exception:
        raise ExtractionError("This image could not be read.")


def extract_text(data: bytes, filename: str) -> str:
    """Return the text of a CV file, or raise ExtractionError with a clear reason."""
    ext = ext_of(filename)
    if not data:
        raise ExtractionError("The file is empty.")
    if ext == ".pdf" or data[:5] == b"%PDF-":
        text = _pdf(data)
    elif ext == ".docx":
        text = _docx(data)
    elif ext in IMAGE_EXT:
        text = _image(data)
    elif ext == ".doc":
        raise ExtractionError("Old .doc files are not supported. Save it as PDF or .docx and upload again.")
    else:
        raise ExtractionError(f"Unsupported file type '{ext or 'unknown'}'. Upload PDF or DOCX.")
    text = text.replace("\x00", "").strip()
    if len(text) < 40:
        raise ExtractionError("No readable text was found in this file.")
    return text


def unzip_cvs(data: bytes, max_files: int) -> list[tuple[str, bytes]]:
    """Files inside a ZIP, skipping folders, hidden files and unsupported types."""
    out: list[tuple[str, bytes]] = []
    total_size = 0
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for info in zf.infolist():
                name = info.filename.rsplit("/", 1)[-1]
                if info.is_dir() or not name or name.startswith((".", "~")) or "__MACOSX" in info.filename:
                    continue
                if info.file_size > 25 * 1024 * 1024:  # guard against individual zip bombs
                    continue
                if ext_of(name) in SUPPORTED_EXT | {".doc"}:
                    total_size += info.file_size
                    if total_size > MAX_UNZIPPED_BYTES:
                        raise ExtractionError("This ZIP contains too much uncompressed data.")
                    out.append((name, zf.read(info)))
                if len(out) >= max_files:
                    break
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, RuntimeError):
        raise ExtractionError("This ZIP file is corrupt.")
    return out

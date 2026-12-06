"""CV handling: validation, PyMuPDF text extraction, safe storage."""
import os
import re
import uuid

import pymupdf

from ..config import settings
from ..errors import ApiError

MAX_PAGES = 30
MAX_TEXT_CHARS = 20_000
MIN_TEXT_CHARS = 30  # less than this = scanned image PDF


def validate_pdf(filename: str, data: bytes) -> None:
    """Extension AND magic bytes, then size (checked after reading at most MAX+1 bytes)."""
    if not (filename or "").lower().endswith(".pdf") or not data.startswith(b"%PDF"):
        raise ApiError(415, "INVALID_FILE_TYPE", "Only PDF files are allowed")
    if len(data) > settings.CV_MAX_BYTES:
        raise ApiError(413, "FILE_TOO_LARGE", f"Max size is {settings.CV_MAX_BYTES // (1024 * 1024)}MB")


def extract_text(data: bytes) -> str:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        raise ApiError(415, "INVALID_FILE_TYPE", "Could not read this PDF (corrupted?)")
    try:
        if doc.needs_pass:
            raise ApiError(415, "INVALID_FILE_TYPE", "Password-protected PDFs are not supported")
        parts = [page.get_text() for _, page in zip(range(MAX_PAGES), doc)]
    finally:
        doc.close()
    text = re.sub(r"[ \t]+", " ", "\n".join(parts))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < MIN_TEXT_CHARS:
        raise ApiError(422, "SCANNED_PDF", "This PDF has no extractable text (scanned image). Upload a text-based PDF.")
    return text[:MAX_TEXT_CHARS]


def save_pdf(data: bytes) -> str:
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}.pdf"  # random name: never trust the uploaded file name on disk
    with open(os.path.join(settings.UPLOAD_DIR, stored_name), "wb") as fh:
        fh.write(data)
    return stored_name


def delete_pdf(stored_name: str | None) -> None:
    if stored_name and re.fullmatch(r"[0-9a-f]{32}\.pdf", stored_name):
        try:
            os.remove(os.path.join(settings.UPLOAD_DIR, stored_name))
        except OSError:
            pass

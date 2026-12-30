import io
import zipfile
from pathlib import Path

from app.core.config import get_settings


ALLOWED_DOCUMENT_EXTENSIONS = {
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".csv",
    ".png",
    ".jpg",
    ".jpeg",
}

MIME_BY_EXTENSION = {
    ".pdf": "application/pdf",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}

PDF_SIGNATURE = b"%PDF-"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_SIGNATURE = b"\xff\xd8\xff"
OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def safe_original_filename(filename: str) -> str:
    name = Path(filename or "unnamed").name.strip()
    name = name.replace("\x00", "")
    if not name or name in {".", ".."}:
        raise ValueError("Invalid file name")
    return name[:255]


def validate_file(
    filename: str,
    content_type: str,
    raw_bytes: bytes,
) -> tuple[str, str]:
    settings = get_settings()
    safe_name = safe_original_filename(filename)
    extension = Path(safe_name).suffix.lower()

    if extension not in ALLOWED_DOCUMENT_EXTENSIONS:
        raise ValueError("Unsupported file type")
    if len(raw_bytes) == 0:
        raise ValueError("File is empty")
    if len(raw_bytes) > settings.max_upload_size_bytes:
        raise ValueError("File exceeds the configured upload size limit")

    detected_mime: str | None = None

    if extension == ".pdf":
        detected_mime = "application/pdf" if raw_bytes.startswith(PDF_SIGNATURE) else None
    elif extension == ".png":
        detected_mime = "image/png" if raw_bytes.startswith(PNG_SIGNATURE) else None
    elif extension in {".jpg", ".jpeg"}:
        detected_mime = "image/jpeg" if raw_bytes.startswith(JPEG_SIGNATURE) else None
    elif extension in {".doc", ".xls"}:
        detected_mime = MIME_BY_EXTENSION[extension] if raw_bytes.startswith(OLE_SIGNATURE) else None
    elif extension in {".docx", ".xlsx"}:
        if raw_bytes.startswith(b"PK"):
            try:
                with zipfile.ZipFile(io.BytesIO(raw_bytes)) as archive:
                    names = set(archive.namelist())
                    if extension == ".docx" and (
                        "word/document.xml" not in names
                        or "[Content_Types].xml" not in names
                    ):
                        raise ValueError("File content does not match DOCX format")
                    if extension == ".xlsx" and (
                        "xl/workbook.xml" not in names
                        or "[Content_Types].xml" not in names
                    ):
                        raise ValueError("File content does not match XLSX format")
                detected_mime = MIME_BY_EXTENSION[extension]
            except zipfile.BadZipFile as exc:
                raise ValueError("Invalid Office document") from exc
    elif extension == ".csv":
        if b"\x00" in raw_bytes:
            raise ValueError("Invalid CSV binary content")
        try:
            raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("CSV must contain UTF-8 text") from exc
        detected_mime = "text/csv"

    if detected_mime is None:
        raise ValueError("File content does not match its extension")

    normalized_content_type = (content_type or "").split(";", 1)[0].strip().lower()
    if normalized_content_type and normalized_content_type not in {
        detected_mime,
        "application/octet-stream",
    }:
        raise ValueError("File MIME type does not match its extension")

    return safe_name, detected_mime

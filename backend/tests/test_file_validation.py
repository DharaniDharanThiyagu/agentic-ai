import pytest

from app.services.file_validation import validate_file


def test_rejects_executable_extension():
    with pytest.raises(ValueError, match="Unsupported file type"):
        validate_file("payload.exe", "application/octet-stream", b"MZ")


def test_rejects_mismatched_pdf_content():
    with pytest.raises(ValueError, match="does not match"):
        validate_file("report.pdf", "application/pdf", b"plain text")


def test_accepts_pdf_signature():
    name, mime = validate_file(
        "report.pdf",
        "application/pdf",
        b"%PDF-1.7\n1 0 obj\n",
    )
    assert name == "report.pdf"
    assert mime == "application/pdf"


def test_accepts_png_signature():
    name, mime = validate_file(
        "image.png",
        "image/png",
        b"\x89PNG\r\n\x1a\npayload",
    )
    assert name == "image.png"
    assert mime == "image/png"

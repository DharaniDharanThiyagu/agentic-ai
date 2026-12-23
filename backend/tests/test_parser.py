from app.services.document_parser import chunk_text


def test_chunk_text_empty_returns_empty_list():
    assert chunk_text("") == []


def test_chunk_text_creates_overlapping_chunks():
    text = "A" * 1000
    chunks = chunk_text(text, chunk_size=400, overlap=100)

    assert len(chunks) == 3
    assert len(chunks[0]) == 400
    # Verify tail overlaps start of next chunk
    assert chunks[0][-100:] == chunks[1][:100]
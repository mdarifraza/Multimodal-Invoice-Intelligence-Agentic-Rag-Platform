import io

import pymupdf
import pytest
from PIL import Image

from src.ingestion import IngestionError, load_document


def test_rejects_garbage():
    with pytest.raises(IngestionError):
        load_document(b"this is not a document")


def test_blank_pdf_is_rejected():
    doc = pymupdf.open()
    doc.new_page()
    with pytest.raises(IngestionError):
        load_document(doc.tobytes())


def test_multipage_pdf_drops_blank_pages_and_reindexes():
    doc = pymupdf.open()
    doc.new_page()                                   # blank
    p = doc.new_page(); p.insert_text((50, 80), "Hello Invoice Total 100.00 Rs", fontsize=12)
    pages = load_document(doc.tobytes())
    assert len(pages) == 1 and pages[0].index == 0
    assert all(w.page == 0 for w in pages[0].native_words)


def test_blank_image_rejected_and_text_image_accepted():
    blank = io.BytesIO(); Image.new("RGB", (400, 400), "white").save(blank, format="PNG")
    with pytest.raises(IngestionError):
        load_document(blank.getvalue())
    img = Image.new("RGB", (400, 400), "white")
    for x in range(50, 350):
        for y in range(100, 130):
            img.putpixel((x, y), (0, 0, 0))
    buf = io.BytesIO(); img.save(buf, format="PNG")
    assert len(load_document(buf.getvalue())) == 1

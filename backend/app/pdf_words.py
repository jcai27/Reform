"""Extracts words with bounding boxes from each page of a PDF.

Digital PDFs already have an embedded text layer, which PyMuPDF reads
directly. Scanned documents (very common in freight forwarding -- faxed or
photographed BOLs) have no text layer, so we fall back to OCR via
pytesseract to recover word-level positions. If tesseract isn't installed
on the host, we degrade gracefully: the LLM can still read values off the
page image, we just won't be able to locate/highlight them.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import pymupdf as fitz

try:
    import pytesseract
    from PIL import Image

    OCR_AVAILABLE = True
except ImportError:  # pragma: no cover - optional dependency
    OCR_AVAILABLE = False

MIN_WORDS_BEFORE_OCR_FALLBACK = 5
OCR_RENDER_ZOOM = 2.0  # render at 2x for better OCR accuracy


@dataclass
class Word:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    block: int
    line: int
    word_no: int
    # Tesseract's own per-word read-accuracy estimate (0-100), independent of
    # whether the text matches anything -- None for the embedded text layer,
    # since reading an encoded character is exact, not a recognition guess.
    ocr_conf: float | None = None


@dataclass
class PageData:
    page: int
    width: float
    height: float
    words: list[Word]
    ocr_used: bool
    render_png: bytes  # full-page render, used as vision input to the LLM


def _words_from_text_layer(page: fitz.Page) -> list[Word]:
    raw = page.get_text("words")  # (x0,y0,x1,y1,text,block_no,line_no,word_no)
    return [
        Word(text=w[4], x0=w[0], y0=w[1], x1=w[2], y1=w[3], block=w[5], line=w[6], word_no=w[7])
        for w in raw
    ]


def _words_from_ocr(page: fitz.Page) -> list[Word]:
    if not OCR_AVAILABLE:
        return []
    pix = page.get_pixmap(matrix=fitz.Matrix(OCR_RENDER_ZOOM, OCR_RENDER_ZOOM))
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
    words: list[Word] = []
    for i, text in enumerate(data["text"]):
        text = text.strip()
        if not text:
            continue
        # OCR pixel coords -> PDF point coords (undo the render zoom).
        x0 = data["left"][i] / OCR_RENDER_ZOOM
        y0 = data["top"][i] / OCR_RENDER_ZOOM
        x1 = (data["left"][i] + data["width"][i]) / OCR_RENDER_ZOOM
        y1 = (data["top"][i] + data["height"][i]) / OCR_RENDER_ZOOM
        # Tesseract reports -1 for boxes it doesn't consider real text (e.g.
        # block/paragraph-level rows in the same flat table); we've already
        # filtered to non-empty text above, but guard anyway.
        raw_conf = data["conf"][i]
        ocr_conf = float(raw_conf) if raw_conf is not None and float(raw_conf) >= 0 else None
        words.append(
            Word(
                text=text,
                x0=x0,
                y0=y0,
                x1=x1,
                y1=y1,
                block=data["block_num"][i],
                line=data["line_num"][i],
                word_no=data["word_num"][i],
                ocr_conf=ocr_conf,
            )
        )
    return words


def extract_pages(pdf_path: str) -> list[PageData]:
    doc = fitz.open(pdf_path)
    pages: list[PageData] = []
    try:
        for i, page in enumerate(doc):
            words = _words_from_text_layer(page)
            ocr_used = False
            if len(words) < MIN_WORDS_BEFORE_OCR_FALLBACK:
                ocr_words = _words_from_ocr(page)
                if len(ocr_words) > len(words):
                    words = ocr_words
                    ocr_used = True
            pix = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5))
            pages.append(
                PageData(
                    page=i,
                    width=page.rect.width,
                    height=page.rect.height,
                    words=words,
                    ocr_used=ocr_used,
                    render_png=pix.tobytes("png"),
                )
            )
    finally:
        doc.close()
    return pages


def page_text(page_words: list[Word]) -> str:
    ordered = sorted(page_words, key=lambda w: (w.block, w.line, w.word_no))
    return " ".join(w.text for w in ordered)

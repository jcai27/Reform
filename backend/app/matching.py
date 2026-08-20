"""Maps an LLM-extracted snippet back to its bounding box(es) on the page.

The LLM is asked to return the verbatim source text it read each value
from. We independently re-locate that text in the page's own word/bbox
index (extracted separately via PyMuPDF or OCR) using fuzzy alignment.
This "grounding" step is what lets us (a) draw a highlight box and (b)
sanity-check the LLM's self-reported confidence against something
verifiable -- if we can't find the text it claims to have read, that's a
strong, independent signal the value is untrustworthy, regardless of how
confident the model says it is.
"""

from __future__ import annotations

from dataclasses import dataclass

from rapidfuzz import fuzz

from .models import BBox
from .pdf_words import PageData, Word, reading_order

MATCH_SCORE_THRESHOLD = 55.0


@dataclass
class MatchResult:
    page: int
    score: float
    rects: list[tuple[float, float, float, float]]  # one per source line
    ocr_confidence: float | None  # mean Tesseract conf (0-1) of matched words, if OCR'd


def _ordered_words(words: list[Word]) -> list[Word]:
    # Same visual reading order used to build the LLM's transcript
    # (pdf_words.page_text), so a phrase that's contiguous in what the model
    # read is also contiguous in what we search here.
    return reading_order(words)


def _build_page_text(words: list[Word]) -> tuple[str, list[Word]]:
    """Joins words with single spaces, returns text plus the word list in
    the same order so char offsets can be mapped back to words."""
    ordered = _ordered_words(words)
    return " ".join(w.text for w in ordered), ordered


def _char_offsets(ordered_words: list[Word]) -> list[tuple[int, int]]:
    offsets = []
    cursor = 0
    for w in ordered_words:
        start = cursor
        end = start + len(w.text)
        offsets.append((start, end))
        cursor = end + 1  # +1 for the joining space
    return offsets


def _words_to_line_rects(words: list[Word]) -> list[tuple[float, float, float, float]]:
    """Groups matched words by (block, line) and unions each group's bbox
    so a multi-line match (e.g. a wrapped address) yields one rect per
    line instead of one rect spanning unrelated space in between."""
    by_line: dict[tuple[int, int], list[Word]] = {}
    for w in words:
        by_line.setdefault((w.block, w.line), []).append(w)
    rects = []
    for _, group in sorted(by_line.items()):
        x0 = min(w.x0 for w in group)
        y0 = min(w.y0 for w in group)
        x1 = max(w.x1 for w in group)
        y1 = max(w.y1 for w in group)
        rects.append((x0, y0, x1, y1))
    return rects


def _mean_ocr_confidence(words: list[Word]) -> float | None:
    confs = [w.ocr_conf for w in words if w.ocr_conf is not None]
    if not confs:
        return None
    return (sum(confs) / len(confs)) / 100.0


def _match_in_words(query: str, words: list[Word]) -> tuple[float, list[Word]] | None:
    if not words:
        return None
    page_text, ordered_words = _build_page_text(words)
    if not page_text:
        return None
    offsets = _char_offsets(ordered_words)

    alignment = fuzz.partial_ratio_alignment(query, page_text.lower())
    if alignment is None or alignment.score < MATCH_SCORE_THRESHOLD:
        return None

    matched_words = [
        w
        for w, (start, end) in zip(ordered_words, offsets)
        if start < alignment.dest_end and end > alignment.dest_start
    ]
    if not matched_words:
        return None
    return alignment.score, matched_words


def find_snippet(
    snippet: str,
    pages: list[PageData],
    anchor: BBox | None = None,
    anchor_margin: float = 16.0,
) -> MatchResult | None:
    """Locates `snippet` in the page word index. Short/generic snippets
    (bare numbers, short codes) can ambiguously match more than one spot
    on a page, so when an `anchor` bbox is given (e.g. the line item's own
    description, already matched), we first restrict the search to a
    narrow vertical band around it -- i.e. "the same table row" -- before
    falling back to a full-page search.
    """
    if not snippet or not snippet.strip():
        return None

    query = snippet.strip().lower()

    if anchor is not None:
        anchor_page = next((p for p in pages if p.page == anchor.page), None)
        if anchor_page is not None:
            band_words = [
                w
                for w in anchor_page.words
                if w.y0 >= anchor.y0 - anchor_margin and w.y1 <= anchor.y1 + anchor_margin
            ]
            hit = _match_in_words(query, band_words)
            if hit is not None:
                score, matched_words = hit
                return MatchResult(
                    page=anchor_page.page,
                    score=score,
                    rects=_words_to_line_rects(matched_words),
                    ocr_confidence=_mean_ocr_confidence(matched_words),
                )

    best: MatchResult | None = None
    for page_data in pages:
        hit = _match_in_words(query, page_data.words)
        if hit is None:
            continue
        score, matched_words = hit
        result = MatchResult(
            page=page_data.page,
            score=score,
            rects=_words_to_line_rects(matched_words),
            ocr_confidence=_mean_ocr_confidence(matched_words),
        )
        if best is None or result.score > best.score:
            best = result

    return best

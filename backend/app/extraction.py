from __future__ import annotations

from typing import Any

from .llm import extract_fields
from .matching import find_snippet
from .models import BBox, ExtractionResult, FieldResult, LineItemResult, PageInfo
from .pdf_words import PageData, extract_pages

# When we can't ground a value in the page's own text/word index at all, we
# can't verify it or highlight it -- so we cap confidence low regardless of
# how sure the model claims to be.
UNGROUNDED_CONFIDENCE_CAP = 0.3

# Grounded values blend independent signals into one confidence score:
#   - llm_confidence   the model's own self-reported certainty
#   - grounding_score  whether/how well the model's claimed source text was
#                       actually found in our own text extraction (rapidfuzz
#                       match ratio) -- catches confident-but-wrong answers
#   - ocr_confidence    Tesseract's own per-character read-accuracy estimate,
#                       *only meaningful when OCR did the reading*: it speaks
#                       to whether the scanned characters were legible, which
#                       is a different failure mode than "is this text on the
#                       page at all" (grounding) or "did the model pick the
#                       right value" (llm_confidence)
# Weights are only defined over signals that actually apply: the embedded
# PDF text layer is exact (not a recognition guess), so there is no OCR
# uncertainty to weigh in when OCR wasn't used -- folding in a constant 1.0
# there would just dilute the two signals that are real.
WEIGHTS_WITH_OCR = {"llm": 0.4, "grounding": 0.3, "ocr": 0.3}
WEIGHTS_WITHOUT_OCR = {"llm": 0.5, "grounding": 0.5}

HEADER_FIELD_NAMES = (
    "bill_of_lading_number",
    "invoice_number",
    "shipper_name",
    "shipper_address",
    "consignee_name",
    "consignee_address",
    "total_value_of_goods",
)
LINE_ITEM_FIELD_NAMES = ("quantity", "description", "value", "hts_code")


def _build_field(
    raw: dict[str, Any] | None, pages: list[PageData], anchor: BBox | None = None
) -> FieldResult:
    if raw is None:
        return FieldResult()

    value = raw.get("value")
    source_text = raw.get("source_text")
    llm_confidence = float(raw.get("confidence") or 0.0)

    if value is None or not source_text:
        return FieldResult(
            value=value,
            source_text=source_text,
            llm_confidence=llm_confidence,
            grounding_score=0.0,
            confidence=min(llm_confidence, UNGROUNDED_CONFIDENCE_CAP) * 0.5,
            bboxes=[],
        )

    match = find_snippet(source_text, pages, anchor=anchor)
    if match is None:
        return FieldResult(
            value=value,
            source_text=source_text,
            llm_confidence=llm_confidence,
            grounding_score=0.0,
            confidence=min(llm_confidence, UNGROUNDED_CONFIDENCE_CAP),
            bboxes=[],
        )

    grounding_score = match.score / 100.0
    if match.ocr_confidence is not None:
        w = WEIGHTS_WITH_OCR
        confidence = (
            w["llm"] * llm_confidence + w["grounding"] * grounding_score + w["ocr"] * match.ocr_confidence
        )
    else:
        w = WEIGHTS_WITHOUT_OCR
        confidence = w["llm"] * llm_confidence + w["grounding"] * grounding_score

    bboxes = [
        BBox(page=match.page, x0=r[0], y0=r[1], x1=r[2], y1=r[3]) for r in match.rects
    ]
    return FieldResult(
        value=value,
        source_text=source_text,
        llm_confidence=llm_confidence,
        grounding_score=grounding_score,
        ocr_confidence=match.ocr_confidence,
        confidence=round(confidence, 3),
        bboxes=bboxes,
    )


def _edited_field(value: Any) -> FieldResult:
    # A human-provided correction is treated as ground truth -- full
    # confidence, no grounding claim. We don't attempt to re-locate it on
    # the page: the value was typed free-form (e.g. a raw number rather
    # than "$31,999.50" as printed), so fuzzy-matching it back against the
    # page text would be unreliable, and an incorrect highlight would be
    # worse than none.
    return FieldResult(
        value=value,
        source_text=None,
        llm_confidence=0.0,
        grounding_score=0.0,
        confidence=1.0,
        bboxes=[],
        edited=True,
    )


def apply_edits(
    result: ExtractionResult, fields: dict[str, Any], line_items: dict[int, dict[str, Any]]
) -> ExtractionResult:
    updated = result.model_copy(deep=True)

    for name, value in fields.items():
        if name in HEADER_FIELD_NAMES:
            setattr(updated, name, _edited_field(value))

    for row_index, subfields in line_items.items():
        if not (0 <= row_index < len(updated.line_items)):
            continue
        item = updated.line_items[row_index]
        for name, value in subfields.items():
            if name in LINE_ITEM_FIELD_NAMES:
                setattr(item, name, _edited_field(value))

    return updated


def run_extraction(pdf_path: str) -> ExtractionResult:
    pages = extract_pages(pdf_path)
    raw = extract_fields(pages)

    line_items = []
    for item in raw.get("line_items", []):
        # Description text is the longest/most unique snippet in a line item
        # and therefore the most reliable to locate first; the rest of the
        # row's short/generic values (a bare number, a code) are then
        # searched for near it rather than across the whole page.
        description = _build_field(item.get("description"), pages)
        row_anchor = description.bboxes[0] if description.bboxes else None
        line_items.append(
            LineItemResult(
                quantity=_build_field(item.get("quantity"), pages, anchor=row_anchor),
                description=description,
                value=_build_field(item.get("value"), pages, anchor=row_anchor),
                hts_code=_build_field(item.get("hts_code"), pages, anchor=row_anchor),
            )
        )

    doc_type_raw = raw.get("document_type") or {}

    return ExtractionResult(
        document_type=doc_type_raw.get("value") or "other",
        document_type_confidence=float(doc_type_raw.get("confidence") or 0.0),
        bill_of_lading_number=_build_field(raw.get("bill_of_lading_number"), pages),
        invoice_number=_build_field(raw.get("invoice_number"), pages),
        shipper_name=_build_field(raw.get("shipper_name"), pages),
        shipper_address=_build_field(raw.get("shipper_address"), pages),
        consignee_name=_build_field(raw.get("consignee_name"), pages),
        consignee_address=_build_field(raw.get("consignee_address"), pages),
        total_value_of_goods=_build_field(raw.get("total_value_of_goods"), pages),
        line_items=line_items,
        pages=[
            PageInfo(page=p.page, width=p.width, height=p.height, ocr_used=p.ocr_used)
            for p in pages
        ],
    )

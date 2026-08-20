from __future__ import annotations

from typing import Any

from rapidfuzz import fuzz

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


DUPLICATE_DESCRIPTION_SIMILARITY = 90.0
# Matched description boxes this close together vertically, on the same
# page, are almost certainly the same physical table row re-extracted --
# not a coincidence.
DUPLICATE_Y_TOLERANCE = 6.0


def _same_bbox_row(a: LineItemResult, b: LineItemResult) -> bool:
    a_box = a.description.bboxes[0] if a.description.bboxes else None
    b_box = b.description.bboxes[0] if b.description.bboxes else None
    if a_box is None or b_box is None or a_box.page != b_box.page:
        return False
    a_center = (a_box.y0 + a_box.y1) / 2
    b_center = (b_box.y0 + b_box.y1) / 2
    return abs(a_center - b_center) <= DUPLICATE_Y_TOLERANCE


def _same_field_values(a: LineItemResult, b: LineItemResult) -> bool:
    # Every sub-field that's populated on BOTH sides must agree -- a
    # coincidentally-matching description alone (e.g. two genuinely
    # different "Screw" rows) shouldn't be collapsed.
    for name in ("hts_code", "quantity", "value"):
        av, bv = getattr(a, name).value, getattr(b, name).value
        if av is not None and bv is not None and av != bv:
            return False
    desc_a = str(a.description.value or "").strip().lower()
    desc_b = str(b.description.value or "").strip().lower()
    if not desc_a or not desc_b:
        return False
    return fuzz.ratio(desc_a, desc_b) >= DUPLICATE_DESCRIPTION_SIMILARITY


def _dedupe_line_items(items: list[LineItemResult]) -> list[LineItemResult]:
    """Safety net for the model re-extracting the same physical table row
    twice (e.g. a summary section restating a row already in the main
    table). Two rows are treated as duplicates if they're grounded to
    (almost) the same spot on the page, or -- if grounding didn't succeed
    for one of them -- if every populated field matches and the
    descriptions are near-identical."""
    kept: list[LineItemResult] = []
    for item in items:
        if any(_same_bbox_row(item, existing) or _same_field_values(item, existing) for existing in kept):
            continue
        kept.append(item)
    return kept


def _build_line_item(item: dict[str, Any], pages: list[PageData]) -> LineItemResult:
    raw_by_name = {
        "quantity": item.get("quantity"),
        "description": item.get("description"),
        "value": item.get("value"),
        "hts_code": item.get("hts_code"),
    }

    # Pass 1: ground each sub-field independently, full-page. Whichever one
    # grounds most confidently becomes the anchor for the others (a narrow
    # vertical band around it, i.e. "the same table row") in pass 2. This is
    # deliberately not always `description`: a short/generic description
    # ("SCREW") can be more ambiguous across a page than a specific dollar
    # value, while for other documents (long unique descriptions vs. bare
    # quantities) it's the reverse -- picking per-row avoids baking in an
    # assumption that only holds for some document layouts.
    initial = {name: _build_field(raw, pages) for name, raw in raw_by_name.items()}
    anchor_name = max(initial, key=lambda name: initial[name].grounding_score)
    anchor_field = initial[anchor_name]

    if not anchor_field.bboxes:
        return LineItemResult(**initial)

    final = dict(initial)
    for name, raw in raw_by_name.items():
        if name == anchor_name:
            continue
        reanchored = _build_field(raw, pages, anchor=anchor_field.bboxes[0])
        # Only prefer the anchored result if it actually found something --
        # otherwise keep the pass-1 full-page match rather than losing it.
        if reanchored.bboxes:
            final[name] = reanchored

    return LineItemResult(**final)


def run_extraction(pdf_path: str) -> ExtractionResult:
    pages = extract_pages(pdf_path)
    raw = extract_fields(pages)

    line_items = [_build_line_item(item, pages) for item in raw.get("line_items", [])]
    line_items = _dedupe_line_items(line_items)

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

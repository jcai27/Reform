from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel

DocumentType = Literal["bill_of_lading", "commercial_invoice", "other"]


class BBox(BaseModel):
    page: int
    x0: float
    y0: float
    x1: float
    y1: float


class FieldResult(BaseModel):
    value: Optional[Any] = None
    source_text: Optional[str] = None
    llm_confidence: float = 0.0
    grounding_score: float = 0.0
    ocr_confidence: Optional[float] = None
    confidence: float = 0.0
    bboxes: list[BBox] = []
    edited: bool = False


class LineItemResult(BaseModel):
    quantity: FieldResult
    description: FieldResult
    value: FieldResult
    hts_code: FieldResult


class PageInfo(BaseModel):
    page: int
    width: float
    height: float
    ocr_used: bool = False


class ExtractionResult(BaseModel):
    document_type: DocumentType = "other"
    document_type_confidence: float = 0.0
    bill_of_lading_number: FieldResult
    invoice_number: FieldResult
    shipper_name: FieldResult
    shipper_address: FieldResult
    consignee_name: FieldResult
    consignee_address: FieldResult
    total_value_of_goods: FieldResult
    line_items: list[LineItemResult]
    pages: list[PageInfo]


class SaveEditsRequest(BaseModel):
    """A partial update from a human correction in the UI. Only the fields
    actually touched are included -- anything omitted keeps its existing
    AI-extracted value, confidence, and bounding box untouched."""

    fields: dict[str, Any] = {}
    line_items: dict[int, dict[str, Any]] = {}


class DocumentMeta(BaseModel):
    id: str
    filename: str
    num_pages: int
    uploaded_at: str
    extracted: bool = False
    document_type: Optional[DocumentType] = None

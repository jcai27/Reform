from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel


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
    confidence: float = 0.0
    bboxes: list[BBox] = []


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
    bill_of_lading_number: FieldResult
    invoice_number: FieldResult
    shipper_name: FieldResult
    shipper_address: FieldResult
    consignee_name: FieldResult
    consignee_address: FieldResult
    total_value_of_goods: FieldResult
    line_items: list[LineItemResult]
    pages: list[PageInfo]


class DocumentMeta(BaseModel):
    id: str
    filename: str
    num_pages: int
    uploaded_at: str
    extracted: bool = False

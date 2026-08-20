from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone

import pymupdf as fitz

from . import db
from .models import DocumentMeta, ExtractionResult

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")


def _doc_dir(doc_id: str) -> str:
    return os.path.join(DATA_DIR, doc_id)


def save_upload(filename: str, content: bytes) -> DocumentMeta:
    doc_id = uuid.uuid4().hex
    d = _doc_dir(doc_id)
    os.makedirs(d, exist_ok=True)

    pdf_path = os.path.join(d, "original.pdf")
    with open(pdf_path, "wb") as f:
        f.write(content)

    with fitz.open(pdf_path) as doc:
        num_pages = doc.page_count

    meta = DocumentMeta(
        id=doc_id,
        filename=filename,
        num_pages=num_pages,
        uploaded_at=datetime.now(timezone.utc).isoformat(),
        extracted=False,
    )
    with open(os.path.join(d, "meta.json"), "w") as f:
        f.write(meta.model_dump_json())
    return meta


def get_pdf_path(doc_id: str) -> str | None:
    path = os.path.join(_doc_dir(doc_id), "original.pdf")
    return path if os.path.exists(path) else None


def get_meta(doc_id: str) -> DocumentMeta | None:
    path = os.path.join(_doc_dir(doc_id), "meta.json")
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return DocumentMeta.model_validate_json(f.read())


def _save_meta(meta: DocumentMeta) -> None:
    with open(os.path.join(_doc_dir(meta.id), "meta.json"), "w") as f:
        f.write(meta.model_dump_json())


def get_cached_extraction(doc_id: str) -> ExtractionResult | None:
    path = os.path.join(_doc_dir(doc_id), "extraction.json")
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return ExtractionResult.model_validate_json(f.read())


def save_extraction(doc_id: str, result: ExtractionResult) -> None:
    with open(os.path.join(_doc_dir(doc_id), "extraction.json"), "w") as f:
        f.write(result.model_dump_json())
    meta = get_meta(doc_id)
    if meta:
        meta.extracted = True
        meta.document_type = result.document_type
        _save_meta(meta)
        db.upsert_extraction(doc_id, meta.filename, meta.uploaded_at, result)


def list_documents() -> list[DocumentMeta]:
    if not os.path.isdir(DATA_DIR):
        return []
    metas = []
    for doc_id in os.listdir(DATA_DIR):
        meta = get_meta(doc_id)
        if meta:
            metas.append(meta)
    return sorted(metas, key=lambda m: m.uploaded_at, reverse=True)

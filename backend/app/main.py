from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from . import db, storage
from .extraction import apply_edits, run_extraction
from .models import DocumentMeta, ExtractionResult, SaveEditsRequest

db.init_db()

app = FastAPI(title="Reform Document Portal API")

_default_origins = "http://localhost:5173,http://localhost:5174,http://127.0.0.1:5173"
allowed_origins = os.environ.get("CORS_ORIGINS", _default_origins).split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

MAX_UPLOAD_BYTES = 20 * 1024 * 1024


@app.post("/api/documents", response_model=DocumentMeta)
async def upload_document(file: UploadFile) -> DocumentMeta:
    if file.content_type != "application/pdf" and not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are supported.")
    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(400, "File too large (max 20MB).")
    return storage.save_upload(file.filename, content)


@app.get("/api/documents", response_model=list[DocumentMeta])
async def list_documents() -> list[DocumentMeta]:
    return storage.list_documents()


@app.get("/api/documents/{doc_id}", response_model=DocumentMeta)
async def get_document(doc_id: str) -> DocumentMeta:
    meta = storage.get_meta(doc_id)
    if meta is None:
        raise HTTPException(404, "Document not found.")
    return meta


@app.get("/api/documents/{doc_id}/file")
async def get_document_file(doc_id: str) -> FileResponse:
    path = storage.get_pdf_path(doc_id)
    if path is None:
        raise HTTPException(404, "Document not found.")
    return FileResponse(path, media_type="application/pdf")


@app.post("/api/documents/{doc_id}/extract", response_model=ExtractionResult)
async def extract_document(doc_id: str, force: bool = False) -> ExtractionResult:
    path = storage.get_pdf_path(doc_id)
    if path is None:
        raise HTTPException(404, "Document not found.")

    if not force:
        cached = storage.get_cached_extraction(doc_id)
        if cached is not None:
            return cached

    try:
        result = run_extraction(path)
    except Exception as e:  # surface a clean error to the frontend
        raise HTTPException(502, f"Extraction failed: {e}") from e

    storage.save_extraction(doc_id, result)
    return result


@app.post("/api/documents/{doc_id}/edits", response_model=ExtractionResult)
async def save_edits(doc_id: str, edits: SaveEditsRequest) -> ExtractionResult:
    cached = storage.get_cached_extraction(doc_id)
    if cached is None:
        raise HTTPException(404, "No extraction on record for this document yet.")

    updated = apply_edits(cached, edits.fields, edits.line_items)
    storage.save_extraction(doc_id, updated)
    return updated


@app.get("/api/records")
async def list_records() -> list[dict]:
    """Structured, queryable extracted data across all documents (from SQLite),
    as opposed to /api/documents which lists upload metadata from disk."""
    return db.list_documents_data()


@app.get("/api/records/{doc_id}")
async def get_record(doc_id: str) -> dict:
    record = db.get_document_data(doc_id)
    if record is None:
        raise HTTPException(404, "No extracted record for this document.")
    return record


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok"}

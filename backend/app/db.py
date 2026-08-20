"""Relational storage for the extracted shipment data itself (the fields
the ops team actually wants to query/report on: BOL #, invoice #, parties,
line items, totals, document type). This is separate from the per-document
extraction.json sidecar file, which additionally carries page geometry
(bounding boxes, source text, grounding scores) needed to draw highlights
in the PDF viewer -- that's presentation detail tied to one document's
rendering, not business data, so it stays out of the database.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from typing import Iterator

from .models import ExtractionResult

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "reform.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    uploaded_at TEXT NOT NULL,
    document_type TEXT,
    document_type_confidence REAL,
    bill_of_lading_number TEXT,
    bill_of_lading_number_confidence REAL,
    invoice_number TEXT,
    invoice_number_confidence REAL,
    shipper_name TEXT,
    shipper_name_confidence REAL,
    shipper_address TEXT,
    shipper_address_confidence REAL,
    consignee_name TEXT,
    consignee_name_confidence REAL,
    consignee_address TEXT,
    consignee_address_confidence REAL,
    total_value_of_goods REAL,
    total_value_of_goods_confidence REAL
);

CREATE TABLE IF NOT EXISTS line_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    row_index INTEGER NOT NULL,
    quantity REAL,
    quantity_confidence REAL,
    description TEXT,
    description_confidence REAL,
    value REAL,
    value_confidence REAL,
    hts_code TEXT,
    hts_code_confidence REAL
);

CREATE INDEX IF NOT EXISTS idx_line_items_document_id ON line_items(document_id);
"""


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with _connect() as conn:
        conn.executescript(SCHEMA)


def upsert_extraction(doc_id: str, filename: str, uploaded_at: str, result: ExtractionResult) -> None:
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO documents (
                id, filename, uploaded_at, document_type, document_type_confidence,
                bill_of_lading_number, bill_of_lading_number_confidence,
                invoice_number, invoice_number_confidence,
                shipper_name, shipper_name_confidence,
                shipper_address, shipper_address_confidence,
                consignee_name, consignee_name_confidence,
                consignee_address, consignee_address_confidence,
                total_value_of_goods, total_value_of_goods_confidence
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                filename=excluded.filename,
                uploaded_at=excluded.uploaded_at,
                document_type=excluded.document_type,
                document_type_confidence=excluded.document_type_confidence,
                bill_of_lading_number=excluded.bill_of_lading_number,
                bill_of_lading_number_confidence=excluded.bill_of_lading_number_confidence,
                invoice_number=excluded.invoice_number,
                invoice_number_confidence=excluded.invoice_number_confidence,
                shipper_name=excluded.shipper_name,
                shipper_name_confidence=excluded.shipper_name_confidence,
                shipper_address=excluded.shipper_address,
                shipper_address_confidence=excluded.shipper_address_confidence,
                consignee_name=excluded.consignee_name,
                consignee_name_confidence=excluded.consignee_name_confidence,
                consignee_address=excluded.consignee_address,
                consignee_address_confidence=excluded.consignee_address_confidence,
                total_value_of_goods=excluded.total_value_of_goods,
                total_value_of_goods_confidence=excluded.total_value_of_goods_confidence
            """,
            (
                doc_id,
                filename,
                uploaded_at,
                result.document_type,
                result.document_type_confidence,
                result.bill_of_lading_number.value,
                result.bill_of_lading_number.confidence,
                result.invoice_number.value,
                result.invoice_number.confidence,
                result.shipper_name.value,
                result.shipper_name.confidence,
                result.shipper_address.value,
                result.shipper_address.confidence,
                result.consignee_name.value,
                result.consignee_name.confidence,
                result.consignee_address.value,
                result.consignee_address.confidence,
                result.total_value_of_goods.value,
                result.total_value_of_goods.confidence,
            ),
        )

        conn.execute("DELETE FROM line_items WHERE document_id = ?", (doc_id,))
        conn.executemany(
            """
            INSERT INTO line_items (
                document_id, row_index, quantity, quantity_confidence,
                description, description_confidence, value, value_confidence,
                hts_code, hts_code_confidence
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    doc_id,
                    i,
                    item.quantity.value,
                    item.quantity.confidence,
                    item.description.value,
                    item.description.confidence,
                    item.value.value,
                    item.value.confidence,
                    item.hts_code.value,
                    item.hts_code.confidence,
                )
                for i, item in enumerate(result.line_items)
            ],
        )


def _row_to_dict(cursor: sqlite3.Cursor, row: tuple) -> dict:
    return {col[0]: val for col, val in zip(cursor.description, row)}


def get_document_data(doc_id: str) -> dict | None:
    with _connect() as conn:
        conn.row_factory = None
        cur = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,))
        row = cur.fetchone()
        if row is None:
            return None
        doc = _row_to_dict(cur, row)

        cur = conn.execute(
            "SELECT * FROM line_items WHERE document_id = ? ORDER BY row_index", (doc_id,)
        )
        doc["line_items"] = [_row_to_dict(cur, r) for r in cur.fetchall()]
        return doc


def list_documents_data() -> list[dict]:
    with _connect() as conn:
        cur = conn.execute("SELECT * FROM documents ORDER BY uploaded_at DESC")
        return [_row_to_dict(cur, r) for r in cur.fetchall()]

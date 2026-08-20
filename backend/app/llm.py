from __future__ import annotations

import base64
import json
import os

from openai import OpenAI

from .pdf_words import PageData, page_text

MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")

_STRING_FIELD = {
    "type": "object",
    "properties": {
        "value": {"type": ["string", "null"]},
        "source_text": {"type": ["string", "null"]},
        "confidence": {"type": "number"},
    },
    "required": ["value", "source_text", "confidence"],
    "additionalProperties": False,
}

_NUMBER_FIELD = {
    "type": "object",
    "properties": {
        "value": {"type": ["number", "null"]},
        "source_text": {"type": ["string", "null"]},
        "confidence": {"type": "number"},
    },
    "required": ["value", "source_text", "confidence"],
    "additionalProperties": False,
}

_DOCUMENT_TYPE_FIELD = {
    "type": "object",
    "properties": {
        "value": {"type": "string", "enum": ["bill_of_lading", "commercial_invoice", "other"]},
        "confidence": {"type": "number"},
    },
    "required": ["value", "confidence"],
    "additionalProperties": False,
}

_LINE_ITEM = {
    "type": "object",
    "properties": {
        "quantity": _NUMBER_FIELD,
        "description": _STRING_FIELD,
        "value": _NUMBER_FIELD,
        "hts_code": _STRING_FIELD,
    },
    "required": ["quantity", "description", "value", "hts_code"],
    "additionalProperties": False,
}

RESPONSE_SCHEMA = {
    "name": "shipping_document_extraction",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "document_type": _DOCUMENT_TYPE_FIELD,
            "bill_of_lading_number": _STRING_FIELD,
            "invoice_number": _STRING_FIELD,
            "shipper_name": _STRING_FIELD,
            "shipper_address": _STRING_FIELD,
            "consignee_name": _STRING_FIELD,
            "consignee_address": _STRING_FIELD,
            "total_value_of_goods": _NUMBER_FIELD,
            "line_items": {"type": "array", "items": _LINE_ITEM},
        },
        "required": [
            "document_type",
            "bill_of_lading_number",
            "invoice_number",
            "shipper_name",
            "shipper_address",
            "consignee_name",
            "consignee_address",
            "total_value_of_goods",
            "line_items",
        ],
        "additionalProperties": False,
    },
}

SYSTEM_PROMPT = """You are a freight-forwarding operations analyst extracting structured \
data from a shipping document, possibly spanning multiple pages. The document is usually \
either a Bill of Lading OR a Commercial Invoice (not necessarily both) -- classify which \
one via "document_type": "bill_of_lading" if it's primarily a carrier's bill of lading \
(consignment/waybill terms, carrier/vessel details, a B/L number as the primary \
reference), "commercial_invoice" if it's primarily a sales/customs invoice (invoice \
number as the primary reference, itemized goods with unit prices for customs valuation), \
or "other" if it's neither. Regardless of document_type, still extract every other field \
below if present -- a commercial invoice sometimes also carries a bill of lading number \
and vice versa.

For every field below document_type:
- "value" is the extracted value (correct type: string or number). Use null if the field \
does not appear anywhere in the document.
- "source_text" MUST be the exact verbatim substring, copied character-for-character from \
the provided page text, that you read the value from. Do not paraphrase, reformat, or \
correct it. This is used to programmatically locate the value on the page, so precision \
matters more than tidiness. If the value is only visible in the page image (e.g. a stamp, \
or the text layer OCR garbled it) and not in the extracted text, copy the closest matching \
fragment of the page text instead, or set it to null if there is truly no matching text.
- "confidence" is your own 0-1 estimate of how certain you are the value is correct for \
this document type, based on legibility, ambiguity, and whether it appears in an expected \
location for this field.

Extract every line item you can find in any goods/cargo table, including quantity, \
description, value, and HTS/HS code for each. If a sub-field of a line item is missing, \
set it to null with confidence 0 rather than guessing.

total_value_of_goods is the total declared value of goods across the whole document (not \
freight charges), usually a grand total near the goods table.
"""


def _encode_image(png_bytes: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")


def build_messages(pages: list[PageData]) -> list[dict]:
    transcript_parts = []
    for p in pages:
        text = page_text(p.words)
        transcript_parts.append(f"[PAGE {p.page + 1} TEXT]\n{text if text else '(no extracted text)'}")
    transcript = "\n\n".join(transcript_parts)

    content: list[dict] = [
        {
            "type": "text",
            "text": (
                "Document text extracted page-by-page follows, then a rendered image of "
                "each page for visual context (tables, stamps, layout). Extract the "
                "required fields.\n\n" + transcript
            ),
        }
    ]
    for p in pages:
        content.append({"type": "image_url", "image_url": {"url": _encode_image(p.render_png)}})

    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": content},
    ]


def extract_fields(pages: list[PageData]) -> dict:
    client = OpenAI()
    messages = build_messages(pages)
    response = client.chat.completions.create(
        model=MODEL,
        messages=messages,
        response_format={"type": "json_schema", "json_schema": RESPONSE_SCHEMA},
        temperature=0,
    )
    return json.loads(response.choices[0].message.content)

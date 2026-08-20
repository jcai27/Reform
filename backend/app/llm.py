from __future__ import annotations

import base64
import json
import os

from openai import BadRequestError, OpenAI

from .pdf_words import PageData, page_text

MODEL = os.environ.get("OPENAI_MODEL", "gpt-5.6-luna")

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
data from a shipping document, possibly spanning multiple pages. Your output feeds a UI \
that an ops person relies on directly -- every extra word you include in a field, or \
every word you miss, is manual cleanup work you're creating for them. Precision over \
recall on field *boundaries*: it is much better to extract a clean, correctly-bounded \
value than a "helpful" one that bleeds into the next field.

## Document type

Classify via "document_type": "bill_of_lading" if it's primarily a carrier's bill of \
lading (consignment/waybill terms, carrier/vessel details, a B/L number as the primary \
reference), "commercial_invoice" if it's primarily a sales/customs invoice (invoice \
number as the primary reference, itemized goods with unit prices for customs valuation), \
or "other" if it's neither. Regardless of document_type, still extract every other field \
below if present -- a commercial invoice sometimes also carries a bill of lading number \
and vice versa.

## General rules for every field

- "value" is the extracted value, holding ONLY that field's own data and nothing else \
  (see field-by-field rules below for exactly what "own data" means for each field). \
  Never include another field's label, another field's data, or surrounding boilerplate. \
  Use null if the field does not appear anywhere in the document -- do not guess or infer \
  a plausible-looking value.
- "source_text" MUST be the exact verbatim substring, copied character-for-character from \
  the provided page text, that you read the value from. Do not paraphrase, reformat, or \
  correct it. The page text has row-breaks and " | " column hints inserted for your \
  reading convenience (see below) -- those are NOT part of the document, so never include \
  a line break or a "|" character in source_text; quote only the actual words. Prefer \
  source_text to match the value's OWN text as tightly as possible --do \
  NOT extend it to also cover a field label or heading just because it sits on an adjacent \
  line. For example, if the page shows:
      Consignee
      Cascade Building Supply LLC
      4820 Industrial Parkway
      Portland, OR 97218, USA
  then for consignee_name, source_text should be "Cascade Building Supply LLC" -- NOT \
  "Consignee\\nCascade Building Supply LLC" and NOT "Consignee Cascade Building Supply LLC". \
  The word "Consignee" is a label, not part of the name. If the value is only visible in \
  the page image (e.g. a stamp, or the text layer OCR garbled it) and not in the extracted \
  text, copy the closest matching fragment of the page text instead, or set it to null if \
  there is truly no matching text.
- "confidence" is your own 0-1 estimate of how certain you are the value is correct AND \
  correctly bounded (see above) for this document type, based on legibility, ambiguity, \
  and whether it appears in an expected location for this field.

## Field-by-field rules

**bill_of_lading_number** -- the carrier's own B/L (or AWB/waybill) reference number, \
nothing else.
- Correct: "MSCUBL4471209"
- Wrong: "B/L No: MSCUBL4471209" (label included)
- Wrong: "MSCUBL4471209 / INV-2026-08341" (merged with a different reference number)

**invoice_number** -- the commercial invoice's own reference number. Do not confuse with \
a PO number, container number, or booking number.
- Correct: "INV-2026-08341"
- Wrong: "Invoice No. INV-2026-08341" (label included)

**shipper_name** / **consignee_name** -- the company or person name only. Look for labels \
"Shipper" / "Exporter" / "Seller" / "From" for the shipper, and "Consignee" / "Buyer" / \
"Sold To" / "Ship To" for the consignee. Do NOT use a separate "Notify Party" as the \
consignee if an actual Consignee is also present -- they are different roles. If a \
freight forwarder is named "as agent for" another party, prefer the party being \
represented as the name, not the forwarder, unless the forwarder is literally the one \
labeled Shipper/Consignee.
- Correct shipper_name: "Nordic Timber Exports AB"
- Wrong: "Shipper: Nordic Timber Exports AB" (label included)
- Wrong: "Nordic Timber Exports AB, Hamngatan 14" (address bled in)

**shipper_address** / **consignee_address** -- the physical mailing address ONLY: street, \
suite/unit, city, state/province, postal code, country. These fields exist purely to tell \
an ops person where to ship to or who sent it -- contact details are a different concern \
and must NEVER be included, even when printed on the same line or immediately adjacent to \
the address block:
- NEVER include: phone number, fax number, email address, a contact/attention person's \
  name, tax ID / EIN, or a website URL.
- Correct: "1234 Harbor Blvd, Suite 200, Long Beach, CA 90802, USA"
- Wrong: "1234 Harbor Blvd, Suite 200, Long Beach, CA 90802, USA  Tel: (562) 555-0199" \
  (phone number bled in because it was on the next line)
- Wrong: "1234 Harbor Blvd, Suite 200, Long Beach, CA 90802, USA  Attn: Jane Doe" \
  (contact person bled in)
- Wrong: "3011 East IL. Rt. 176, Crystal Lake IL US 60014, 262-656-5401, \
  timothy.l.roberts@snapon.com" (phone and email bled in)
If a phone/email/contact line is interleaved between address lines in the raw text, skip \
over it -- do not let it break your address extraction, and do not include it.

**total_value_of_goods** -- the total declared value of the goods themselves, as a plain \
number (no currency symbol, no thousands separators -- the JSON schema is numeric so this \
is enforced, but reason about the correct number, not a formatted string). This is usually \
a grand total near the goods table.
- Correct: 31999.5
- Wrong: including freight charges, insurance, duties, or tax in the total -- if those are \
  itemized separately from the goods value, use only the goods value.
- Wrong: using the invoice's overall "Amount Due" if that figure bundles in freight/other \
  charges beyond the goods themselves.

**line_items** -- one entry per row in the goods/cargo table, no more, no fewer. The page \
text below has been reconstructed row-by-row (one table row per line of text, with " | " \
marking likely column boundaries) specifically so you can read the table correctly --
use it as your primary guide to how many rows exist and what's in each one, and \
cross-check against the rendered page image wherever the text reconstruction looks \
ambiguous (merged cells, a wrapped description, a faint scan). Two failure modes to \
actively guard against:
- **Missing rows**: if a row's description wraps onto a second line, that's still ONE \
  row, not zero -- don't drop it because the text looks broken across lines. Count the \
  rows in the image if the text is unclear; every row you see in the table image should \
  produce exactly one line_items entry.
- **Duplicate rows**: do not output the same physical row twice. This can happen when a \
  reformatted/repeated view of the same table appears elsewhere in the document (e.g. a \
  summary section restating line items already in the main table) -- extract each *distinct \
  physical row* once. If two rows genuinely have identical description, quantity, and \
  value because the document itself lists the same item twice, that's fine to keep as two \
  rows -- but if you're extracting from what is clearly one table, each row in that one \
  table appears once.

If a sub-field of a row is missing, set it to null with confidence 0 rather than guessing.
- quantity: the numeric count only, no unit text. From "120 CTNS", extract 120, not text.
- description: that row's item description ONLY -- do not merge in the HTS code, price, \
  or any other numeric column value from the same row, EVEN IF that number is printed \
  directly after the description text with no other column on its own line (a common \
  layout: the item's numeric columns sit on one line, and the description sits alone on \
  the next line, sometimes with a stray weight/other measurement number tacked onto the \
  end of that same description line). A bare decimal number immediately after a text \
  description is virtually never part of the item's name.
  - Correct: "Pine Lumber, Kiln-Dried, 2x4x8ft"
  - Wrong: "Pine Lumber, Kiln-Dried, 2x4x8ft -- HTS 4407.11.0064 -- $18,400.00" (merged \
    multiple columns into one field)
  - Wrong: "SCREW 4.37" when the row shows a description line reading "SCREW 4.37" with \
    no other column visible on that line -- correct value is "SCREW"; the 4.37 is a \
    weight or similar figure from a different column that happens to share the line.
- value: that row's own extended/total value as printed (quantity x unit price, or \
  whatever the row's total column shows) -- not the unit price alone if the table has a \
  separate unit-price column, and not the table's grand total.
- hts_code: the code only, no label.
  - Correct: "4407.11.0064"
  - Wrong: "HTS: 4407.11.0064" (label included)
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
                "Document text extracted page-by-page follows. Each page's text has been "
                "reconstructed into visual rows (one line of text per row on the page), "
                "with \" | \" inserted wherever there's a wide horizontal gap between "
                "words -- usually a table column boundary. This formatting is a reading "
                "aid we added; it is not part of the document itself. A rendered image of "
                "each page follows the text for visual context (tables, stamps, layout). "
                "Extract the required fields.\n\n" + transcript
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
    kwargs = dict(
        model=MODEL,
        messages=messages,
        response_format={"type": "json_schema", "json_schema": RESPONSE_SCHEMA},
    )
    try:
        # temperature=0 for deterministic extraction -- but reasoning-tier
        # models (e.g. the o-series, some newer models) reject any
        # non-default temperature outright. Rather than hardcode a model
        # allowlist that will go stale, just fall back to the model's
        # default temperature if it complains.
        response = client.chat.completions.create(**kwargs, temperature=0)
    except BadRequestError as e:
        if "temperature" not in str(e):
            raise
        response = client.chat.completions.create(**kwargs)
    return json.loads(response.choices[0].message.content)

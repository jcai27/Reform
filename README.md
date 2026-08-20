# Reform Document Upload Portal

A document upload portal for freight-forwarding operations teams: upload a Bill of
Lading / Commercial Invoice PDF, get structured shipment data extracted automatically,
see a confidence score for every field, and click any field to see exactly where on the
document it came from.

## Steps to start the services

You need an OpenAI API key (extraction uses `gpt-4o-mini` by default).

### Option A — Docker Compose (recommended)

```bash
cp backend/.env.example backend/.env
# edit backend/.env and set OPENAI_API_KEY=sk-...

docker compose up --build
```

- Frontend: http://localhost:5173
- Backend API: http://localhost:8000 (docs at `/docs`)

### Option B — Run manually

**Backend** (Python 3.11+; PyMuPDF/pydantic-core wheels aren't yet available for 3.14,
so use 3.11–3.13):

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then set OPENAI_API_KEY

uvicorn app.main:app --reload --port 8000
```

OCR fallback for scanned PDFs (see Design) needs the `tesseract` binary on your PATH —
`brew install tesseract` (macOS) or `apt-get install tesseract-ocr` (Linux). It's
optional: without it, the app still extracts values from scanned pages via the model's
vision input, it just can't draw a highlight box for them.

**Frontend:**

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. If your backend isn't on `http://localhost:8000`, set
`VITE_API_BASE` in `frontend/.env.local`.

A synthetic sample document is included at `sample-docs/sample_bol_invoice.pdf` for a
quick first try (real customer documents weren't available, so this was generated with
`sample-docs/generate_sample.py` to exercise every required field).

## Design

### Architecture

```
frontend/  React + Vite + TypeScript, react-pdf (pdf.js) for rendering
backend/   FastAPI (Python), PyMuPDF for PDF parsing, OpenAI for extraction
```

- `POST /api/documents` — upload a PDF, get back a document id.
- `POST /api/documents/{id}/extract` — run (or return cached) extraction.
- `GET /api/documents/{id}/file` — stream the original PDF to the viewer.
- `GET /api/records` / `GET /api/records/{id}` — the extracted business data (see
  Storage below), for reporting/querying across documents.
- `POST /api/documents/{id}/edits` — save manual corrections from the UI (see
  Human corrections below).

### Human corrections

Any field can be corrected in the UI ("Edit data" → edit inline → "Save changes").
A saved edit is treated as ground truth: `confidence` is set to 1.0 and the field is
flagged `edited: true`, distinct from an AI-grounded confidence score (shown as a
blue "Edited" badge in the UI rather than a percentage). We deliberately don't try to
re-locate an edited value on the page to draw a new highlight box: the value was typed
free-form (e.g. `31999.5` rather than "$31,999.50" as printed), so fuzzy-matching it
back against the page text would be unreliable, and a wrong highlight is worse than
none. The save request is a partial diff — only fields actually changed are sent — so
untouched fields keep their original AI confidence and highlight untouched.

### Storage

Two separate stores, for two separate concerns:

- **Filesystem** (`backend/data/{id}/original.pdf` + `extraction.json`) holds the
  original file and the *full* extraction result, including page geometry (bounding
  boxes, source text, grounding scores) that only the PDF viewer needs, to draw
  highlights on one specific document's rendering.
- **SQLite** (`backend/data/reform.db`, via the stdlib `sqlite3` module — no ORM, no
  extra dependency) holds the extracted *business* data in two normalized tables,
  `documents` (one row per document: BOL #, invoice #, shipper/consignee, total value,
  document type, and a confidence column next to every value) and `line_items` (one
  row per line item, foreign-keyed to its document). This is the queryable "what did
  we actually extract" store an ops team would report against — e.g. "every shipment
  from this consignee last month" — independent of any one document's PDF rendering.
  A document set this small doesn't need Postgres; see Improvements for what
  production storage should look like at real scale/concurrency.

### Extraction pipeline

1. **Parse the PDF locally** (`pdf_words.py`) — PyMuPDF pulls every word and its
   bounding box from the embedded text layer. If a page has almost no text (a scan),
   we fall back to Tesseract OCR on a rendered image of that page to recover word
   positions. Either way we end up with a per-page word/bbox index, plus a rendered
   PNG of each page.
2. **Ask the model for structured fields** (`llm.py`) — the transcript (per-page text)
   and the page images are sent together to OpenAI with a strict JSON schema
   (`response_format: json_schema`) covering `document_type` (see below), all the
   required header fields, and a `line_items` array. Sending both text *and* images
   means it still works on scans or pages where the text layer is messy, while text
   keeps token cost down and improves accuracy on digital PDFs. **Critically, every
   field's schema also asks for `source_text`** — the exact verbatim substring the
   model read the value from, not a paraphrase.
3. **Ground each value back to a location** (`matching.py`) — for each field, we take
   the model's `source_text` and independently re-locate it in *our own* word/bbox
   index using fuzzy alignment (`rapidfuzz.fuzz.partial_ratio_alignment`), not the
   model's say-so. If found, that gives us the bounding box(es) to highlight, plus a
   match score.
4. **Combine into a confidence score** (`extraction.py`) — a weighted sum of independent
   signals, not just the model's word for it:
   - `llm_confidence` — the model's own self-reported certainty.
   - `grounding_score` — the fuzzy-match quality of locating the model's claimed
     `source_text` in our own text extraction (step 3). Catches confident-but-wrong
     answers: if the claimed text isn't actually on the page, that's a strong signal
     regardless of how sure the model sounds.
   - `ocr_confidence` — Tesseract's own per-character read-accuracy estimate for the
     matched words, *when OCR did the reading*. This is a different failure mode than
     grounding: it speaks to whether the scanned characters were legible at all, not
     whether the text exists.

   Grounded, non-OCR fields (the common case — a digital PDF's embedded text layer is
   exact, not a recognition guess) blend `0.5 * llm_confidence + 0.5 * grounding_score`.
   When OCR was involved, the weights become `0.4 * llm + 0.3 * grounding + 0.3 * ocr` —
   folding in a constant "1.0" for OCR confidence on non-OCR fields would just dilute
   the two signals that are real, so the weight set adapts to which signals actually
   apply. If the snippet can't be located in the document at all, confidence is capped
   low regardless of how sure the model claims to be.

   **This is the key design decision**: an LLM's self-reported confidence is not
   well-calibrated on its own (models are often equally "confident" whether right or
   wrong), so we don't trust it in isolation — we treat it as one signal among several
   and cross-check it against things we can verify independently. A value we can't find
   gets a low score even if the model swears it's right, because we also can't draw a
   highlight box for it, and an unverifiable highlight-less "high confidence" would be
   actively misleading to an operator.
5. **Row-level anchoring for line items** — short, generic snippets (a bare quantity
   like `"18"`, a currency amount) can ambiguously match more than one spot on a page.
   Since a line item's `description` is normally long and unique, it's grounded first;
   its bounding box is then used as a search anchor (a narrow vertical band, i.e. "the
   same table row") for that row's quantity/value/HTS code, before falling back to a
   full-page search. This measurably fixed real mismatches during testing (a `"18"`
   quantity was initially grounding to an unrelated `"18"` elsewhere on the page).
6. **Classify document type** — real documents in this pipeline aren't necessarily a
   combined BOL+invoice like the sample; they're often *just* a bill of lading or
   *just* a commercial invoice. The model classifies `document_type` directly (with
   its own confidence) based on which set of terms/structure dominates the page — but
   this doesn't gate which fields get extracted. We still attempt every field
   regardless of type, since an invoice sometimes carries a BOL number too and vice
   versa; classification is informational (drives the UI badge and the `document_type`
   column for filtering/reporting in SQLite), not a hard schema switch. There's no
   bounding box for it — it's a property of the whole document, not a located span.

### Frontend

`react-pdf` renders each page to a canvas at a fixed width; highlight boxes are
absolutely-positioned `<div>`s scaled by `renderedWidth / pageWidthInPoints`, using the
same bbox coordinates PyMuPDF reported. Clicking a field in the sidebar (or a line-item
cell) sets an "active" field id, which scrolls the PDF to the right page and emphasizes
that box; all grounded fields are shown at all times with a light tint colored by
confidence tier, so an operator gets an at-a-glance sense of which parts of the
document extracted cleanly.

## Assumptions

- Documents are ≤5 pages (per the brief), text-based or scanned; the OCR fallback is a
  best-effort path for scans, not a full document-AI replacement.
- One user at a time, no auth/multi-tenancy — this is an internal ops tool, not a
  customer-facing product, matching the brief.
- `total_value_of_goods` means total declared value of goods, not freight/insurance
  charges.
- `document_type` is a best-effort classification (`bill_of_lading` /
  `commercial_invoice` / `other`) based on document structure/terminology, not a
  guarantee — a document that's ambiguous (e.g. a commercial invoice that also lists a
  B/L number, which is common) is classified by whichever role dominates the page.
- Line item HTS codes and monetary values are extracted as they appear; no validation
  against real HTS code tables or currency normalization is performed.
- No real customer documents were available, so `sample-docs/sample_bol_invoice.pdf`
  is synthetic, generated to cover every required field for testing/demo purposes.
- Filesystem storage assumes single-instance deployment (no shared/networked disk).

## Improvements

With more time:

- **Persistence**: move from flat files to Postgres + S3/object storage, so the app
  can run as more than one instance and documents survive a redeploy.
- **Editable corrections**: let an operator correct a low-confidence field inline, and
  feed corrections back as few-shot examples or eval data to improve extraction quality
  over time.
- **Better line-item table detection**: the row-anchoring heuristic works well for
  clean tables; a dedicated table-structure model (or a second extraction pass focused
  purely on the goods table) would handle multi-line descriptions and irregular table
  layouts more robustly.
- **Real OCR bounding boxes for scans**: currently OCR is a fallback that recovers
  word positions but hasn't been stress-tested against noisy/low-quality scans, faxes,
  or rotated pages — worth a dedicated evaluation set of real scanned freight
  documents.
- **Batch upload & queue**: today extraction is synchronous per document; a real ops
  team would want to drop in a batch of documents and come back to results, which
  argues for a background job queue and status polling/webhooks instead of a blocking
  request.
- **Confidence calibration**: the weighted-sum formula (blending LLM confidence,
  grounding score, and OCR confidence where applicable) was reasoned from first
  principles, not tuned against labeled data. With a set of real documents and
  known-correct answers, the weights could be calibrated (or replaced with a small
  trained model) instead of fixed constants. A semantic/embedding-based signal (e.g.
  "does this value's surrounding context look like where a consignee address should
  be") was considered and deliberately left out for now — grounding already answers
  the sharper question of whether the exact claimed text exists on the page, which
  matters more for identifiers/codes/addresses than semantic similarity would, and an
  embedding call adds latency/cost for a softer signal. A cheaper version worth
  revisiting: a keyword-proximity check (e.g. does "Consignee" appear near the
  matched location) as a plausibility signal, without a full embedding model.
- **Auth & audit trail**: who uploaded what, when a field was manually corrected, and
  by whom — needed before this could be a real multi-user tool.


Assumptions Made:

I assumed that the tool would be local and we wouldn't have to worry about enterprise applications, so that's why I used sqlite and kept everything from LLM service to OCR on the local machine.

Improvements:

I would move data storage to Postgres, LLM services to a framework like LangGraph, and move general computing services to Google Cloud. This would make the system more scalable and easier to track performance over time.
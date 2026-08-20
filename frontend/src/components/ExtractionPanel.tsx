import { documentTypeLabel } from "../highlights";
import type { ExtractionResult, HighlightableField } from "../types";
import ConfidenceBadge from "./ConfidenceBadge";

interface Props {
  result: ExtractionResult;
  highlights: HighlightableField[];
  activeFieldId: string | null;
  onSelectField: (id: string) => void;
}

function Row({ field, active, onSelect }: { field: HighlightableField; active: boolean; onSelect: () => void }) {
  const found = field.bboxes.length > 0;
  return (
    <button
      className={`field-row ${active ? "active" : ""}`}
      onClick={onSelect}
      disabled={!found}
      title={found ? "Click to locate on document" : "Not found in document"}
    >
      <span className="field-label">{field.label}</span>
      <div className="field-value-line">
        <span className="field-value">{field.value}</span>
        <ConfidenceBadge confidence={field.confidence} found={found} />
      </div>
    </button>
  );
}

const LINE_ITEM_LABELS: Record<"quantity" | "description" | "hts_code" | "value", string> = {
  quantity: "Qty",
  description: "Description",
  hts_code: "HTS Code",
  value: "Value",
};

function LineItemCard({
  rowIndex,
  highlights,
  activeFieldId,
  onSelectField,
}: {
  rowIndex: number;
  highlights: HighlightableField[];
  activeFieldId: string | null;
  onSelectField: (id: string) => void;
}) {
  return (
    <div className="line-item-card">
      <div className="line-item-card-header">Row {rowIndex + 1}</div>
      {(["quantity", "description", "hts_code", "value"] as const).map((sub) => {
        const id = `line-item-${rowIndex}-${sub}`;
        const field = highlights.find((h) => h.id === id)!;
        const found = field.bboxes.length > 0;
        return (
          <button
            key={id}
            className={`line-item-field ${id === activeFieldId ? "active" : ""}`}
            onClick={() => onSelectField(id)}
            disabled={!found}
            title={found ? "Click to locate on document" : "Not found in document"}
          >
            <span className="line-item-field-label">{LINE_ITEM_LABELS[sub]}</span>
            <span className="line-item-field-value">{field.value}</span>
            <ConfidenceBadge confidence={field.confidence} found={found} />
          </button>
        );
      })}
    </div>
  );
}

export default function ExtractionPanel({ result, highlights, activeFieldId, onSelectField }: Props) {
  const headerFields = highlights.filter((h) => h.group === "header");
  const ocrPages = result.pages.filter((p) => p.ocr_used);

  return (
    <div className="extraction-panel">
      {ocrPages.length > 0 && (
        <div className="ocr-banner">
          OCR fallback used on page{ocrPages.length > 1 ? "s" : ""}{" "}
          {ocrPages.map((p) => p.page + 1).join(", ")} — this looks like a scanned document, so
          extraction relied on image recognition rather than embedded text. Double-check values
          with lower confidence.
        </div>
      )}

      <section>
        <h3>Document Type</h3>
        <div className="doc-type-row">
          <span className="doc-type-label">{documentTypeLabel(result.document_type)}</span>
          <ConfidenceBadge confidence={result.document_type_confidence} found={result.document_type !== "other"} />
        </div>
      </section>

      <section>
        <h3>Document Details</h3>
        <div className="field-list">
          {headerFields.map((field) => (
            <Row
              key={field.id}
              field={field}
              active={field.id === activeFieldId}
              onSelect={() => onSelectField(field.id)}
            />
          ))}
        </div>
      </section>

      <section>
        <h3>Line Items ({result.line_items.length})</h3>
        <div className="line-items-list">
          {result.line_items.map((_, rowIndex) => (
            <LineItemCard
              key={rowIndex}
              rowIndex={rowIndex}
              highlights={highlights}
              activeFieldId={activeFieldId}
              onSelectField={onSelectField}
            />
          ))}
        </div>
      </section>
    </div>
  );
}

import { documentTypeLabel, HEADER_FIELDS } from "../highlights";
import type {
  ExtractionResult,
  HeaderFieldKey,
  HighlightableField,
  LineItemFieldKey,
} from "../types";
import ConfidenceBadge from "./ConfidenceBadge";

interface Props {
  result: ExtractionResult;
  highlights: HighlightableField[];
  activeFieldId: string | null;
  onSelectField: (id: string) => void;
  editMode: boolean;
  draft: ExtractionResult | null;
  onFieldChange: (key: HeaderFieldKey, value: string | number | null) => void;
  onLineItemChange: (rowIndex: number, key: LineItemFieldKey, value: string | number | null) => void;
}

const NUMERIC_HEADER_FIELDS = new Set<HeaderFieldKey>(["total_value_of_goods"]);
const NUMERIC_LINE_ITEM_FIELDS = new Set<LineItemFieldKey>(["quantity", "value"]);

const LINE_ITEM_LABELS: Record<LineItemFieldKey, string> = {
  quantity: "Qty",
  description: "Description",
  hts_code: "HTS Code",
  value: "Value",
};

function parseInput(raw: string, numeric: boolean): string | number | null {
  if (raw === "") return null;
  if (!numeric) return raw;
  const n = Number(raw);
  return Number.isNaN(n) ? null : n;
}

function Row({ field, active, onSelect }: { field: HighlightableField; active: boolean; onSelect: () => void }) {
  const found = field.bboxes.length > 0;
  return (
    <button
      className={`field-row ${active ? "active" : ""}`}
      onClick={onSelect}
      disabled={!found}
      title={field.edited ? "Manually edited" : found ? "Click to locate on document" : "Not found in document"}
    >
      <span className="field-label">{field.label}</span>
      <div className="field-value-line">
        <span className="field-value">{field.value}</span>
        <ConfidenceBadge confidence={field.confidence} found={found} edited={field.edited} />
      </div>
    </button>
  );
}

function EditableRow({
  label,
  value,
  numeric,
  onChange,
}: {
  label: string;
  value: string | number | null;
  numeric: boolean;
  onChange: (value: string | number | null) => void;
}) {
  return (
    <div className="field-row field-row-editing">
      <span className="field-label">{label}</span>
      <input
        className="field-input"
        type={numeric ? "number" : "text"}
        step={numeric ? "any" : undefined}
        value={value === null || value === undefined ? "" : value}
        placeholder="Not extracted — enter manually"
        onChange={(e) => onChange(parseInput(e.target.value, numeric))}
      />
    </div>
  );
}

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
            title={field.edited ? "Manually edited" : found ? "Click to locate on document" : "Not found in document"}
          >
            <span className="line-item-field-label">{LINE_ITEM_LABELS[sub]}</span>
            <span className="line-item-field-value">{field.value}</span>
            <ConfidenceBadge confidence={field.confidence} found={found} edited={field.edited} />
          </button>
        );
      })}
    </div>
  );
}

function EditableLineItemCard({
  rowIndex,
  draft,
  onLineItemChange,
}: {
  rowIndex: number;
  draft: ExtractionResult;
  onLineItemChange: (rowIndex: number, key: LineItemFieldKey, value: string | number | null) => void;
}) {
  const item = draft.line_items[rowIndex];
  return (
    <div className="line-item-card">
      <div className="line-item-card-header">Row {rowIndex + 1}</div>
      {(["quantity", "description", "hts_code", "value"] as const).map((sub) => {
        const numeric = NUMERIC_LINE_ITEM_FIELDS.has(sub);
        const value = item[sub].value;
        return (
          <div className="line-item-field line-item-field-editing" key={sub}>
            <span className="line-item-field-label">{LINE_ITEM_LABELS[sub]}</span>
            <input
              className="field-input"
              type={numeric ? "number" : "text"}
              step={numeric ? "any" : undefined}
              value={value === null || value === undefined ? "" : value}
              placeholder="Not extracted — enter manually"
              onChange={(e) => onLineItemChange(rowIndex, sub, parseInput(e.target.value, numeric))}
            />
          </div>
        );
      })}
    </div>
  );
}

export default function ExtractionPanel({
  result,
  highlights,
  activeFieldId,
  onSelectField,
  editMode,
  draft,
  onFieldChange,
  onLineItemChange,
}: Props) {
  const headerFields = highlights.filter((h) => h.group === "header");
  const ocrPages = result.pages.filter((p) => p.ocr_used);
  const showEditing = editMode && draft !== null;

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
          {showEditing
            ? HEADER_FIELDS.map(({ key, label }) => (
                <EditableRow
                  key={key}
                  label={label}
                  value={draft[key].value}
                  numeric={NUMERIC_HEADER_FIELDS.has(key)}
                  onChange={(value) => onFieldChange(key, value)}
                />
              ))
            : headerFields.map((field) => (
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
          {result.line_items.map((_, rowIndex) =>
            showEditing ? (
              <EditableLineItemCard
                key={rowIndex}
                rowIndex={rowIndex}
                draft={draft}
                onLineItemChange={onLineItemChange}
              />
            ) : (
              <LineItemCard
                key={rowIndex}
                rowIndex={rowIndex}
                highlights={highlights}
                activeFieldId={activeFieldId}
                onSelectField={onSelectField}
              />
            ),
          )}
        </div>
      </section>
    </div>
  );
}

import type {
  DocumentType,
  ExtractionResult,
  FieldResult,
  HeaderFieldKey,
  HighlightableField,
} from "./types";

const DOCUMENT_TYPE_LABELS: Record<DocumentType, string> = {
  bill_of_lading: "Bill of Lading",
  commercial_invoice: "Commercial Invoice",
  other: "Unrecognized document type",
};

export function documentTypeLabel(type: DocumentType): string {
  return DOCUMENT_TYPE_LABELS[type];
}

function toDisplay(field: FieldResult): string {
  if (field.value === null || field.value === undefined) return "—";
  if (typeof field.value === "number") {
    return field.value.toLocaleString(undefined, { maximumFractionDigits: 2 });
  }
  return field.value;
}

export const HEADER_FIELDS: { key: HeaderFieldKey; label: string }[] = [
  { key: "bill_of_lading_number", label: "Bill of Lading #" },
  { key: "invoice_number", label: "Invoice #" },
  { key: "shipper_name", label: "Shipper Name" },
  { key: "shipper_address", label: "Shipper Address" },
  { key: "consignee_name", label: "Consignee Name" },
  { key: "consignee_address", label: "Consignee Address" },
  { key: "total_value_of_goods", label: "Total Value of Goods" },
];

export function buildHighlights(result: ExtractionResult): HighlightableField[] {
  const fields: HighlightableField[] = [];

  for (const { key, label } of HEADER_FIELDS) {
    const field = result[key] as FieldResult;
    fields.push({
      id: key,
      label,
      value: toDisplay(field),
      confidence: field.confidence,
      bboxes: field.bboxes,
      edited: field.edited,
      group: "header",
    });
  }

  result.line_items.forEach((item, rowIndex) => {
    (["quantity", "description", "value", "hts_code"] as const).forEach((sub) => {
      const field = item[sub];
      fields.push({
        id: `line-item-${rowIndex}-${sub}`,
        label: `Row ${rowIndex + 1} — ${sub}`,
        value: toDisplay(field),
        confidence: field.confidence,
        bboxes: field.bboxes,
        edited: field.edited,
        group: "line-item",
        rowIndex,
      });
    });
  });

  return fields;
}

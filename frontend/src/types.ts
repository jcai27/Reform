export interface BBox {
  page: number;
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface FieldResult {
  value: string | number | null;
  source_text: string | null;
  llm_confidence: number;
  grounding_score: number;
  ocr_confidence: number | null;
  confidence: number;
  bboxes: BBox[];
  edited: boolean;
}

export interface LineItemResult {
  quantity: FieldResult;
  description: FieldResult;
  value: FieldResult;
  hts_code: FieldResult;
}

export interface PageInfo {
  page: number;
  width: number;
  height: number;
  ocr_used: boolean;
}

export type DocumentType = "bill_of_lading" | "commercial_invoice" | "other";

export interface ExtractionResult {
  document_type: DocumentType;
  document_type_confidence: number;
  bill_of_lading_number: FieldResult;
  invoice_number: FieldResult;
  shipper_name: FieldResult;
  shipper_address: FieldResult;
  consignee_name: FieldResult;
  consignee_address: FieldResult;
  total_value_of_goods: FieldResult;
  line_items: LineItemResult[];
  pages: PageInfo[];
}

export interface DocumentMeta {
  id: string;
  filename: string;
  num_pages: number;
  uploaded_at: string;
  extracted: boolean;
  document_type: DocumentType | null;
}

// A flattened, UI-friendly view of one extracted field, used to drive both
// the sidebar list and the PDF highlight overlay from a single source.
export interface HighlightableField {
  id: string;
  label: string;
  value: string;
  confidence: number;
  bboxes: BBox[];
  edited: boolean;
  group: "header" | "line-item";
  rowIndex?: number;
}

export type HeaderFieldKey =
  | "bill_of_lading_number"
  | "invoice_number"
  | "shipper_name"
  | "shipper_address"
  | "consignee_name"
  | "consignee_address"
  | "total_value_of_goods";

export type LineItemFieldKey = "quantity" | "description" | "value" | "hts_code";

export interface SaveEditsPayload {
  fields: Partial<Record<HeaderFieldKey, string | number | null>>;
  line_items: Record<number, Partial<Record<LineItemFieldKey, string | number | null>>>;
}

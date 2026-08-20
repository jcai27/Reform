import { useEffect, useMemo, useState } from "react";
import { documentFileUrl, extractDocument, saveEdits } from "../api";
import { buildHighlights, HEADER_FIELDS } from "../highlights";
import type {
  DocumentMeta,
  ExtractionResult,
  HeaderFieldKey,
  LineItemFieldKey,
  SaveEditsPayload,
} from "../types";
import ExtractionPanel from "./ExtractionPanel";
import PdfViewer from "./PdfViewer";

interface Props {
  doc: DocumentMeta;
  onBack: () => void;
}

function buildEditsPayload(original: ExtractionResult, draft: ExtractionResult): SaveEditsPayload {
  const fields: SaveEditsPayload["fields"] = {};
  for (const { key } of HEADER_FIELDS) {
    if (draft[key].value !== original[key].value) {
      fields[key] = draft[key].value;
    }
  }

  const line_items: SaveEditsPayload["line_items"] = {};
  draft.line_items.forEach((item, rowIndex) => {
    const originalItem = original.line_items[rowIndex];
    if (!originalItem) return;
    (["quantity", "description", "value", "hts_code"] as const).forEach((key) => {
      if (item[key].value !== originalItem[key].value) {
        line_items[rowIndex] = { ...line_items[rowIndex], [key]: item[key].value };
      }
    });
  });

  return { fields, line_items };
}

export default function DocumentViewer({ doc, onBack }: Props) {
  const [result, setResult] = useState<ExtractionResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeFieldId, setActiveFieldId] = useState<string | null>(null);

  const [editMode, setEditMode] = useState(false);
  const [draft, setDraft] = useState<ExtractionResult | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    setError(null);
    setResult(null);
    setEditMode(false);
    setDraft(null);
    extractDocument(doc.id)
      .then(setResult)
      .catch((e) => setError(e instanceof Error ? e.message : "Extraction failed."))
      .finally(() => setLoading(false));
  }, [doc.id]);

  const highlights = useMemo(() => (result ? buildHighlights(result) : []), [result]);

  function startEditing() {
    if (!result) return;
    setDraft(JSON.parse(JSON.stringify(result)) as ExtractionResult);
    setSaveError(null);
    setEditMode(true);
  }

  function cancelEditing() {
    setDraft(null);
    setEditMode(false);
    setSaveError(null);
  }

  function handleFieldChange(key: HeaderFieldKey, value: string | number | null) {
    setDraft((prev) => (prev ? { ...prev, [key]: { ...prev[key], value } } : prev));
  }

  function handleLineItemChange(rowIndex: number, key: LineItemFieldKey, value: string | number | null) {
    setDraft((prev) => {
      if (!prev) return prev;
      const line_items = prev.line_items.slice();
      line_items[rowIndex] = { ...line_items[rowIndex], [key]: { ...line_items[rowIndex][key], value } };
      return { ...prev, line_items };
    });
  }

  async function handleSave() {
    if (!draft || !result) return;
    const payload = buildEditsPayload(result, draft);
    if (Object.keys(payload.fields).length === 0 && Object.keys(payload.line_items).length === 0) {
      setEditMode(false);
      setDraft(null);
      return;
    }

    setSaving(true);
    setSaveError(null);
    try {
      const updated = await saveEdits(doc.id, payload);
      setResult(updated);
      setEditMode(false);
      setDraft(null);
    } catch (e) {
      setSaveError(e instanceof Error ? e.message : "Save failed.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="viewer-layout">
      <header className="viewer-header">
        <button className="back-button" onClick={onBack}>
          ← Upload another
        </button>
        <span className="doc-title">{doc.filename}</span>
        <div className="viewer-header-actions">
          {!editMode && result && (
            <button className="edit-button" onClick={startEditing}>
              Edit data
            </button>
          )}
          {editMode && (
            <>
              <button className="cancel-button" onClick={cancelEditing} disabled={saving}>
                Cancel
              </button>
              <button className="save-button" onClick={handleSave} disabled={saving}>
                {saving ? "Saving…" : "Save changes"}
              </button>
            </>
          )}
        </div>
      </header>

      {saveError && <p className="error-text save-error-banner">{saveError}</p>}

      <div className="viewer-body">
        <div className="viewer-pdf-pane">
          <PdfViewer
            fileUrl={documentFileUrl(doc.id)}
            highlights={highlights}
            activeFieldId={activeFieldId}
            onSelectField={setActiveFieldId}
          />
        </div>
        <div className="viewer-side-pane">
          {loading && <p className="status-text">Extracting data with AI… this can take up to 30s.</p>}
          {error && <p className="error-text">{error}</p>}
          {result && (
            <ExtractionPanel
              result={result}
              highlights={highlights}
              activeFieldId={activeFieldId}
              onSelectField={setActiveFieldId}
              editMode={editMode}
              draft={draft}
              onFieldChange={handleFieldChange}
              onLineItemChange={handleLineItemChange}
            />
          )}
        </div>
      </div>
    </div>
  );
}

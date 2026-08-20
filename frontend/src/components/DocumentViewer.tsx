import { useEffect, useMemo, useState } from "react";
import { documentFileUrl, extractDocument } from "../api";
import { buildHighlights } from "../highlights";
import type { DocumentMeta, ExtractionResult } from "../types";
import ExtractionPanel from "./ExtractionPanel";
import PdfViewer from "./PdfViewer";

interface Props {
  doc: DocumentMeta;
  onBack: () => void;
}

export default function DocumentViewer({ doc, onBack }: Props) {
  const [result, setResult] = useState<ExtractionResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeFieldId, setActiveFieldId] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    setError(null);
    setResult(null);
    extractDocument(doc.id)
      .then(setResult)
      .catch((e) => setError(e instanceof Error ? e.message : "Extraction failed."))
      .finally(() => setLoading(false));
  }, [doc.id]);

  const highlights = useMemo(() => (result ? buildHighlights(result) : []), [result]);

  return (
    <div className="viewer-layout">
      <header className="viewer-header">
        <button className="back-button" onClick={onBack}>
          ← Upload another
        </button>
        <span className="doc-title">{doc.filename}</span>
      </header>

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
            />
          )}
        </div>
      </div>
    </div>
  );
}

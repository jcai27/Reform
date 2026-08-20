import { useCallback, useEffect, useState } from "react";
import type { DragEvent } from "react";
import { listDocuments, uploadDocument } from "../api";
import { documentTypeLabel } from "../highlights";
import type { DocumentMeta } from "../types";

interface Props {
  onUploaded: (doc: DocumentMeta) => void;
}

export default function UploadScreen({ onUploaded }: Props) {
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [recent, setRecent] = useState<DocumentMeta[]>([]);

  useEffect(() => {
    listDocuments().then(setRecent).catch(() => {});
  }, []);

  const handleFile = useCallback(
    async (file: File) => {
      if (file.type !== "application/pdf") {
        setError("Please upload a PDF file.");
        return;
      }
      setError(null);
      setUploading(true);
      try {
        const doc = await uploadDocument(file);
        onUploaded(doc);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Upload failed.");
      } finally {
        setUploading(false);
      }
    },
    [onUploaded],
  );

  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files[0];
    if (file) handleFile(file);
  };

  return (
    <div className="upload-screen">
      <h1>Document Upload Portal</h1>
      <p className="subtitle">
        Upload a bill of lading or commercial invoice to extract and verify shipment data.
      </p>

      <div
        className={`dropzone ${dragging ? "dragging" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
      >
        {uploading ? (
          <p>Uploading…</p>
        ) : (
          <>
            <p>Drag and drop a PDF here, or</p>
            <label className="file-picker">
              Choose file
              <input
                type="file"
                accept="application/pdf"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) handleFile(file);
                }}
              />
            </label>
          </>
        )}
      </div>

      {error && <p className="error-text">{error}</p>}

      {recent.length > 0 && (
        <div className="recent-docs">
          <h3>Recently uploaded</h3>
          <ul>
            {recent.map((doc) => (
              <li key={doc.id}>
                <button onClick={() => onUploaded(doc)}>
                  {doc.filename}
                  <span className="recent-meta">
                    {doc.document_type && `${documentTypeLabel(doc.document_type)} · `}
                    {doc.num_pages} page{doc.num_pages !== 1 ? "s" : ""} ·{" "}
                    {new Date(doc.uploaded_at).toLocaleString()}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

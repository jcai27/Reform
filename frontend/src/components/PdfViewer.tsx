import { useEffect, useRef, useState, useCallback } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/AnnotationLayer.css";
import "react-pdf/dist/Page/TextLayer.css";
import type { HighlightableField } from "../types";
import { confidenceTier } from "./ConfidenceBadge";

pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url,
).href;

const RENDER_WIDTH = 820;

interface Props {
  fileUrl: string;
  highlights: HighlightableField[];
  activeFieldId: string | null;
  onSelectField: (id: string) => void;
}

export default function PdfViewer({ fileUrl, highlights, activeFieldId, onSelectField }: Props) {
  const [numPages, setNumPages] = useState(0);
  const [scaleByPage, setScaleByPage] = useState<Record<number, number>>({});
  const pageRefs = useRef<Record<number, HTMLDivElement | null>>({});

  const handlePageLoad = useCallback((pageIndex: number, page: { getViewport: (o: { scale: number }) => { width: number } }) => {
    const viewport = page.getViewport({ scale: 1 });
    setScaleByPage((prev) => ({ ...prev, [pageIndex]: RENDER_WIDTH / viewport.width }));
  }, []);

  useEffect(() => {
    if (activeFieldId == null) return;
    const field = highlights.find((h) => h.id === activeFieldId);
    const targetPage = field?.bboxes[0]?.page;
    if (targetPage == null) return;
    pageRefs.current[targetPage]?.scrollIntoView({ behavior: "smooth", block: "center" });
  }, [activeFieldId, highlights]);

  return (
    <div className="pdf-scroll">
      <Document file={fileUrl} onLoadSuccess={(pdf) => setNumPages(pdf.numPages)} loading="Loading PDF…">
        {Array.from({ length: numPages }, (_, i) => i).map((pageIndex) => {
          const scale = scaleByPage[pageIndex];
          return (
            <div
              key={pageIndex}
              className="pdf-page-wrap"
              ref={(el) => {
                pageRefs.current[pageIndex] = el;
              }}
            >
              <Page
                pageNumber={pageIndex + 1}
                width={RENDER_WIDTH}
                onLoadSuccess={(page) => handlePageLoad(pageIndex, page)}
                renderAnnotationLayer={false}
                renderTextLayer={false}
              />
              {scale &&
                highlights.map((field) =>
                  field.bboxes
                    .filter((b) => b.page === pageIndex)
                    .map((b, i) => {
                      const isActive = field.id === activeFieldId;
                      const tier = confidenceTier(field.confidence, true);
                      return (
                        <div
                          key={`${field.id}-${i}`}
                          className={`highlight-box tier-${tier} ${isActive ? "active" : ""}`}
                          style={{
                            left: b.x0 * scale,
                            top: b.y0 * scale,
                            width: (b.x1 - b.x0) * scale,
                            height: (b.y1 - b.y0) * scale,
                          }}
                          title={`${field.label}: ${field.value}`}
                          onClick={() => onSelectField(field.id)}
                        />
                      );
                    }),
                )}
            </div>
          );
        })}
      </Document>
    </div>
  );
}

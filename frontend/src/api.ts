import type { DocumentMeta, ExtractionResult, SaveEditsPayload } from "./types";

const API_BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000";

async function handle<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail ?? detail;
    } catch {
      // ignore, use statusText
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export async function uploadDocument(file: File): Promise<DocumentMeta> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${API_BASE}/api/documents`, { method: "POST", body: form });
  return handle<DocumentMeta>(res);
}

export async function listDocuments(): Promise<DocumentMeta[]> {
  const res = await fetch(`${API_BASE}/api/documents`);
  return handle<DocumentMeta[]>(res);
}

export async function extractDocument(id: string, force = false): Promise<ExtractionResult> {
  const res = await fetch(`${API_BASE}/api/documents/${id}/extract?force=${force}`, {
    method: "POST",
  });
  return handle<ExtractionResult>(res);
}

export async function saveEdits(id: string, payload: SaveEditsPayload): Promise<ExtractionResult> {
  const res = await fetch(`${API_BASE}/api/documents/${id}/edits`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handle<ExtractionResult>(res);
}

export function documentFileUrl(id: string): string {
  return `${API_BASE}/api/documents/${id}/file`;
}

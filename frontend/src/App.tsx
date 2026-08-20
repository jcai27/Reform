import { useState } from "react";
import "./App.css";
import DocumentViewer from "./components/DocumentViewer";
import UploadScreen from "./components/UploadScreen";
import type { DocumentMeta } from "./types";

function App() {
  const [activeDoc, setActiveDoc] = useState<DocumentMeta | null>(null);

  if (activeDoc) {
    return <DocumentViewer doc={activeDoc} onBack={() => setActiveDoc(null)} />;
  }
  return <UploadScreen onUploaded={setActiveDoc} />;
}

export default App;

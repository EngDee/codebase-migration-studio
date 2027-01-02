import { useCallback, useEffect, useState } from "react";
import { Activity, FileText, RefreshCw, UploadCloud } from "lucide-react";
import { api, type DocumentFact, type DocumentMeta } from "./api";

export function DocumentsPanel({
  onNotice,
  documents,
  onDocumentsChange,
}: {
  onNotice: (msg: string) => void;
  documents: DocumentMeta[];
  onDocumentsChange: (docs: DocumentMeta[]) => void;
}) {
  const [activeDoc, setActiveDoc] = useState<string | null>(null);
  const [facts, setFacts] = useState<DocumentFact[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [extractStatus, setExtractStatus] = useState<string | null>(null);

  const loadFacts = useCallback(async (docId: string) => {
    setBusy(true);
    setError(null);
    try {
      const rows = await api.listDocumentFacts(docId);
      setFacts(rows);
      setActiveDoc(docId);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load facts");
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    if (documents[0] && !activeDoc) {
      void loadFacts(documents[0].id);
    }
  }, [documents, activeDoc, loadFacts]);

  async function onUpload(file: File | null) {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const doc = await api.uploadDocument(file, "other");
      onDocumentsChange([doc, ...documents]);
      onNotice(`Uploaded ${doc.filename}`);
      await loadFacts(doc.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed");
    } finally {
      setBusy(false);
    }
  }

  async function extract() {
    if (!activeDoc) return;
    setBusy(true);
    setError(null);
    setExtractStatus("Extracting text-layer facts…");
    try {
      const rows = await api.extractDocumentFacts(activeDoc);
      setFacts(rows);
      setExtractStatus(
        rows.length
          ? `Extracted ${rows.length} candidate fact(s). Confirm important ones.`
          : "No text-layer facts found (scanned PDFs need OCR — not enabled).",
      );
      onNotice(rows.length ? `Extracted ${rows.length} facts` : "No facts extracted");
    } catch (e) {
      setExtractStatus(null);
      setError(e instanceof Error ? e.message : "Extraction failed");
    } finally {
      setBusy(false);
    }
  }

  async function decide(factId: string, status: "confirmed" | "rejected") {
    setBusy(true);
    setError(null);
    try {
      const updated = await api.confirmDocumentFact(factId, status);
      setFacts((prev) => prev.map((f) => (f.id === updated.id ? updated : f)));
      onNotice(`Fact ${status}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Confirm failed");
    } finally {
      setBusy(false);
    }
  }

  const pending = facts.filter((f) => f.status === "pending");

  return (
    <div className="form-card" style={{ marginTop: 16 }} data-testid="documents-panel">
      <div className="form-section-title">
        <div className="section-icon">
          <FileText size={19} />
        </div>
        <div>
          <h3>Evidence documents & extracted facts</h3>
          <p>Upload, extract text-layer facts, then confirm or reject before they enter proposals.</p>
        </div>
      </div>

      {error && (
        <div className="demo-warning" role="alert">
          <Activity size={17} />
          <div>
            <b>Error</b>
            <p>{error}</p>
          </div>
        </div>
      )}

      <label className="secondary-button" style={{ width: "fit-content" }}>
        <UploadCloud size={16} /> Upload file
        <input
          type="file"
          hidden
          data-testid="document-upload"
          onChange={(e) => void onUpload(e.target.files?.[0] || null)}
        />
      </label>

      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 12 }}>
        {documents.map((d) => (
          <button
            key={d.id}
            type="button"
            className={d.id === activeDoc ? "primary-button" : "secondary-button"}
            onClick={() => void loadFacts(d.id)}
          >
            {d.filename}
          </button>
        ))}
      </div>

      {activeDoc && (
        <div style={{ marginTop: 12 }}>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button className="primary-button" type="button" disabled={busy} onClick={() => void extract()} data-testid="extract-facts">
              <RefreshCw size={14} /> Extract facts
            </button>
          </div>
          {extractStatus && <p style={{ fontSize: 12, marginTop: 8 }}>{extractStatus}</p>}

          <h4 style={{ fontSize: 13, marginTop: 16 }}>Pending facts ({pending.length})</h4>
          <div className="opportunity-list" data-testid="pending-facts">
            {facts.map((f) => (
              <article className="opportunity-card" key={f.id}>
                <div className="opp-title">
                  <h3 style={{ fontSize: 13 }}>
                    {f.fact_key} · <span className="tag muted-tag">{f.status}</span>
                  </h3>
                  <p style={{ fontSize: 13 }}>
                    <b>{f.fact_value}</b>
                  </p>
                  <p style={{ fontSize: 11 }}>
                    Confidence {(f.confidence * 100).toFixed(0)}%
                    {f.page_ref
                      ? ` · ${f.page_ref.startsWith("approx_") ? "approx " : ""}${f.page_ref}`
                      : ""}
                  </p>
                  {f.excerpt && (
                    <p style={{ fontSize: 11, fontStyle: "italic", marginTop: 6 }}>“{f.excerpt}”</p>
                  )}
                </div>
                {f.status === "pending" && (
                  <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
                    <button
                      className="primary-button"
                      type="button"
                      disabled={busy}
                      data-testid={`confirm-fact-${f.fact_key}`}
                      onClick={() => void decide(f.id, "confirmed")}
                    >
                      Confirm
                    </button>
                    <button
                      className="secondary-button"
                      type="button"
                      disabled={busy}
                      onClick={() => void decide(f.id, "rejected")}
                    >
                      Reject
                    </button>
                  </div>
                )}
              </article>
            ))}
            {!busy && facts.length === 0 && (
              <p style={{ fontSize: 12 }}>No facts yet — extract after upload.</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

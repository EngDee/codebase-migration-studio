import { useCallback, useEffect, useRef, useState } from "react";
import { api, type DocumentMeta } from "./api";

/**
 * S2A-FI-07: application-scoped evidence load with generation guard.
 *
 * - Increments generation on every load start, active-id change, and unmount
 * - Clears evidence immediately when the active application changes
 * - Only the latest generation may write appDocuments / selectedDocIds
 * - Stale failures must not clear newer application data
 * - Compatible with React Strict Mode (cleanup invalidates prior generation)
 */
export function useAppDocuments(activeApplicationId: string | null | undefined) {
  const [appDocuments, setAppDocuments] = useState<DocumentMeta[]>([]);
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const genRef = useRef(0);

  const loadAppDocuments = useCallback(async (applicationId: string) => {
    const gen = ++genRef.current;
    // Clear immediately so a prior application never remains visible as current.
    setAppDocuments([]);
    setSelectedDocIds([]);
    try {
      const docs = await api.listApplicationDocuments(applicationId);
      if (gen !== genRef.current) return;
      setAppDocuments(docs);
      setSelectedDocIds(docs.map((d) => d.id));
    } catch {
      // Failed stale request must not wipe a newer successful load.
      if (gen !== genRef.current) return;
      setAppDocuments([]);
      setSelectedDocIds([]);
    }
  }, []);

  useEffect(() => {
    if (activeApplicationId) {
      void loadAppDocuments(activeApplicationId);
    } else {
      genRef.current += 1;
      setAppDocuments([]);
      setSelectedDocIds([]);
    }
    return () => {
      // Invalidate in-flight work on switch / unmount (Strict Mode safe).
      genRef.current += 1;
    };
  }, [activeApplicationId, loadAppDocuments]);

  const clearEvidenceState = useCallback(() => {
    genRef.current += 1;
    setAppDocuments([]);
    setSelectedDocIds([]);
  }, []);

  return {
    appDocuments,
    setAppDocuments,
    selectedDocIds,
    setSelectedDocIds,
    loadAppDocuments,
    clearEvidenceState,
  };
}

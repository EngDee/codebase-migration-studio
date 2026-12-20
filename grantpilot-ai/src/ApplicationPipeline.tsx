import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  CheckCircle2,
  FileText,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import {
  api,
  type ApplicationRecord,
  type ApprovalPreview,
  type DocumentMeta,
  type ManifestVerifyResult,
  type ObjectVerifyResult,
  type Opportunity,
} from "./api";

const STEPS = ["discovered", "eligibility", "draft", "pending_approval", "approved", "submitted"] as const;

function stepIndex(status: string): number {
  const i = STEPS.indexOf(status as (typeof STEPS)[number]);
  return i >= 0 ? i : 0;
}

function parseJson(raw: string | null | undefined): unknown {
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return raw;
  }
}

type SectionEdit = { heading: string; body: string; gaps?: string[] };

export function ApplicationPipeline({
  onNotice,
}: {
  onNotice: (msg: string) => void;
}) {
  const [apps, setApps] = useState<ApplicationRecord[]>([]);
  const [opps, setOpps] = useState<Opportunity[]>([]);
  const [selectedOpp, setSelectedOpp] = useState("");
  const [activeId, setActiveId] = useState<string | null>(null);
  const [approvalToken, setApprovalToken] = useState("");
  const [preview, setPreview] = useState<ApprovalPreview | null>(null);
  const [editSections, setEditSections] = useState<SectionEdit[]>([]);
  const [editTitle, setEditTitle] = useState("");
  const [submissionRef, setSubmissionRef] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Stage 2A immutable version binding
  const [frozenVersionId, setFrozenVersionId] = useState<string | null>(null);
  const [frozenPackageHash, setFrozenPackageHash] = useState<string | null>(null);
  const [frozenVersionNumber, setFrozenVersionNumber] = useState<number | null>(null);
  const [manifestVerify, setManifestVerify] = useState<ManifestVerifyResult | null>(null);
  const [objectVerify, setObjectVerify] = useState<ObjectVerifyResult | null>(null);
  // Approved binding is set ONLY after decide("approved") — never on request-approval.
  const [approvedVersionId, setApprovedVersionId] = useState<string | null>(null);
  const [approvedPackageHash, setApprovedPackageHash] = useState<string | null>(null);

  // R3: application-scoped evidence selection
  const [orgDocuments, setOrgDocuments] = useState<DocumentMeta[]>([]);
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const [appDocuments, setAppDocuments] = useState<DocumentMeta[]>([]);

  const hasPendingApproval = Boolean(
    approvalToken.trim() || (preview?.pending_approvals && preview.pending_approvals.length > 0),
  );
  const hasApprovedBinding = Boolean(approvedVersionId && approvedPackageHash);

  function clearVersionState() {
    setFrozenVersionId(null);
    setFrozenPackageHash(null);
    setFrozenVersionNumber(null);
    setManifestVerify(null);
    setObjectVerify(null);
    setApprovalToken("");
    setPreview(null);
  }

  function invalidateOnEdit() {
    setFrozenVersionId(null);
    setFrozenPackageHash(null);
    setFrozenVersionNumber(null);
    setManifestVerify(null);
    setObjectVerify(null);
    setApprovalToken("");
    setApprovedVersionId(null);
    setApprovedPackageHash(null);
    setPreview(null);
  }

  const loadAppDocuments = useCallback(async (applicationId: string) => {
    try {
      const docs = await api.listApplicationDocuments(applicationId);
      setAppDocuments(docs);
      setSelectedDocIds(docs.map((d) => d.id));
    } catch {
      setAppDocuments([]);
      setSelectedDocIds([]);
    }
  }, []);

  const load = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      const [a, o, docs] = await Promise.all([
        api.listApplications(),
        api.listOpportunities(),
        api.listDocuments(),
      ]);
      setApps(a);
      setOpps(o);
      setOrgDocuments(docs);
      if (!selectedOpp && o[0]) setSelectedOpp(o[0].id);
      if (!activeId && a[0]) setActiveId(a[0].id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load applications");
    } finally {
      setBusy(false);
    }
  }, [activeId, selectedOpp]);

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const active = apps.find((a) => a.id === activeId) || apps[0] || null;

  useEffect(() => {
    if (active?.id) {
      void loadAppDocuments(active.id);
    } else {
      setAppDocuments([]);
      setSelectedDocIds([]);
    }
  }, [active?.id, loadAppDocuments]);

  useEffect(() => {
    if (!active?.draft_json) {
      setEditSections([]);
      setEditTitle("");
      return;
    }
    const draft = parseJson(active.draft_json) as {
      title?: string;
      sections?: SectionEdit[];
      mode?: string;
    } | null;
    setEditTitle(draft?.title || "");
    setEditSections(
      (draft?.sections || []).map((s) => ({
        heading: s.heading,
        body: s.body,
        gaps: s.gaps,
      })),
    );
  }, [active?.id, active?.draft_json]);

  async function startApplication() {
    if (!selectedOpp) {
      setError("Select an opportunity first");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const app = await api.createApplication(selectedOpp);
      setApps((prev) => {
        const others = prev.filter((x) => x.id !== app.id);
        return [app, ...others];
      });
      setActiveId(app.id);
      clearVersionState();
      setApprovedVersionId(null);
      setApprovedPackageHash(null);
      setAppDocuments([]);
      setSelectedDocIds([]);
      onNotice("Application created — select evidence, then run eligibility");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Create failed");
    } finally {
      setBusy(false);
    }
  }

  async function saveEvidenceSelection() {
    if (!active) return;
    setBusy(true);
    setError(null);
    try {
      const docs = await api.setApplicationDocuments(active.id, selectedDocIds);
      setAppDocuments(docs);
      invalidateOnEdit();
      onNotice(
        docs.length
          ? `Evidence selection saved (${docs.length} document${docs.length === 1 ? "" : "s"}) — re-run draft before freeze`
          : "Evidence selection cleared",
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save evidence selection");
    } finally {
      setBusy(false);
    }
  }

  async function runEligibility() {
    if (!active) return;
    setBusy(true);
    setError(null);
    try {
      const app = await api.runApplicationEligibility(active.id);
      setApps((prev) => prev.map((x) => (x.id === app.id ? app : x)));
      onNotice("Eligibility step complete");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Eligibility failed");
    } finally {
      setBusy(false);
    }
  }

  async function runDraft() {
    if (!active) return;
    setBusy(true);
    setError(null);
    try {
      const app = await api.runApplicationDraft(active.id);
      setApps((prev) => prev.map((x) => (x.id === app.id ? app : x)));
      invalidateOnEdit();
      onNotice("Draft generated (uses confirmed document facts only)");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Draft failed");
    } finally {
      setBusy(false);
    }
  }

  async function saveEdits() {
    if (!active) return;
    setBusy(true);
    setError(null);
    try {
      const app = await api.saveApplicationDraft(active.id, {
        title: editTitle,
        sections: editSections.map((s) => ({
          heading: s.heading,
          body: s.body,
          gaps: s.gaps || [],
          sources_used: ["profile", "opportunity", "document"],
        })),
      });
      setApps((prev) => prev.map((x) => (x.id === app.id ? app : x)));
      invalidateOnEdit();
      onNotice("Draft edits saved — re-freeze required before approval");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save draft failed");
    } finally {
      setBusy(false);
    }
  }

  /**
   * Stage 2A sequence:
   * freeze complete saved associations → verify-hash → verify-objects → request-approval.
   * Never passes document_ids; never uses org-wide listDocuments for freeze.
   */
  async function requestApproval() {
    if (!active) return;
    setBusy(true);
    setError(null);
    try {
      const appDocs = await api.listApplicationDocuments(active.id);
      setAppDocuments(appDocs);
      if (!appDocs.length) {
        setError(
          "No documents associated with this application. Select and save evidence before freeze.",
        );
        return;
      }

      const version = await api.freezeApplicationVersion(active.id, {
        freeze_note: "Founder freeze for approval",
      });
      setFrozenVersionId(version.id);
      setFrozenPackageHash(version.package_hash);
      setFrozenVersionNumber(version.version_number);
      setApprovedVersionId(null);
      setApprovedPackageHash(null);

      const manifest = await api.verifyApplicationVersionHash(active.id, version.id);
      setManifestVerify(manifest);
      if (!manifest.matches) {
        setError(
          `Manifest hash verification failed (stored=${manifest.stored_package_hash.slice(0, 12)}… recomputed=${manifest.recomputed_package_hash.slice(0, 12)}…). Re-freeze required.`,
        );
        return;
      }

      const objects = await api.verifyApplicationVersionObjects(active.id, version.id);
      setObjectVerify(objects);
      if (!objects.all_match) {
        const bad = (objects.documents || []).filter((d) => !d.matches);
        setError(
          `Evidence object verification failed: ${bad.map((b) => `${b.filename || b.document_id}:${b.status}`).join("; ") || "mismatch"}. Do not request approval.`,
        );
        return;
      }

      const res = await api.requestApplicationApproval(active.id, {
        action: "external_submit",
        application_version_id: version.id,
        package_hash: version.package_hash,
      });
      setApprovalToken(res.token);

      const prev = await api.approvalPreview(res.application_id);
      setPreview(prev);
      await load();
      setActiveId(res.application_id);
      onNotice(
        `Approval requested (pending) for version v${version.version_number} · hash ${version.package_hash.slice(0, 12)}…`,
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Approval request failed");
    } finally {
      setBusy(false);
    }
  }

  async function loadPreview() {
    if (!active) return;
    setBusy(true);
    setError(null);
    try {
      const prev = await api.approvalPreview(active.id);
      setPreview(prev);
      if (prev.pending_approvals[0]) {
        setApprovalToken(prev.pending_approvals[0].token);
        if (prev.pending_approvals[0].application_version_id) {
          setFrozenVersionId(prev.pending_approvals[0].application_version_id);
        }
        if (prev.pending_approvals[0].package_hash) {
          setFrozenPackageHash(prev.pending_approvals[0].package_hash);
        }
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Preview failed");
    } finally {
      setBusy(false);
    }
  }

  async function decide(decision: "approved" | "rejected") {
    const tokenValue =
      approvalToken.trim() || preview?.pending_approvals?.[0]?.token || "";
    if (!tokenValue) {
      setError("No pending approval token — freeze and request approval first");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await api.decideApplicationApproval(tokenValue, decision);
      if (decision === "approved") {
        const vid = res.application_version_id || null;
        const ph = res.package_hash || null;
        const expectedVid =
          frozenVersionId || preview?.pending_approvals?.[0]?.application_version_id || null;
        const expectedPh =
          frozenPackageHash || preview?.pending_approvals?.[0]?.package_hash || null;
        if (!vid || !ph) {
          setApprovedVersionId(null);
          setApprovedPackageHash(null);
          setApprovalToken("");
          setError(
            "Approval response missing application_version_id or package_hash — submission remains disabled",
          );
          await load();
          setPreview(null);
          return;
        }
        if (
          (expectedVid && vid !== expectedVid) ||
          (expectedPh && ph.toLowerCase() !== expectedPh.toLowerCase())
        ) {
          setApprovedVersionId(null);
          setApprovedPackageHash(null);
          setApprovalToken("");
          setError(
            "Approval response version binding does not match the pending approval — submission remains disabled",
          );
          await load();
          setPreview(null);
          return;
        }
        setApprovedVersionId(vid);
        setApprovedPackageHash(ph);
        setApprovalToken("");
        onNotice(
          `Approval approved · application ${res.application_status} · version ${vid.slice(0, 8)}`,
        );
      } else {
        setApprovedVersionId(null);
        setApprovedPackageHash(null);
        setApprovalToken("");
        onNotice(`Approval rejected · application ${res.application_status}`);
      }
      await load();
      if (res.application_id) setActiveId(res.application_id);
      setPreview(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Decision failed");
    } finally {
      setBusy(false);
    }
  }

  async function externalSubmit() {
    if (!active) return;
    if (!approvedVersionId || !approvedPackageHash) {
      setError(
        "No approved version binding — freeze, verify, request approval, and approve before recording submission",
      );
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await api.externalSubmitApplication(active.id, {
        application_version_id: approvedVersionId,
        package_hash: approvedPackageHash,
        note: "Human-led portal submit recorded",
        submission_reference: submissionRef.trim() || undefined,
      });
      onNotice(
        res.detail +
          (res.application_version_id
            ? ` · version ${res.application_version_id.slice(0, 8)}`
            : ""),
      );
      await load();
      setActiveId(active.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Submit blocked — need approved version-bound token");
    } finally {
      setBusy(false);
    }
  }

  const eligibility = parseJson(active?.eligibility_json) as {
    overall_status?: string;
    score?: number;
    match_score?: number;
    match_band?: string;
    warnings?: string[];
    criteria?: { label: string; status: string; note?: string }[];
  } | null;

  const draft = parseJson(active?.draft_json) as {
    title?: string;
    mode?: string;
    sections?: { heading: string; body: string; gaps?: string[]; evidence?: unknown[] }[];
    gaps_summary?: string[];
  } | null;

  const quality = parseJson(active?.quality_json) as {
    approved_for_pending?: boolean;
    risk_level?: string;
    flags?: { code: string; message: string; severity: string }[];
  } | null;

  const idx = active ? stepIndex(active.status) : -1;

  return (
    <section data-testid="application-pipeline">
      <div className="page-heading">
        <div>
          <div className="eyebrow">APPLICATION PIPELINE</div>
          <h1>Eligibility → draft → freeze → approval</h1>
          <p>
            Structured steps with immutable version binding and human approval before any external
            submit. No automated portal posting.
          </p>
        </div>
        <button className="secondary-button" type="button" onClick={() => void load()} disabled={busy}>
          <RefreshCw size={16} /> Refresh
        </button>
      </div>

      {error && (
        <div className="demo-warning" role="alert" data-testid="pipeline-error">
          <Activity size={17} />
          <div>
            <b>Error</b>
            <p>{error}</p>
          </div>
        </div>
      )}

      <div className="form-card" style={{ marginBottom: 16 }}>
        <div className="form-section-title">
          <div className="section-icon">
            <Sparkles size={19} />
          </div>
          <div>
            <h3>Start from a catalog opportunity</h3>
            <p>Uses verified/sample opportunities by default.</p>
          </div>
        </div>
        <label>
          Opportunity
          <select
            value={selectedOpp}
            onChange={(e) => setSelectedOpp(e.target.value)}
            data-testid="select-opportunity"
          >
            {opps.map((o) => (
              <option key={o.id} value={o.id}>
                {o.title} ({o.verification_status})
              </option>
            ))}
          </select>
        </label>
        <div className="form-actions">
          <span>{opps.length} available</span>
          <button
            className="primary-button"
            type="button"
            disabled={busy || !selectedOpp}
            data-testid="create-application"
            onClick={() => void startApplication()}
          >
            Create application
          </button>
        </div>
      </div>

      {apps.length === 0 && !busy && (
        <div className="form-card" style={{ marginBottom: 16 }} data-testid="no-applications">
          <p style={{ fontSize: 13 }}>
            No applications yet. Select an opportunity above and create an application to begin
            eligibility, drafting, freeze, and founder approval.
          </p>
        </div>
      )}

      {apps.length > 0 && (
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 16 }}>
          {apps.map((a) => (
            <button
              key={a.id}
              type="button"
              className={a.id === (active?.id || "") ? "primary-button" : "secondary-button"}
              onClick={() => {
                setActiveId(a.id);
                clearVersionState();
                setApprovedVersionId(null);
                setApprovedPackageHash(null);
                setAppDocuments([]);
                setSelectedDocIds([]);
              }}
            >
              {a.status} · {a.id.slice(0, 8)}
            </button>
          ))}
        </div>
      )}

      {active && (
        <>
          <div className="form-card" style={{ marginBottom: 16 }} data-testid="evidence-selection">
            <div className="form-section-title">
              <div className="section-icon">
                <FileText size={19} />
              </div>
              <div>
                <h3>Application evidence selection</h3>
                <p>
                  Choose documents for this application only. Draft and freeze use this set — never
                  the full organisation inventory by default.
                </p>
              </div>
            </div>
            {orgDocuments.length === 0 ? (
              <p style={{ fontSize: 13 }}>No organisation documents yet. Upload documents first.</p>
            ) : (
              <ul style={{ listStyle: "none", padding: 0, margin: 0 }} data-testid="evidence-doc-list">
                {orgDocuments.map((d) => {
                  const checked = selectedDocIds.includes(d.id);
                  return (
                    <li key={d.id} style={{ marginBottom: 6, fontSize: 13 }}>
                      <label style={{ display: "flex", gap: 8, alignItems: "center" }}>
                        <input
                          type="checkbox"
                          checked={checked}
                          data-testid={`evidence-doc-${d.id}`}
                          disabled={busy || hasPendingApproval}
                          onChange={(e) => {
                            setSelectedDocIds((prev) =>
                              e.target.checked
                                ? [...prev, d.id]
                                : prev.filter((id) => id !== d.id),
                            );
                          }}
                        />
                        <span>
                          {d.filename} <span className="tag muted-tag">{d.category}</span>
                          {d.content_hash ? (
                            <code style={{ marginLeft: 6, fontSize: 11 }}>
                              {d.content_hash.slice(0, 12)}…
                            </code>
                          ) : null}
                        </span>
                      </label>
                    </li>
                  );
                })}
              </ul>
            )}
            <div className="form-actions" style={{ marginTop: 12 }}>
              <span data-testid="evidence-selected-count">
                {selectedDocIds.length} selected · {appDocuments.length} saved on application
              </span>
              <button
                className="primary-button"
                type="button"
                disabled={busy || hasPendingApproval}
                data-testid="save-evidence-selection"
                onClick={() => void saveEvidenceSelection()}
              >
                Save evidence selection
              </button>
            </div>
          </div>

          <div className="form-card" style={{ marginBottom: 16 }}>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
              {STEPS.map((s, i) => (
                <span
                  key={s}
                  className="tag"
                  style={{
                    opacity: i <= idx ? 1 : 0.45,
                    background: i <= idx ? "#d9efe0" : undefined,
                  }}
                >
                  {s}
                </span>
              ))}
            </div>
            <p style={{ fontSize: 13 }}>
              Application <code>{active.id}</code>
              {active.submission_reference && (
                <> · submission ref <code>{active.submission_reference}</code></>
              )}
            </p>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 12 }}>
              <button
                className="primary-button"
                type="button"
                disabled={busy}
                data-testid="run-eligibility"
                onClick={() => void runEligibility()}
              >
                <ShieldCheck size={14} /> 1. Run eligibility
              </button>
              <button
                className="primary-button"
                type="button"
                disabled={busy}
                data-testid="run-draft"
                onClick={() => void runDraft()}
              >
                <FileText size={14} /> 2. Generate draft
              </button>
              <button
                className="secondary-button"
                type="button"
                disabled={busy}
                data-testid="request-approval"
                onClick={() => void requestApproval()}
              >
                3. Freeze, verify & request approval
              </button>
              <button className="secondary-button" type="button" disabled={busy} onClick={() => void loadPreview()}>
                Open approval package
              </button>
            </div>
          </div>

          {(frozenVersionId || approvedVersionId) && (
            <div className="form-card" style={{ marginBottom: 16 }} data-testid="version-binding-panel">
              <h3 style={{ fontSize: 14 }}>Immutable version binding</h3>
              {frozenVersionId && (
                <p style={{ fontSize: 12 }} data-testid="frozen-version-id">
                  Frozen version: <code>{frozenVersionId}</code>
                  {frozenVersionNumber != null ? ` (v${frozenVersionNumber})` : ""}
                </p>
              )}
              {frozenPackageHash && (
                <p style={{ fontSize: 12 }} data-testid="frozen-package-hash">
                  Package hash: <code>{frozenPackageHash}</code>
                </p>
              )}
              {manifestVerify && (
                <p style={{ fontSize: 12 }} data-testid="manifest-verify-result">
                  Manifest verify ({manifestVerify.integrity_scope}):{" "}
                  <b>{manifestVerify.matches ? "match" : "MISMATCH"}</b>
                </p>
              )}
              {objectVerify && (
                <p style={{ fontSize: 12 }} data-testid="object-verify-result">
                  Evidence-object verify ({objectVerify.integrity_scope}):{" "}
                  <b>{objectVerify.all_match ? "all match" : "FAILED"}</b>
                </p>
              )}
              {hasPendingApproval && !hasApprovedBinding && (
                <p style={{ fontSize: 12 }} data-testid="pending-approval-status">
                  Approval status: <b>pending</b> — founder decision required before submit
                </p>
              )}
              {hasApprovedBinding && (
                <p style={{ fontSize: 12 }} data-testid="approved-version-id">
                  Approved for submit: <code>{approvedVersionId}</code>
                </p>
              )}
            </div>
          )}

          {eligibility && (
            <div className="form-card" style={{ marginBottom: 16 }} data-testid="eligibility-panel">
              <h3 style={{ fontSize: 14 }}>Eligibility</h3>
              <p style={{ fontSize: 13 }}>
                {eligibility.overall_status} · score {eligibility.score}
                {eligibility.match_score != null && (
                  <> · match {eligibility.match_band} ({Math.round((eligibility.match_score || 0) * 100)}%)</>
                )}
              </p>
              <ul style={{ fontSize: 12, paddingLeft: 18 }}>
                {(eligibility.criteria || []).map((c) => (
                  <li key={c.label}>
                    {c.label}: <b>{c.status}</b>
                    {c.note ? ` — ${c.note}` : ""}
                  </li>
                ))}
              </ul>
              {(eligibility.warnings || []).length > 0 && (
                <p style={{ fontSize: 12, marginTop: 8 }}>{eligibility.warnings?.join(" · ")}</p>
              )}
            </div>
          )}

          {(draft || editSections.length > 0) && (
            <div className="form-card" style={{ marginBottom: 16 }} data-testid="proposal-editor">
              <h3 style={{ fontSize: 14 }}>
                Proposal editor{" "}
                <span className="tag muted-tag">{draft?.mode || "deterministic"}</span>
              </h3>
              <label>
                Title
                <input
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  data-testid="draft-title"
                />
              </label>
              {editSections.map((s, i) => (
                <div key={s.heading + i} style={{ marginTop: 12 }}>
                  <label>
                    {s.heading}
                    <textarea
                      rows={4}
                      value={s.body}
                      data-testid={`section-${i}`}
                      onChange={(e) => {
                        const next = [...editSections];
                        next[i] = { ...next[i], body: e.target.value };
                        setEditSections(next);
                      }}
                      style={{ width: "100%", fontSize: 12 }}
                    />
                  </label>
                  {(s.gaps || []).length > 0 && (
                    <p style={{ fontSize: 11 }} data-testid={`section-gaps-${i}`}>
                      Gaps: {(s.gaps || []).join(", ")}
                    </p>
                  )}
                </div>
              ))}
              {(draft?.gaps_summary || []).length > 0 && (
                <p style={{ fontSize: 12, marginTop: 8 }} data-testid="gaps-summary">
                  Overall gaps: {(draft?.gaps_summary || []).join("; ")}
                </p>
              )}
              <div className="form-actions" style={{ marginTop: 12 }}>
                <span>Edits after freeze require a new freeze and approval</span>
                <button
                  className="secondary-button"
                  type="button"
                  disabled={busy}
                  data-testid="save-draft"
                  onClick={() => void saveEdits()}
                >
                  Save draft edits
                </button>
              </div>
              {quality && (
                <div style={{ marginTop: 12 }} data-testid="quality-review">
                  <p style={{ fontSize: 12 }}>
                    Quality review · risk <b>{quality.risk_level || "n/a"}</b> · pending allowed{" "}
                    {String(quality.approved_for_pending)}
                  </p>
                  {(quality.flags || []).length > 0 && (
                    <ul style={{ fontSize: 12, paddingLeft: 18, marginTop: 6 }}>
                      {(quality.flags || []).map((f) => (
                        <li key={f.code}>
                          <b>{f.severity}</b> [{f.code}]: {f.message}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>
          )}

          <div className="form-card" data-testid="approval-actions">
            <div className="form-section-title">
              <div className="section-icon">
                <CheckCircle2 size={19} />
              </div>
              <div>
                <h3>Human approval & submit recording</h3>
                <p>Approve the frozen package, then record a human-led external submit.</p>
              </div>
            </div>

            {preview && (
              <div data-testid="approval-preview" style={{ fontSize: 12, marginBottom: 12 }}>
                <p>
                  Package preview · status <b>{preview.status}</b> · action{" "}
                  {preview.action_being_approved}
                </p>
                {preview.frozen && (
                  <div style={{ marginTop: 8 }} data-testid="preview-frozen">
                    <p>
                      Frozen version: <code>{preview.frozen.application_version_id}</code> · hash{" "}
                      <code>{preview.frozen.package_hash?.slice(0, 16)}…</code>
                    </p>
                  </div>
                )}
                {preview.mutable_status_note && (
                  <p style={{ marginTop: 6 }} data-testid="mutable-status-note">
                    {preview.mutable_status_note}
                  </p>
                )}
                {(preview.warnings || []).length > 0 && (
                  <p style={{ marginTop: 8 }}>{preview.warnings.join(" · ")}</p>
                )}
              </div>
            )}

            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button
                className="primary-button"
                type="button"
                disabled={busy || !hasPendingApproval}
                data-testid="approve-application"
                onClick={() => void decide("approved")}
              >
                Approve
              </button>
              <button
                className="secondary-button"
                type="button"
                disabled={busy || !hasPendingApproval}
                data-testid="reject-application"
                onClick={() => void decide("rejected")}
              >
                Reject
              </button>
            </div>

            <label style={{ marginTop: 12, display: "block" }}>
              Submission reference (from funder portal)
              <input
                value={submissionRef}
                onChange={(e) => setSubmissionRef(e.target.value)}
                data-testid="submission-reference"
                placeholder="e.g. GRANT-REF-42"
              />
            </label>
            <div className="form-actions" style={{ marginTop: 12 }}>
              <button
                className="primary-button"
                type="button"
                disabled={busy || !hasApprovedBinding}
                data-testid="external-submit"
                onClick={() => void externalSubmit()}
              >
                <Send size={14} /> Record external submit
              </button>
            </div>
          </div>
        </>
      )}
    </section>
  );
}

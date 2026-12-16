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

  const load = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      const [a, o] = await Promise.all([api.listApplications(), api.listOpportunities()]);
      setApps(a);
      setOpps(o);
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
      onNotice("Application created — run eligibility next");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Create failed");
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
      onNotice("Draft edits saved");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save draft failed");
    } finally {
      setBusy(false);
    }
  }

  async function requestApproval() {
    if (!active) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.requestApplicationApproval(active.id);
      setApprovalToken(res.token);
      const prev = await api.approvalPreview(res.application_id);
      setPreview(prev);
      await load();
      setActiveId(res.application_id);
      onNotice("Approval requested — review the package below, then approve");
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
      setError("No pending approval token — request approval first");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await api.decideApplicationApproval(tokenValue, decision);
      onNotice(`Approval ${decision} · application ${res.application_status}`);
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
    setBusy(true);
    setError(null);
    try {
      const res = await api.externalSubmitApplication(
        active.id,
        "Human-led portal submit recorded",
        submissionRef.trim() || undefined,
      );
      onNotice(res.detail);
      await load();
      setActiveId(active.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Submit blocked — need approved token");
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
          <h1>Eligibility → draft → approval</h1>
          <p>
            Structured steps with human approval before any external submit. No automated portal posting.
          </p>
        </div>
        <button className="secondary-button" type="button" onClick={() => void load()} disabled={busy}>
          <RefreshCw size={16} /> Refresh
        </button>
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

      {apps.length > 0 && (
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 16 }}>
          {apps.map((a) => (
            <button
              key={a.id}
              type="button"
              className={a.id === (active?.id || "") ? "primary-button" : "secondary-button"}
              onClick={() => setActiveId(a.id)}
            >
              {a.status} · {a.id.slice(0, 8)}
            </button>
          ))}
        </div>
      )}

      {active && (
        <>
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
                3. Request approval
              </button>
              <button className="secondary-button" type="button" disabled={busy} onClick={() => void loadPreview()}>
                Open approval package
              </button>
            </div>
          </div>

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
                    <p style={{ fontSize: 11 }}>Gaps: {(s.gaps || []).join(", ")}</p>
                  )}
                </div>
              ))}
              {(draft?.gaps_summary || []).length > 0 && (
                <p style={{ fontSize: 12, marginTop: 8 }}>Overall gaps: {draft?.gaps_summary?.join("; ")}</p>
              )}
              <div className="form-actions">
                <span>Section-level edits are audited</span>
                <button
                  className="primary-button"
                  type="button"
                  disabled={busy}
                  data-testid="save-draft"
                  onClick={() => void saveEdits()}
                >
                  Save draft
                </button>
              </div>
            </div>
          )}

          {quality && (
            <div className="form-card" style={{ marginBottom: 16 }}>
              <h3 style={{ fontSize: 14 }}>
                Quality review · risk {quality.risk_level} ·{" "}
                {quality.approved_for_pending ? "may request approval" : "blocked"}
              </h3>
              <p style={{ fontSize: 11 }}>
                Heuristic flags only — not proof that a proposal has zero fabricated claims.
              </p>
              <ul style={{ fontSize: 12, paddingLeft: 18 }}>
                {(quality.flags || []).map((f) => (
                  <li key={f.code + f.message}>
                    [{f.severity}] {f.code}: {f.message}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {preview && (
            <div className="form-card" style={{ marginBottom: 16 }} data-testid="approval-preview">
              <h3 style={{ fontSize: 14 }}>Approval package</h3>
              <p style={{ fontSize: 13 }}>
                <b>{preview.opportunity.title}</b> · {preview.opportunity.funder || "Unknown funder"}
                <br />
                Verification: {preview.opportunity.verification_status}
                {preview.opportunity.last_checked_at
                  ? ` · last checked ${preview.opportunity.last_checked_at}`
                  : ""}
              </p>
              <p style={{ fontSize: 12 }}>Action: <b>{preview.action_being_approved}</b></p>
              {(preview.warnings || []).length > 0 && (
                <ul style={{ fontSize: 12, paddingLeft: 18 }}>
                  {preview.warnings.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
              )}
              <p style={{ fontSize: 12 }}>
                Supporting documents:{" "}
                {preview.documents.map((d) => d.filename).join(", ") || "none"}
              </p>
            </div>
          )}

          <div className="form-card" data-testid="approval-actions">
            <div className="form-section-title">
              <div className="section-icon">
                <CheckCircle2 size={19} />
              </div>
              <div>
                <h3>Founder approval & human-led submission</h3>
                <p>Review the package, approve, then record the funder reference you received.</p>
              </div>
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 10 }}>
              <button
                className="primary-button"
                type="button"
                disabled={busy}
                data-testid="approve-application"
                onClick={() => void decide("approved")}
              >
                Approve
              </button>
              <button
                className="secondary-button"
                type="button"
                disabled={busy}
                onClick={() => void decide("rejected")}
              >
                Reject
              </button>
            </div>
            <label style={{ marginTop: 12 }}>
              Funder submission reference (from human-led portal submit)
              <input
                value={submissionRef}
                onChange={(e) => setSubmissionRef(e.target.value)}
                placeholder="e.g. GRANT-2026-00421"
                data-testid="submission-reference"
              />
            </label>
            <div style={{ marginTop: 10 }}>
              <button
                className="primary-button"
                type="button"
                disabled={busy}
                data-testid="external-submit"
                onClick={() => void externalSubmit()}
              >
                <Send size={14} /> Record human-led submission
              </button>
            </div>
          </div>
        </>
      )}

      {!busy && apps.length === 0 && (
        <div className="empty-state">
          <FileText size={26} />
          <b>No applications yet</b>
          <p>Select an opportunity and create an application to begin the pipeline.</p>
        </div>
      )}
    </section>
  );
}

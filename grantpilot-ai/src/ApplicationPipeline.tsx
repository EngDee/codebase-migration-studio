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
import { api, type ApplicationRecord, type Opportunity } from "./api";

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
      onNotice("Draft + quality review complete");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Draft failed");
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
      await load();
      setActiveId(res.application_id);
      onNotice("Approval token issued — founder must approve before external submit");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Approval request failed");
    } finally {
      setBusy(false);
    }
  }

  async function decide(decision: "approved" | "rejected") {
    if (!approvalToken.trim()) {
      setError("Paste the approval token first");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await api.decideApplicationApproval(approvalToken.trim(), decision);
      onNotice(`Approval ${decision} · application ${res.application_status}`);
      await load();
      if (res.application_id) setActiveId(res.application_id);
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
      const res = await api.externalSubmitApplication(active.id, "Human-led portal submit recorded");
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
    sections?: { heading: string; body: string; gaps?: string[] }[];
    gaps_summary?: string[];
  } | null;

  const quality = parseJson(active?.quality_json) as {
    approved_for_pending?: boolean;
    risk_level?: string;
    flags?: { code: string; message: string; severity: string }[];
  } | null;

  const idx = active ? stepIndex(active.status) : -1;

  return (
    <section>
      <div className="page-heading">
        <div>
          <div className="eyebrow">APPLICATION PIPELINE</div>
          <h1>Eligibility → draft → approval</h1>
          <p>
            Structured steps with human approval before any external submit. No automated portal posting in v1.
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
          <select value={selectedOpp} onChange={(e) => setSelectedOpp(e.target.value)}>
            {opps.map((o) => (
              <option key={o.id} value={o.id}>
                {o.title} ({o.verification_status})
              </option>
            ))}
          </select>
        </label>
        <div className="form-actions">
          <span>{opps.length} available</span>
          <button className="primary-button" type="button" disabled={busy || !selectedOpp} onClick={() => void startApplication()}>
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
              Application <code>{active.id}</code> · opportunity <code>{active.opportunity_id.slice(0, 12)}…</code>
            </p>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 12 }}>
              <button className="primary-button" type="button" disabled={busy} onClick={() => void runEligibility()}>
                <ShieldCheck size={14} /> 1. Run eligibility
              </button>
              <button className="primary-button" type="button" disabled={busy} onClick={() => void runDraft()}>
                <FileText size={14} /> 2. Run draft + quality
              </button>
              <button className="secondary-button" type="button" disabled={busy} onClick={() => void requestApproval()}>
                3. Request approval
              </button>
            </div>
          </div>

          {eligibility && (
            <div className="form-card" style={{ marginBottom: 16 }}>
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

          {draft && (
            <div className="form-card" style={{ marginBottom: 16 }}>
              <h3 style={{ fontSize: 14 }}>Draft: {draft.title}</h3>
              {(draft.sections || []).map((s) => (
                <div key={s.heading} style={{ marginTop: 10 }}>
                  <b style={{ fontSize: 12 }}>{s.heading}</b>
                  <p style={{ fontSize: 12, whiteSpace: "pre-wrap" }}>{s.body}</p>
                </div>
              ))}
              {(draft.gaps_summary || []).length > 0 && (
                <p style={{ fontSize: 12, marginTop: 8 }}>Gaps: {draft.gaps_summary?.join("; ")}</p>
              )}
            </div>
          )}

          {quality && (
            <div className="form-card" style={{ marginBottom: 16 }}>
              <h3 style={{ fontSize: 14 }}>
                Quality Officer · risk {quality.risk_level} ·{" "}
                {quality.approved_for_pending ? "may request approval" : "blocked"}
              </h3>
              <ul style={{ fontSize: 12, paddingLeft: 18 }}>
                {(quality.flags || []).map((f) => (
                  <li key={f.code + f.message}>
                    [{f.severity}] {f.code}: {f.message}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="form-card">
            <div className="form-section-title">
              <div className="section-icon">
                <CheckCircle2 size={19} />
              </div>
              <div>
                <h3>Founder approval</h3>
                <p>Token is required before external submit is recorded.</p>
              </div>
            </div>
            <label>
              Approval token
              <input value={approvalToken} onChange={(e) => setApprovalToken(e.target.value)} placeholder="Paste token from request-approval" />
            </label>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 10 }}>
              <button className="primary-button" type="button" disabled={busy} onClick={() => void decide("approved")}>
                Approve
              </button>
              <button className="secondary-button" type="button" disabled={busy} onClick={() => void decide("rejected")}>
                Reject
              </button>
              <button className="primary-button" type="button" disabled={busy} onClick={() => void externalSubmit()}>
                <Send size={14} /> Record external submit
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

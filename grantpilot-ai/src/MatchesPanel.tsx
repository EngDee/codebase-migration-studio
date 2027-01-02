import { useCallback, useEffect, useState } from "react";
import { Activity, Bookmark, RefreshCw, ShieldCheck, Target } from "lucide-react";
import { api, type EligibilityResult, type MatchItem } from "./api";

export function MatchesPanel({
  onNotice,
  onSave,
}: {
  onNotice: (msg: string) => void;
  onSave: (opportunityId: string) => void;
}) {
  const [matches, setMatches] = useState<MatchItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [elig, setElig] = useState<Record<string, EligibilityResult>>({});

  const load = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      const rows = await api.listMatches(0);
      setMatches(rows);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load matches");
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function runEligibility(opportunityId: string) {
    setBusy(true);
    setError(null);
    try {
      const result = await api.runEligibility(opportunityId);
      setElig((prev) => ({ ...prev, [opportunityId]: result }));
      onNotice(`Eligibility: ${result.overall_status} (score ${result.score}; match ${result.match_score ?? "n/a"})`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Eligibility failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <div className="page-heading">
        <div>
          <div className="eyebrow">PROFILE FIT</div>
          <h1>Matched opportunities</h1>
          <p>
            Ranked against your startup profile. Match score is a ranking signal — not formal eligibility.
            Run eligibility for criterion-level evidence.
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

      <div className="opportunity-list">
        {matches.map((m) => {
          const e = elig[m.opportunity_id];
          return (
            <article className="opportunity-card" key={m.opportunity_id}>
              <div className="opp-top">
                <div className="opp-icon">
                  <Target size={20} />
                </div>
                <div className="opp-title">
                  <h3>{m.title || m.opportunity_id}</h3>
                  <p>
                    {m.funder || "Unknown funder"} · {m.opportunity_type || "grant"} · band{" "}
                    <b>{m.band}</b> · score {(m.score * 100).toFixed(0)}%
                  </p>
                </div>
                <button className="save-button" type="button" onClick={() => onSave(m.opportunity_id)} aria-label="Save">
                  <Bookmark size={18} />
                </button>
              </div>
              <div className="tag-row">
                <span className="tag muted-tag">{m.verification_status}</span>
                <span className="tag muted-tag">{m.band}</span>
              </div>
              {m.reasons.length > 0 && (
                <ul style={{ fontSize: 12, margin: "10px 0 0", paddingLeft: 18 }}>
                  {m.reasons.map((r) => (
                    <li key={r.code + r.detail}>{r.detail}</li>
                  ))}
                </ul>
              )}
              {m.gaps.length > 0 && (
                <p style={{ fontSize: 11, marginTop: 8, opacity: 0.85 }}>Gaps: {m.gaps.join("; ")}</p>
              )}
              <div style={{ display: "flex", gap: 8, marginTop: 12, flexWrap: "wrap" }}>
                <button
                  className="primary-button"
                  type="button"
                  disabled={busy}
                  onClick={() => void runEligibility(m.opportunity_id)}
                >
                  <ShieldCheck size={14} /> Run eligibility
                </button>
                {m.source_url && (
                  <a className="secondary-button" href={m.source_url} target="_blank" rel="noreferrer">
                    Source
                  </a>
                )}
              </div>
              {e && (
                <div
                  style={{
                    marginTop: 12,
                    padding: 10,
                    background: "#f4f8f5",
                    borderRadius: 8,
                    fontSize: 12,
                  }}
                >
                  <b>
                    Eligibility: {e.overall_status} ({e.score}/100)
                  </b>
                  {e.match_score != null && (
                    <span>
                      {" "}
                      · match {e.match_band} ({(e.match_score * 100).toFixed(0)}%)
                    </span>
                  )}
                  <ul style={{ margin: "8px 0 0", paddingLeft: 16 }}>
                    {e.criteria.map((c) => (
                      <li key={c.id}>
                        {c.label}: <b>{c.status}</b>
                        {c.note ? ` — ${c.note}` : ""}
                      </li>
                    ))}
                  </ul>
                  {e.warnings?.length > 0 && (
                    <p style={{ marginTop: 6 }}>{e.warnings.join(" · ")}</p>
                  )}
                </div>
              )}
            </article>
          );
        })}
        {!busy && matches.length === 0 && (
          <div className="empty-state">
            <Target size={26} />
            <b>No matches yet</b>
            <p>Save your profile (country & sector) and ensure verified/sample opportunities exist.</p>
          </div>
        )}
      </div>
    </section>
  );
}

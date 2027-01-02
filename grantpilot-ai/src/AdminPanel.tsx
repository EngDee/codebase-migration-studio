import { FormEvent, useEffect, useState } from "react";
import { Activity, CheckCircle2, RefreshCw, ShieldCheck, Save, XCircle, Globe2, Radar } from "lucide-react";
import {
  api,
  type AdminSetting,
  type NetworkSource,
  type ScanMetric,
  type VerificationItem,
} from "./api";

export function AdminPanel({ onNotice }: { onNotice: (msg: string) => void }) {
  const [settings, setSettings] = useState<AdminSetting[]>([]);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [health, setHealth] = useState<unknown>(null);
  const [allowlistJson, setAllowlistJson] = useState("[]");
  const [queue, setQueue] = useState<VerificationItem[]>([]);
  const [sources, setSources] = useState<NetworkSource[]>([]);
  const [liveEnabled, setLiveEnabled] = useState(false);
  const [scans, setScans] = useState<ScanMetric[]>([]);
  const [region, setRegion] = useState("all");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setBusy(true);
    setError(null);
    try {
      const [s, h, a, q, net, sc] = await Promise.all([
        api.adminSettings(),
        api.adminPaymentHealth(),
        api.adminAllowlist(),
        api.verificationQueue("unverified"),
        api.discoverySources(),
        api.listScans().catch(() => ({ scans: [] as ScanMetric[] })),
      ]);
      setSettings(s.settings);
      setHealth(h);
      setAllowlistJson(JSON.stringify(a.sources || [], null, 2));
      setQueue(q.items || []);
      setSources(net.sources || []);
      setLiveEnabled(Boolean(net.live_enabled));
      setScans(sc.scans || []);
      const d: Record<string, string> = {};
      for (const item of s.settings) {
        d[item.key] = item.is_secret ? "" : item.value || "";
      }
      setDrafts(d);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load admin data");
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function saveSettings(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const payload = settings.map((s) => ({
        key: s.key,
        value: drafts[s.key] ?? "",
      }));
      const res = await api.putAdminSettings(payload);
      setSettings(res.settings);
      onNotice("Settings saved (secrets stored encrypted; not shown in full)");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    } finally {
      setBusy(false);
    }
  }

  async function saveAllowlist(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const sourcesParsed = JSON.parse(allowlistJson);
      if (!Array.isArray(sourcesParsed)) throw new Error("Allowlist must be a JSON array");
      await api.putAdminAllowlist(sourcesParsed);
      onNotice("Discovery allowlist updated");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Allowlist save failed");
    } finally {
      setBusy(false);
    }
  }

  async function decide(id: string, decision: "verified" | "rejected") {
    setBusy(true);
    setError(null);
    try {
      await api.decideVerification(id, decision);
      onNotice(`Opportunity ${decision}`);
      const q = await api.verificationQueue("unverified");
      setQueue(q.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Decision failed");
    } finally {
      setBusy(false);
    }
  }

  async function runLive() {
    setBusy(true);
    setError(null);
    try {
      const res = await api.runDiscoveryLive(region);
      onNotice(`Live scan: ${JSON.stringify(res)}`);
      const sc = await api.listScans();
      setScans(sc.scans || []);
      const q = await api.verificationQueue("unverified");
      setQueue(q.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Live scan failed");
    } finally {
      setBusy(false);
    }
  }

  const byCategory = settings.reduce<Record<string, AdminSetting[]>>((acc, s) => {
    (acc[s.category] ||= []).push(s);
    return acc;
  }, {});

  return (
    <section>
      <div className="page-heading">
        <div>
          <div className="eyebrow">ADMIN CMS</div>
          <h1>Platform settings & verification</h1>
          <p>
            Multi-region source network, allowlisted live scans, human verification queue. Parse ≠ verified.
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
            <CheckCircle2 size={19} />
          </div>
          <div>
            <h3>Verification queue</h3>
            <p>Unverified candidates from fixtures or live allowlisted fetches. Approve only after checking the official URL.</p>
          </div>
        </div>
        {queue.length === 0 ? (
          <p style={{ fontSize: 13, opacity: 0.8 }}>Queue empty.</p>
        ) : (
          <div style={{ display: "grid", gap: 12 }}>
            {queue.map((item) => (
              <div
                key={item.id}
                style={{
                  border: "1px solid #e2e8e2",
                  borderRadius: 10,
                  padding: 12,
                  background: "#fafcfa",
                }}
              >
                <div style={{ fontWeight: 600 }}>{item.title}</div>
                <div style={{ fontSize: 12, marginTop: 4 }}>
                  {item.opportunity_type} · {item.funder || "funder unknown"}
                </div>
                {item.source_url && (
                  <a href={item.source_url} target="_blank" rel="noreferrer" style={{ fontSize: 12 }}>
                    {item.source_url}
                  </a>
                )}
                {item.summary && <p style={{ fontSize: 12, marginTop: 6 }}>{item.summary}</p>}
                <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
                  <button
                    className="primary-button"
                    type="button"
                    disabled={busy}
                    onClick={() => void decide(item.id, "verified")}
                  >
                    <CheckCircle2 size={14} /> Verify
                  </button>
                  <button
                    className="secondary-button"
                    type="button"
                    disabled={busy}
                    onClick={() => void decide(item.id, "rejected")}
                  >
                    <XCircle size={14} /> Reject
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="form-card" style={{ marginBottom: 16 }}>
        <div className="form-section-title">
          <div className="section-icon">
            <Globe2 size={19} />
          </div>
          <div>
            <h3>Multi-region adapter network</h3>
            <p>
              Live mode: <b>{liveEnabled ? "enabled" : "disabled"}</b> (GRANTPILOT_DISCOVERY_LIVE).
              Only allowlisted hosts are fetched.
            </p>
          </div>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
          <select value={region} onChange={(e) => setRegion(e.target.value)} style={{ padding: 8 }}>
            <option value="all">All regions</option>
            <option value="africa">Africa</option>
            <option value="americas">Americas</option>
            <option value="europe">Europe</option>
            <option value="asia">Asia</option>
            <option value="global">Global / DFI / UN</option>
          </select>
          <button className="primary-button" type="button" disabled={busy || !liveEnabled} onClick={() => void runLive()}>
            <Radar size={14} /> Run live scan
          </button>
        </div>
        <div style={{ maxHeight: 180, overflow: "auto", fontSize: 12 }}>
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr>
                <th align="left">Region</th>
                <th align="left">Source</th>
                <th align="left">Host</th>
              </tr>
            </thead>
            <tbody>
              {sources.map((s) => (
                <tr key={s.slug}>
                  <td>{s.region}</td>
                  <td>
                    <a href={s.official_url} target="_blank" rel="noreferrer">
                      {s.name}
                    </a>
                  </td>
                  <td>{s.host}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {scans.length > 0 && (
          <div style={{ marginTop: 12 }}>
            <h4 style={{ fontSize: 13 }}>Recent scan metrics</h4>
            <pre style={{ fontSize: 11, overflow: "auto", background: "#f6f8f6", padding: 12, borderRadius: 8 }}>
              {JSON.stringify(scans.slice(0, 5), null, 2)}
            </pre>
          </div>
        )}
      </div>

      <div className="form-card" style={{ marginBottom: 16 }}>
        <div className="form-section-title">
          <div className="section-icon">
            <ShieldCheck size={19} />
          </div>
          <div>
            <h3>Payment methods health</h3>
            <p>Live ping status — no secrets returned.</p>
          </div>
        </div>
        <pre style={{ fontSize: 11, overflow: "auto", background: "#f6f8f6", padding: 12, borderRadius: 8 }}>
          {health ? JSON.stringify(health, null, 2) : "Loading…"}
        </pre>
      </div>

      <form className="form-card" onSubmit={(e) => void saveSettings(e)}>
        <div className="form-section-title">
          <div className="section-icon">
            <Save size={19} />
          </div>
          <div>
            <h3>Provider keys & flags</h3>
            <p>Leave secret fields blank to keep the existing value.</p>
          </div>
        </div>
        {Object.entries(byCategory).map(([category, items]) => (
          <div key={category} style={{ marginBottom: 18 }}>
            <h3 style={{ fontSize: 13, marginBottom: 10, textTransform: "capitalize" }}>{category}</h3>
            {items.map((item) => (
              <label key={item.key}>
                {item.label}
                {item.is_secret && item.configured ? " (configured — enter new value to rotate)" : ""}
                <input
                  type={item.is_secret ? "password" : "text"}
                  value={drafts[item.key] ?? ""}
                  placeholder={item.is_secret ? (item.configured ? item.value || "••••" : "Not set") : ""}
                  onChange={(e) => setDrafts((d) => ({ ...d, [item.key]: e.target.value }))}
                  autoComplete="off"
                />
              </label>
            ))}
          </div>
        ))}
        <div className="form-actions">
          <span>Never commit keys to git. Stored encrypted in system_settings.</span>
          <button className="primary-button" type="submit" disabled={busy}>
            Save settings
          </button>
        </div>
      </form>

      <form className="form-card" style={{ marginTop: 16 }} onSubmit={(e) => void saveAllowlist(e)}>
        <div className="form-section-title">
          <div className="section-icon">
            <Activity size={19} />
          </div>
          <div>
            <h3>Discovery allowlist</h3>
            <p>JSON array of sources: host, path_prefix, enabled.</p>
          </div>
        </div>
        <label>
          Sources JSON
          <textarea
            value={allowlistJson}
            onChange={(e) => setAllowlistJson(e.target.value)}
            rows={10}
            style={{ width: "100%", fontFamily: "monospace", fontSize: 11, padding: 10 }}
          />
        </label>
        <div className="form-actions">
          <span>Only allowlisted hosts may be used for live discovery.</span>
          <button className="primary-button" type="submit" disabled={busy}>
            Save allowlist
          </button>
        </div>
      </form>
    </section>
  );
}

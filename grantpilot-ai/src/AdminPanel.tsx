import { FormEvent, useEffect, useState } from "react";
import { Activity, RefreshCw, ShieldCheck, Save } from "lucide-react";
import { api, type AdminSetting } from "./api";

export function AdminPanel({ onNotice }: { onNotice: (msg: string) => void }) {
  const [settings, setSettings] = useState<AdminSetting[]>([]);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [health, setHealth] = useState<unknown>(null);
  const [allowlistJson, setAllowlistJson] = useState("[]");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setBusy(true);
    setError(null);
    try {
      const [s, h, a] = await Promise.all([
        api.adminSettings(),
        api.adminPaymentHealth(),
        api.adminAllowlist(),
      ]);
      setSettings(s.settings);
      setHealth(h);
      setAllowlistJson(JSON.stringify(a.sources || [], null, 2));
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
      const sources = JSON.parse(allowlistJson);
      if (!Array.isArray(sources)) throw new Error("Allowlist must be a JSON array");
      await api.putAdminAllowlist(sources);
      onNotice("Discovery allowlist updated");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Allowlist save failed");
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
          <h1>Platform settings</h1>
          <p>Link payment accounts and discovery sources. Secrets are encrypted and only shown masked.</p>
        </div>
        <button className="secondary-button" type="button" onClick={() => void load()} disabled={busy}>
          <RefreshCw size={16} /> Refresh
        </button>
      </div>

      {error && (
        <div className="demo-warning" role="alert">
          <Activity size={17} />
          <div><b>Error</b><p>{error}</p></div>
        </div>
      )}

      <div className="form-card" style={{ marginBottom: 16 }}>
        <div className="form-section-title">
          <div className="section-icon"><ShieldCheck size={19} /></div>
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
          <div className="section-icon"><Save size={19} /></div>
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
          <button className="primary-button" type="submit" disabled={busy}>Save settings</button>
        </div>
      </form>

      <form className="form-card" style={{ marginTop: 16 }} onSubmit={(e) => void saveAllowlist(e)}>
        <div className="form-section-title">
          <div className="section-icon"><Activity size={19} /></div>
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
          <span>Only allowlisted hosts may be used for live discovery later.</span>
          <button className="primary-button" type="submit" disabled={busy}>Save allowlist</button>
        </div>
      </form>
    </section>
  );
}

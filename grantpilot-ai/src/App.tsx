import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity, Bell, Bookmark, BriefcaseBusiness, CircleHelp,
  Compass, FileText, Globe2, LayoutDashboard, LogOut, Menu, Search,
  Settings2, ShieldCheck, Sparkles, Target, UploadCloud, X, ChevronDown,
} from "lucide-react";
import {
  api,
  clearToken,
  hasToken,
  setToken,
  type DocumentMeta,
  type Opportunity,
  type SavedOpportunity,
  type StartupProfile,
} from "./api";
import { AdminPanel } from "./AdminPanel";
import { MatchesPanel } from "./MatchesPanel";
import { ApplicationPipeline } from "./ApplicationPipeline";

type Tab = "Overview" | "Discover funding" | "Matches" | "My startup" | "Applications" | "Admin";

const tabs: { label: Tab; icon: typeof LayoutDashboard }[] = [
  { label: "Overview", icon: LayoutDashboard },
  { label: "Discover funding", icon: Compass },
  { label: "Matches", icon: Target },
  { label: "My startup", icon: BriefcaseBusiness },
  { label: "Applications", icon: FileText },
  { label: "Admin", icon: Settings2 },
];

function App() {
  const [authed, setAuthed] = useState(hasToken());
  const [tab, setTab] = useState<Tab>("Overview");
  const [query, setQuery] = useState("");
  const [mobileNav, setMobileNav] = useState(false);
  const [notice, setNotice] = useState("Connected mode · API data when signed in");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [opportunities, setOpportunities] = useState<Opportunity[]>([]);
  const [saved, setSaved] = useState<SavedOpportunity[]>([]);
  const [profile, setProfile] = useState<StartupProfile | null>(null);
  const [documents, setDocuments] = useState<DocumentMeta[]>([]);

  const [profileName, setProfileName] = useState("");
  const [sector, setSector] = useState("Agriculture & food systems");
  const [country, setCountry] = useState("Kenya");
  const [stage, setStage] = useState("Idea / pre-seed");
  const [summary, setSummary] = useState("");

  const loadWorkspace = useCallback(async () => {
    if (!hasToken()) return;
    setBusy(true);
    setError(null);
    try {
      const [opps, savedRows, prof, docs] = await Promise.all([
        api.listOpportunities(),
        api.listSaved(),
        api.getProfile(),
        api.listDocuments(),
      ]);
      setOpportunities(opps);
      setSaved(savedRows);
      setProfile(prof);
      setDocuments(docs);
      if (prof) {
        setProfileName(prof.company_name || "");
        setCountry(prof.country || "Kenya");
        setSector(prof.sector || "Agriculture & food systems");
        setStage(prof.stage || "Idea / pre-seed");
        setSummary(prof.summary || "");
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Failed to load workspace";
      setError(msg);
      if (msg.toLowerCase().includes("invalid token") || msg.toLowerCase().includes("not authenticated")) {
        clearToken();
        setAuthed(false);
      }
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    if (authed) void loadWorkspace();
  }, [authed, loadWorkspace]);

  const filtered = useMemo(() => {
    const q = query.toLowerCase();
    return opportunities.filter((item) =>
      [item.title, item.funder || "", item.opportunity_type, item.summary || "", item.verification_status]
        .join(" ")
        .toLowerCase()
        .includes(q),
    );
  }, [opportunities, query]);

  const savedIds = useMemo(() => new Set(saved.map((s) => s.opportunity_id)), [saved]);

  async function onAuthSuccess(token: string) {
    setToken(token);
    setAuthed(true);
    setNotice("Signed in · workspace loaded from GrantPilot API");
  }

  function logout() {
    clearToken();
    setAuthed(false);
    setOpportunities([]);
    setSaved([]);
    setProfile(null);
    setDocuments([]);
    setNotice("Signed out");
  }

  async function toggleSaved(oppId: string) {
    try {
      const existing = saved.find((s) => s.opportunity_id === oppId);
      if (existing) {
        await api.deleteSaved(existing.id);
        setSaved((rows) => rows.filter((r) => r.id !== existing.id));
        setNotice("Removed from saved");
      } else {
        const row = await api.saveOpportunity(oppId);
        setSaved((rows) => [...rows, row]);
        setNotice("Saved opportunity");
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save failed");
    }
  }

  async function saveProfile(e: FormEvent) {
    e.preventDefault();
    if (!profileName.trim()) {
      setError("Company name is required");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const prof = await api.putProfile({
        company_name: profileName.trim(),
        country,
        sector,
        stage,
        summary: summary || null,
      });
      setProfile(prof);
      setNotice(`Profile saved for ${prof.company_name}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Profile save failed");
    } finally {
      setBusy(false);
    }
  }

  async function onUpload(file: File | null) {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const doc = await api.uploadDocument(file, "other");
      setDocuments((d) => [doc, ...d]);
      setNotice(`Uploaded ${doc.filename}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setBusy(false);
    }
  }

  if (!authed) {
    return <AuthScreen onSuccess={onAuthSuccess} notice={notice} setNotice={setNotice} />;
  }

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileNav ? "sidebar-open" : ""}`}>
        <div className="brand">
          <div className="brand-mark"><Sparkles size={21} /></div>
          <div><strong>GrantPilot <span>AI</span></strong><small>FUNDING INTELLIGENCE</small></div>
          <button className="icon-button mobile-close" onClick={() => setMobileNav(false)} aria-label="Close menu"><X size={18} /></button>
        </div>
        <div className="workspace-label">WORKSPACE</div>
        <nav>
          {tabs.map(({ label, icon: Icon }) => (
            <button key={label} className={`nav-link ${tab === label ? "active" : ""}`} onClick={() => { setTab(label); setMobileNav(false); }}>
              <Icon size={18} /><span>{label}</span>
              {label === "Applications" && <i className="nav-count">{saved.length}</i>}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="help-card"><CircleHelp size={18} /><div><b>API</b><small>{api.baseUrl}</small></div></div>
          <button className="nav-link" onClick={logout}><LogOut size={18} /><span>Sign out</span></button>
          <div className="user-row">
            <div className="avatar">{(profileName || "GP").slice(0, 2).toUpperCase()}</div>
            <div><b>{profile?.company_name || "Founder workspace"}</b><small>{busy ? "Syncing…" : "Signed in"}</small></div>
            <ChevronDown size={15} />
          </div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <button className="icon-button mobile-menu" onClick={() => setMobileNav(true)} aria-label="Open menu"><Menu size={20} /></button>
          <div className="crumb">GrantPilot AI <span>/</span> <b>{tab}</b></div>
          <div className="top-actions">
            <div className="preview-pill"><span /> LIVE API</div>
            <button className="icon-button" aria-label="Notifications" onClick={() => setNotice("No new notifications")}><Bell size={18} /></button>
            <div className="avatar">{(profileName || "GP").slice(0, 2).toUpperCase()}</div>
          </div>
        </header>

        <div className="content">
          <div className="notice">
            <ShieldCheck size={16} />
            <span>{notice}</span>
            <button onClick={() => setNotice("Connected mode · API data when signed in")}>Dismiss</button>
          </div>
          {error && <div className="demo-warning" role="alert"><Activity size={17} /><div><b>Something went wrong</b><p>{error}</p></div></div>}

          {tab === "Overview" && (
            <Overview setTab={setTab} savedCount={saved.length} oppCount={opportunities.length} hasProfile={Boolean(profile)} docCount={documents.length} />
          )}

          {tab === "Discover funding" && (
            <section>
              <div className="page-heading">
                <div>
                  <div className="eyebrow">FUNDING INTELLIGENCE</div>
                  <h1>Discover opportunities</h1>
                  <p>Catalog defaults to verified + sample. Unverified items stay in the admin verification queue.</p>
                </div>
                <button className="secondary-button" onClick={() => void loadWorkspace()} disabled={busy}>Refresh</button>
              </div>
              <div className="search-box"><Search size={18} /><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search title, funder, type…" /></div>
              <div className="opportunity-list">
                {filtered.map((item) => (
                  <article className="opportunity-card" key={item.id}>
                    <div className="opp-top">
                      <div className="opp-icon"><Globe2 size={20} /></div>
                      <div className="opp-title">
                        <h3>{item.title}</h3>
                        <p>{item.funder || "Unknown funder"} · {item.opportunity_type}</p>
                      </div>
                      <button className={`save-button ${savedIds.has(item.id) ? "saved" : ""}`} onClick={() => void toggleSaved(item.id)} aria-label="Save opportunity">
                        <Bookmark size={18} />
                      </button>
                    </div>
                    {item.summary && <p style={{ fontSize: 11, margin: "10px 0 0" }}>{item.summary}</p>}
                    <div className="tag-row">
                      <span className="tag muted-tag">{item.opportunity_type}</span>
                      <span className="tag muted-tag">{item.verification_status}</span>
                    </div>
                  </article>
                ))}
                {!busy && filtered.length === 0 && (
                  <div className="empty-state"><Search size={26} /><b>No opportunities yet</b><p>Run seed or discovery, then verify candidates.</p></div>
                )}
              </div>
            </section>
          )}

          {tab === "Matches" && (
            <MatchesPanel onNotice={setNotice} onSave={(id) => void toggleSaved(id)} />
          )}

          {tab === "My startup" && (
            <section>
              <div className="page-heading">
                <div>
                  <div className="eyebrow">STARTUP PROFILE</div>
                  <h1>Your organisation</h1>
                  <p>Country and sector drive Matches ranking and eligibility.</p>
                </div>
                <div className="profile-progress"><span>PROFILE</span><b>{profile ? "Saved" : "Draft"}</b></div>
              </div>
              <form className="form-card" onSubmit={(e) => void saveProfile(e)}>
                <label>Startup or organisation name
                  <input value={profileName} onChange={(e) => setProfileName(e.target.value)} required />
                </label>
                <div className="form-grid">
                  <label>Country<select value={country} onChange={(e) => setCountry(e.target.value)}>{["Kenya", "Uganda", "Tanzania", "Rwanda", "Nigeria", "South Africa", "Other"].map((c) => <option key={c}>{c}</option>)}</select></label>
                  <label>Primary sector<select value={sector} onChange={(e) => setSector(e.target.value)}>{["Agriculture & food systems", "Climate & environment", "Technology", "Health", "Education", "Other"].map((s) => <option key={s}>{s}</option>)}</select></label>
                  <label>Business stage<select value={stage} onChange={(e) => setStage(e.target.value)}>{["Idea / pre-seed", "Early stage", "Growth", "Established"].map((s) => <option key={s}>{s}</option>)}</select></label>
                  <label>Short summary<input value={summary} onChange={(e) => setSummary(e.target.value)} /></label>
                </div>
                <div className="form-actions">
                  <span>Tenant-scoped</span>
                  <button className="primary-button" type="submit" disabled={busy}>Save profile</button>
                </div>
              </form>
              <div className="form-card" style={{ marginTop: 16 }}>
                <label className="secondary-button" style={{ width: "fit-content" }}>
                  <UploadCloud size={16} /> Upload file
                  <input type="file" hidden onChange={(e) => void onUpload(e.target.files?.[0] || null)} />
                </label>
                <div className="opportunity-list" style={{ marginTop: 14 }}>
                  {documents.map((d) => (
                    <article className="opportunity-card" key={d.id}>
                      <div className="opp-top">
                        <div className="opp-icon"><FileText size={18} /></div>
                        <div className="opp-title"><h3>{d.filename}</h3><p>{d.category}</p></div>
                      </div>
                    </article>
                  ))}
                </div>
              </div>
            </section>
          )}

          {tab === "Applications" && (
            <>
              <ApplicationPipeline onNotice={setNotice} />
              {saved.length > 0 && (
                <section style={{ marginTop: 24 }}>
                  <h2 style={{ fontSize: 16, marginBottom: 12 }}>Saved bookmarks</h2>
                  <div className="opportunity-list">
                    {saved.map((row) => (
                      <article className="opportunity-card" key={row.id}>
                        <div className="opp-top">
                          <div className="opp-icon"><Bookmark size={18} /></div>
                          <div className="opp-title">
                            <h3>{row.opportunity?.title || row.opportunity_id}</h3>
                            <p>{row.status}</p>
                          </div>
                          <button className="secondary-button" type="button" onClick={() => void toggleSaved(row.opportunity_id)}>
                            Remove
                          </button>
                        </div>
                      </article>
                    ))}
                  </div>
                </section>
              )}
            </>
          )}

          {tab === "Admin" && <AdminPanel onNotice={setNotice} />}

          <footer>GRANTPILOT AI <span>·</span> INDEPENDENT DEVELOPMENT WORKSPACE</footer>
        </div>
      </main>
      {mobileNav && <button className="scrim" onClick={() => setMobileNav(false)} aria-label="Close navigation" />}
    </div>
  );
}

function AuthScreen({
  onSuccess,
  notice,
  setNotice,
}: {
  onSuccess: (token: string) => void;
  notice: string;
  setNotice: (n: string) => void;
}) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("demo@grantpilot.local");
  const [password, setPassword] = useState("demo-password-change-me");
  const [orgName, setOrgName] = useState("");
  const [fullName, setFullName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res =
        mode === "login"
          ? await api.login(email, password)
          : await api.register({
              email,
              password,
              organisation_name: orgName || "My Startup",
              full_name: fullName || undefined,
            });
      onSuccess(res.access_token);
      setNotice(mode === "login" ? "Welcome back" : "Account created");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="app-shell" style={{ display: "grid", placeItems: "center", padding: 24 }}>
      <form className="form-card" style={{ width: "min(420px, 100%)" }} onSubmit={(e) => void submit(e)}>
        <div className="brand" style={{ paddingBottom: 16 }}>
          <div className="brand-mark" style={{ background: "#d9efe0", color: "#12392b" }}><Sparkles size={21} /></div>
          <div><strong style={{ color: "#1c3027" }}>GrantPilot <span style={{ color: "#3e7957" }}>AI</span></strong></div>
        </div>
        <p style={{ marginBottom: 16 }}>{notice}. Backend: {api.baseUrl}</p>
        {error && <div className="demo-warning" role="alert"><b>{error}</b></div>}
        <label>Email<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></label>
        <label>Password<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} /></label>
        {mode === "register" && (
          <>
            <label>Organisation name<input value={orgName} onChange={(e) => setOrgName(e.target.value)} required /></label>
            <label>Your name<input value={fullName} onChange={(e) => setFullName(e.target.value)} /></label>
          </>
        )}
        <div className="form-actions">
          <button type="button" className="secondary-button" onClick={() => setMode(mode === "login" ? "register" : "login")}>
            {mode === "login" ? "Create account" : "Have an account?"}
          </button>
          <button className="primary-button" type="submit" disabled={busy}>
            {busy ? "Please wait…" : mode === "login" ? "Sign in" : "Register"}
          </button>
        </div>
      </form>
    </div>
  );
}

function Overview({
  setTab,
  savedCount,
  oppCount,
  hasProfile,
  docCount,
}: {
  setTab: (tab: Tab) => void;
  savedCount: number;
  oppCount: number;
  hasProfile: boolean;
  docCount: number;
}) {
  return (
    <section>
      <div className="welcome-row">
        <div>
          <div className="eyebrow">YOUR FUNDING COMMAND CENTRE</div>
          <h1>Good to have you here.</h1>
          <p>Discover funding, match to your profile, assess eligibility, and track applications.</p>
        </div>
      </div>
      <div className="stats-grid">
        <div className="stat-card"><div className="stat-icon green"><Compass size={18} /></div><small>OPPORTUNITIES</small><strong>{oppCount}</strong></div>
        <div className="stat-card"><div className="stat-icon blue"><Target size={18} /></div><small>PROFILE</small><strong>{hasProfile ? "Ready" : "—"}</strong></div>
        <div className="stat-card"><div className="stat-icon amber"><FileText size={18} /></div><small>DOCUMENTS</small><strong>{docCount}</strong></div>
        <div className="stat-card"><div className="stat-icon violet"><Bookmark size={18} /></div><small>SAVED</small><strong>{savedCount}</strong></div>
      </div>
      <div className="action-row" style={{ display: "flex", gap: 12, flexWrap: "wrap", marginTop: 16 }}>
        <button className="primary-button" type="button" onClick={() => setTab("Applications")}>
          <FileText size={16} /> Application pipeline
        </button>
        <button className="secondary-button" type="button" onClick={() => setTab("Matches")}>
          <Target size={16} /> View matches
        </button>
        <button className="secondary-button" type="button" onClick={() => setTab("Discover funding")}>
          <Compass size={16} /> Discover funding
        </button>
      </div>
    </section>
  );
}

export default App;

import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity, ArrowUpRight, Bell, Bookmark, BriefcaseBusiness, CircleHelp,
  Compass, FileText, Globe2, LayoutDashboard, LogOut, Menu, Plus, Search,
  Settings2, ShieldCheck, Sparkles, Target, UploadCloud, Users, X, ChevronDown,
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

type Tab = "Overview" | "Discover funding" | "My startup" | "Applications";

const tabs: { label: Tab; icon: typeof LayoutDashboard }[] = [
  { label: "Overview", icon: LayoutDashboard },
  { label: "Discover funding", icon: Compass },
  { label: "My startup", icon: BriefcaseBusiness },
  { label: "Applications", icon: FileText },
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
            <Overview
              setTab={setTab}
              savedCount={saved.length}
              oppCount={opportunities.length}
              hasProfile={Boolean(profile)}
              docCount={documents.length}
            />
          )}

          {tab === "Discover funding" && (
            <section>
              <div className="page-heading">
                <div>
                  <div className="eyebrow">FUNDING INTELLIGENCE</div>
                  <h1>Discover opportunities</h1>
                  <p>Catalog from the GrantPilot API. Sample rows are marked — never invent real calls in the UI.</p>
                </div>
                <button className="secondary-button" onClick={() => void loadWorkspace()} disabled={busy}>Refresh</button>
              </div>
              <div className="search-box"><Search size={18} /><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search title, funder, type…" /></div>
              <div className="demo-warning">
                <Activity size={17} />
                <div>
                  <b>Trust the verification_status field</b>
                  <p>Records with status <code>sample</code> are for development only. Do not treat them as open calls.</p>
                </div>
              </div>
              <div className="opportunity-list">
                {filtered.map((item) => (
                  <article className="opportunity-card" key={item.id}>
                    <div className="opp-top">
                      <div className="opp-icon"><Globe2 size={20} /></div>
                      <div className="opp-title">
                        <h3>{item.title}</h3>
                        <p>{item.funder || "Unknown funder"} · {item.opportunity_type}</p>
                      </div>
                      <button
                        className={`save-button ${savedIds.has(item.id) ? "saved" : ""}`}
                        onClick={() => void toggleSaved(item.id)}
                        aria-label="Save opportunity"
                      >
                        <Bookmark size={18} />
                      </button>
                    </div>
                    {item.summary && <p style={{ fontSize: 11, margin: "10px 0 0" }}>{item.summary}</p>}
                    <div className="tag-row">
                      <span className="tag muted-tag">{item.opportunity_type}</span>
                      <span className="tag muted-tag">{item.verification_status}</span>
                      {item.source_url && (
                        <a className="tag" href={item.source_url} target="_blank" rel="noreferrer">Source</a>
                      )}
                    </div>
                    <div className="opp-meta">
                      <div><small>DEADLINE</small><b>{item.deadline ? new Date(item.deadline).toLocaleDateString() : "Not listed"}</b></div>
                      <span className="demo-label">{item.verification_status === "sample" ? "SAMPLE" : item.verification_status.toUpperCase()}</span>
                    </div>
                  </article>
                ))}
                {!busy && filtered.length === 0 && (
                  <div className="empty-state"><Search size={26} /><b>No opportunities yet</b><p>Run the API seed or discovery later. Empty catalog is intentional when nothing is verified.</p></div>
                )}
              </div>
            </section>
          )}

          {tab === "My startup" && (
            <section>
              <div className="page-heading">
                <div>
                  <div className="eyebrow">STARTUP PROFILE</div>
                  <h1>Your organisation</h1>
                  <p>Saved to your tenant on the GrantPilot API — not shared with other organisations.</p>
                </div>
                <div className="profile-progress"><span>PROFILE</span><b>{profile ? "Saved" : "Draft"}</b></div>
              </div>
              <form className="form-card" onSubmit={(e) => void saveProfile(e)}>
                <div className="form-section-title">
                  <div className="section-icon"><BriefcaseBusiness size={19} /></div>
                  <div><h3>Organisation details</h3><p>Used for eligibility checks later — only facts you provide.</p></div>
                </div>
                <label>Startup or organisation name
                  <input value={profileName} onChange={(e) => setProfileName(e.target.value)} placeholder="Registered or trading name" required />
                </label>
                <div className="form-grid">
                  <label>Country
                    <select value={country} onChange={(e) => setCountry(e.target.value)}>
                      {["Kenya", "Uganda", "Tanzania", "Rwanda", "Nigeria", "South Africa", "Other"].map((c) => <option key={c}>{c}</option>)}
                    </select>
                  </label>
                  <label>Primary sector
                    <select value={sector} onChange={(e) => setSector(e.target.value)}>
                      {["Agriculture & food systems", "Climate & environment", "Technology", "Health", "Education", "Manufacturing", "Creative industries", "Other"].map((s) => <option key={s}>{s}</option>)}
                    </select>
                  </label>
                  <label>Business stage
                    <select value={stage} onChange={(e) => setStage(e.target.value)}>
                      {["Idea / pre-seed", "Early stage", "Growth", "Established"].map((s) => <option key={s}>{s}</option>)}
                    </select>
                  </label>
                  <label>Short summary
                    <input value={summary} onChange={(e) => setSummary(e.target.value)} placeholder="What you do (optional)" />
                  </label>
                </div>
                <div className="form-actions">
                  <span>Stored under your organisation_id only.</span>
                  <button className="primary-button" type="submit" disabled={busy}>Save profile <ArrowUpRight size={16} /></button>
                </div>
              </form>

              <div className="form-card" style={{ marginTop: 16 }}>
                <div className="form-section-title">
                  <div className="section-icon"><UploadCloud size={19} /></div>
                  <div><h3>Documents</h3><p>Private uploads (PDF, images, Office, text · max 10MB).</p></div>
                </div>
                <label className="secondary-button" style={{ width: "fit-content" }}>
                  <UploadCloud size={16} /> Upload file
                  <input type="file" hidden onChange={(e) => void onUpload(e.target.files?.[0] || null)} />
                </label>
                <div className="opportunity-list" style={{ marginTop: 14 }}>
                  {documents.map((d) => (
                    <article className="opportunity-card" key={d.id}>
                      <div className="opp-top">
                        <div className="opp-icon"><FileText size={18} /></div>
                        <div className="opp-title">
                          <h3>{d.filename}</h3>
                          <p>{d.category} · {(d.size_bytes / 1024).toFixed(1)} KB</p>
                        </div>
                        <a className="secondary-button" href={api.downloadUrl(d.id)} target="_blank" rel="noreferrer">
                          Download
                        </a>
                      </div>
                    </article>
                  ))}
                  {documents.length === 0 && <div className="empty-state"><b>No documents yet</b><p>Upload pitch decks, registration docs, or financials.</p></div>}
                </div>
              </div>

              <div className="privacy-note">
                <ShieldCheck size={18} />
                <div><b>Tenant isolation</b><p>API filters and Postgres RLS (when enabled) keep other organisations from reading your profile or files.</p></div>
              </div>
            </section>
          )}

          {tab === "Applications" && (
            <section>
              <div className="page-heading">
                <div>
                  <div className="eyebrow">PIPELINE</div>
                  <h1>Saved opportunities</h1>
                  <p>Full application workflow (eligibility → draft → approval) lands in later slices. Saved items are live now.</p>
                </div>
                <button className="primary-button" onClick={() => setTab("Discover funding")}><Plus size={17} /> Discover</button>
              </div>
              <div className="pipeline-stats">
                <div><small>SAVED</small><b>{saved.length}</b></div>
                <div><small>IN PREPARATION</small><b>0</b></div>
                <div><small>AWAITING APPROVAL</small><b>0</b></div>
                <div><small>SUBMITTED</small><b>0</b></div>
              </div>
              <div className="opportunity-list" style={{ marginTop: 16 }}>
                {saved.map((row) => (
                  <article className="opportunity-card" key={row.id}>
                    <div className="opp-top">
                      <div className="opp-icon"><Bookmark size={18} /></div>
                      <div className="opp-title">
                        <h3>{row.opportunity?.title || row.opportunity_id}</h3>
                        <p>Status: {row.status}{row.notes ? ` · ${row.notes}` : ""}</p>
                      </div>
                      <button className="secondary-button" onClick={() => void toggleSaved(row.opportunity_id)}>Remove</button>
                    </div>
                  </article>
                ))}
                {saved.length === 0 && (
                  <div className="empty-state large-empty">
                    <div className="empty-icon"><FileText size={25} /></div>
                    <h3>No saved opportunities</h3>
                    <p>Save items from Discover. Applications with founder approval come next.</p>
                    <button className="secondary-button" onClick={() => setTab("Discover funding")}>Explore funding <ArrowUpRight size={16} /></button>
                  </div>
                )}
              </div>
              <div className="approval-note">
                <ShieldCheck size={19} />
                <div><b>Founder approval is mandatory</b><p>GrantPilot will never submit externally without explicit approval from an authorised founder.</p></div>
              </div>
            </section>
          )}

          <footer>GRANTPILOT AI <span>·</span> BUILDING FUNDING ACCESS, ONE STARTUP AT A TIME <span className="footer-right">Independent development workspace</span></footer>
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
          <div>
            <strong style={{ color: "#1c3027" }}>GrantPilot <span style={{ color: "#3e7957" }}>AI</span></strong>
            <small style={{ color: "#71927f" }}>SIGN IN TO YOUR WORKSPACE</small>
          </div>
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
        <p style={{ fontSize: 10, marginTop: 12 }}>Demo seed: demo@grantpilot.local / demo-password-change-me (after docker seed).</p>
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
  const stepsDone = (hasProfile ? 1 : 0) + (oppCount > 0 ? 1 : 0) + (savedCount > 0 ? 1 : 0);
  return (
    <section>
      <div className="welcome-row">
        <div>
          <div className="eyebrow">YOUR FUNDING COMMAND CENTRE</div>
          <h1>Good to have you here.</h1>
          <p>Discover funding, keep your profile accurate, and stay on top of every opportunity — with humans in control of submissions.</p>
        </div>
        <div className="welcome-art">
          <div className="orbit orbit-one" /><div className="orbit orbit-two" />
          <div className="art-core"><Sparkles size={29} /></div>
          <div className="art-dot dot-one" /><div className="art-dot dot-two" />
        </div>
      </div>
      <div className="stats-grid">
        <div className="stat-card"><div className="stat-icon green"><Compass size={18} /></div><small>OPPORTUNITIES</small><strong>{oppCount}</strong><span>From API catalog</span></div>
        <div className="stat-card"><div className="stat-icon blue"><Target size={18} /></div><small>PROFILE</small><strong>{hasProfile ? "Ready" : "—"}</strong><span>{hasProfile ? "Saved on server" : "Not saved yet"}</span></div>
        <div className="stat-card"><div className="stat-icon amber"><FileText size={18} /></div><small>DOCUMENTS</small><strong>{docCount}</strong><span>Private uploads</span></div>
        <div className="stat-card"><div className="stat-icon violet"><Bookmark size={18} /></div><small>SAVED</small><strong>{savedCount}</strong><span>Pipeline bookmarks</span></div>
      </div>
      <div className="section-heading">
        <div><h2>Start building your funding pipeline</h2><p>Complete these steps to get the most from GrantPilot.</p></div>
        <span className="step-count">{stepsDone} OF 3 COMPLETE</span>
      </div>
      <div className="steps-grid">
        <button className="step-card" onClick={() => setTab("My startup")}><div className="step-number">01</div><div className="step-icon"><Users size={19} /></div><h3>Build your startup profile</h3><p>Organisation, sector, stage — facts only.</p><span>Set up profile <ArrowUpRight size={15} /></span></button>
        <button className="step-card" onClick={() => setTab("Discover funding")}><div className="step-number">02</div><div className="step-icon"><Globe2 size={19} /></div><h3>Explore funding opportunities</h3><p>Browse the API catalog; respect sample vs verified.</p><span>Discover funding <ArrowUpRight size={15} /></span></button>
        <button className="step-card" onClick={() => setTab("Applications")}><div className="step-number">03</div><div className="step-icon"><FileText size={19} /></div><h3>Save and track</h3><p>Bookmark fits; applications with approval come next.</p><span>View pipeline <ArrowUpRight size={15} /></span></button>
      </div>
    </section>
  );
}

export default App;

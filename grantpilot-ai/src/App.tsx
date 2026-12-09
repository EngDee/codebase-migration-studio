import { useMemo, useState } from "react";
import {
  Activity, ArrowDownRight, ArrowUpRight, Bell, Bookmark, BriefcaseBusiness,
  CheckCircle2, ChevronDown, CircleHelp, Clock3, Compass, FileText, Filter,
  Globe2, LayoutDashboard, Menu, Plus, Search, Settings2, ShieldCheck,
  Sparkles, Target, UploadCloud, Users, Wallet, X
} from "lucide-react";

type Tab = "Overview" | "Discover funding" | "My startup" | "Applications";
type Opportunity = {
  id: number; name: string; provider: string; type: string; geography: string;
  sectors: string[]; stage: string; amount: string; deadline: string;
  score: number; status: "Illustrative demo";
};

const demoOpportunities: Opportunity[] = [
  { id: 1, name: "Climate Innovation Challenge", provider: "Illustrative programme", type: "Grant", geography: "Global / selected countries", sectors: ["Climate", "Agriculture"], stage: "Early stage", amount: "Varies by call", deadline: "Not verified", score: 94, status: "Illustrative demo" },
  { id: 2, name: "Inclusive Enterprise Growth Fund", provider: "Illustrative programme", type: "Grant", geography: "Africa", sectors: ["SME", "Technology"], stage: "Growth", amount: "Varies by call", deadline: "Not verified", score: 87, status: "Illustrative demo" },
  { id: 3, name: "Sustainable Food Systems Prize", provider: "Illustrative programme", type: "Prize", geography: "International", sectors: ["Food systems", "Agriculture"], stage: "All stages", amount: "Prize-based", deadline: "Not verified", score: 82, status: "Illustrative demo" }
];

const tabs: { label: Tab; icon: typeof LayoutDashboard }[] = [
  { label: "Overview", icon: LayoutDashboard },
  { label: "Discover funding", icon: Compass },
  { label: "My startup", icon: BriefcaseBusiness },
  { label: "Applications", icon: FileText }
];

function App() {
  const [tab, setTab] = useState<Tab>("Overview");
  const [query, setQuery] = useState("");
  const [saved, setSaved] = useState<number[]>([]);
  const [mobileNav, setMobileNav] = useState(false);
  const [notice, setNotice] = useState("Development preview · Demo data only");
  const [profileName, setProfileName] = useState("");
  const [sector, setSector] = useState("Agriculture & food systems");
  const [country, setCountry] = useState("Kenya");
  const [stage, setStage] = useState("Idea / pre-seed");

  const filtered = useMemo(() => demoOpportunities.filter((item) =>
    [item.name, item.provider, item.type, item.geography, ...item.sectors].join(" ").toLowerCase().includes(query.toLowerCase())
  ), [query]);

  const toggleSaved = (id: number) => setSaved((current) => current.includes(id) ? current.filter((x) => x !== id) : [...current, id]);

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileNav ? "sidebar-open" : ""}`}>
        <div className="brand">
          <div className="brand-mark"><Sparkles size={21} /></div>
          <div><strong>GrantPilot <span>AI</span></strong><small>FUNDING INTELLIGENCE</small></div>
          <button className="icon-button mobile-close" onClick={() => setMobileNav(false)} aria-label="Close menu"><X size={18}/></button>
        </div>
        <div className="workspace-label">WORKSPACE</div>
        <nav>
          {tabs.map(({ label, icon: Icon }) => (
            <button key={label} className={`nav-link ${tab === label ? "active" : ""}`} onClick={() => { setTab(label); setMobileNav(false); }}>
              <Icon size={18}/><span>{label}</span>{label === "Applications" && <i className="nav-count">0</i>}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="help-card"><CircleHelp size={18}/><div><b>Need a hand?</b><small>Learn how GrantPilot works.</small></div></div>
          <button className="nav-link"><Settings2 size={18}/><span>Settings</span></button>
          <div className="user-row"><div className="avatar">DM</div><div><b>Founder workspace</b><small>Preview account</small></div><ChevronDown size={15}/></div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <button className="icon-button mobile-menu" onClick={() => setMobileNav(true)} aria-label="Open menu"><Menu size={20}/></button>
          <div className="crumb">GrantPilot AI <span>/</span> <b>{tab}</b></div>
          <div className="top-actions"><div className="preview-pill"><span/> PREVIEW MODE</div><button className="icon-button" aria-label="Notifications" onClick={() => setNotice("No notifications in this demo workspace.")}><Bell size={18}/></button><div className="avatar">DM</div></div>
        </header>

        <div className="content">
          <div className="notice"><ShieldCheck size={16}/><span>{notice}</span><button onClick={() => setNotice("Development preview · Demo data only")}>Dismiss</button></div>

          {tab === "Overview" && <Overview setTab={setTab} savedCount={saved.length}/>}
          {tab === "Discover funding" && <section>
            <div className="page-heading"><div><div className="eyebrow">FUNDING INTELLIGENCE</div><h1>Discover opportunities</h1><p>Explore funding leads and assess their fit with your startup.</p></div><button className="secondary-button" onClick={() => setNotice("Live opportunity discovery is planned for a later build stage.")}><Filter size={16}/> Filters</button></div>
            <div className="search-box"><Search size={18}/><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search by programme, sector, country or funding type..." /></div>
            <div className="demo-warning"><Activity size={17}/><div><b>Illustrative records only</b><p>These examples are not real funding calls. No deadlines, amounts or eligibility claims have been verified.</p></div></div>
            <div className="opportunity-list">{filtered.map((item) => <article className="opportunity-card" key={item.id}>
              <div className="opp-top"><div className="opp-icon"><Globe2 size={20}/></div><div className="opp-title"><h3>{item.name}</h3><p>{item.provider} · {item.geography}</p></div><button className={`save-button ${saved.includes(item.id) ? "saved" : ""}`} onClick={() => toggleSaved(item.id)} aria-label="Save opportunity"><Bookmark size={18}/></button></div>
              <div className="tag-row">{item.sectors.map(s => <span className="tag" key={s}>{s}</span>)}<span className="tag muted-tag">{item.type}</span><span className="tag muted-tag">{item.stage}</span></div>
              <div className="opp-meta"><div><small>FUNDING</small><b>{item.amount}</b></div><div><small>DEADLINE</small><b>{item.deadline}</b></div><div><small>INDICATIVE FIT</small><b className="fit-score">{item.score}%</b></div><span className="demo-label">DEMO</span></div>
            </article>)}
            {filtered.length === 0 && <div className="empty-state"><Search size={26}/><b>No matching examples</b><p>Try another search term.</p></div>}</div>
          </section>}

          {tab === "My startup" && <section>
            <div className="page-heading"><div><div className="eyebrow">STARTUP PROFILE</div><h1>Tell us about your startup</h1><p>Your profile helps assess eligibility and match relevant opportunities.</p></div><div className="profile-progress"><span>PROFILE SETUP</span><b>Draft</b></div></div>
            <div className="form-card"><div className="form-section-title"><div className="section-icon"><BriefcaseBusiness size={19}/></div><div><h3>Organisation details</h3><p>Start with the basics. You can complete the rest later.</p></div></div>
              <label>Startup or organisation name<input value={profileName} onChange={(e) => setProfileName(e.target.value)} placeholder="Enter registered or trading name"/></label>
              <div className="form-grid"><label>Country<select value={country} onChange={(e) => setCountry(e.target.value)}><option>Kenya</option><option>Uganda</option><option>Tanzania</option><option>Rwanda</option><option>Nigeria</option><option>South Africa</option><option>Other</option></select></label>
              <label>Primary sector<select value={sector} onChange={(e) => setSector(e.target.value)}><option>Agriculture & food systems</option><option>Climate & environment</option><option>Technology</option><option>Health</option><option>Education</option><option>Manufacturing</option><option>Creative industries</option><option>Other</option></select></label>
              <label>Business stage<select value={stage} onChange={(e) => setStage(e.target.value)}><option>Idea / pre-seed</option><option>Early stage</option><option>Growth</option><option>Established</option></select></label>
              <label>Legal structure<select defaultValue="Not yet selected"><option>Not yet selected</option><option>Registered company</option><option>Non-profit / NGO</option><option>Cooperative</option><option>Sole proprietor</option><option>Other</option></select></label></div>
              <div className="form-actions"><span>Profile is stored locally in this preview only.</span><button className="primary-button" onClick={() => setNotice(profileName.trim() ? `Preview profile prepared for ${profileName}. It has not been saved to a server.` : "Enter a startup name to prepare the preview profile.")}>Save draft <ArrowUpRight size={16}/></button></div>
            </div>
            <div className="privacy-note"><ShieldCheck size={18}/><div><b>Your information should stay yours.</b><p>Secure accounts, private file storage and startup-by-startup data isolation will be implemented before real user onboarding.</p></div></div>
          </section>}

          {tab === "Applications" && <section>
            <div className="page-heading"><div><div className="eyebrow">APPLICATION PIPELINE</div><h1>Track your applications</h1><p>Keep funding applications, deadlines and follow-ups organised.</p></div><button className="primary-button" onClick={() => setNotice("Application creation will be enabled after verified opportunities and startup profiles are connected.")}><Plus size={17}/> New application</button></div>
            <div className="pipeline-stats"><div><small>IN PREPARATION</small><b>0</b></div><div><small>AWAITING APPROVAL</small><b>0</b></div><div><small>SUBMITTED</small><b>0</b></div><div><small>FOLLOW-UPS DUE</small><b>0</b></div></div>
            <div className="empty-state large-empty"><div className="empty-icon"><FileText size={25}/></div><h3>Your application pipeline starts here</h3><p>Once a real opportunity is verified and matched, you can prepare a draft and track it through review and submission.</p><button className="secondary-button" onClick={() => setTab("Discover funding")}>Explore funding opportunities <ArrowUpRight size={16}/></button></div>
            <div className="approval-note"><ShieldCheck size={19}/><div><b>Founder approval is mandatory</b><p>GrantPilot will never submit an application externally without explicit approval from the authorised founder.</p></div></div>
          </section>}
          <footer>GRANTPILOT AI <span>·</span> BUILDING FUNDING ACCESS, ONE STARTUP AT A TIME <span className="footer-right">Independent development workspace</span></footer>
        </div>
      </main>
      {mobileNav && <button className="scrim" onClick={() => setMobileNav(false)} aria-label="Close navigation"/>}
    </div>
  );
}

function Overview({ setTab, savedCount }: { setTab: (tab: Tab) => void; savedCount: number }) {
  return <section>
    <div className="welcome-row"><div><div className="eyebrow">YOUR FUNDING COMMAND CENTRE</div><h1>Good to have you here.</h1><p>One workspace to discover funding, prepare stronger applications and stay on top of every opportunity.</p></div><div className="welcome-art"><div className="orbit orbit-one"/><div className="orbit orbit-two"/><div className="art-core"><Sparkles size={29}/></div><div className="art-dot dot-one"/><div className="art-dot dot-two"/></div></div>
    <div className="stats-grid"><div className="stat-card"><div className="stat-icon green"><Compass size={18}/></div><small>OPPORTUNITIES FOUND</small><strong>—</strong><span>Live discovery not connected</span></div><div className="stat-card"><div className="stat-icon blue"><Target size={18}/></div><small>STRONG MATCHES</small><strong>—</strong><span>Awaiting verified profile</span></div><div className="stat-card"><div className="stat-icon amber"><FileText size={18}/></div><small>ACTIVE APPLICATIONS</small><strong>0</strong><span>No applications yet</span></div><div className="stat-card"><div className="stat-icon violet"><Bookmark size={18}/></div><small>SAVED OPPORTUNITIES</small><strong>{savedCount}</strong><span>In this preview session</span></div></div>
    <div className="section-heading"><div><h2>Start building your funding pipeline</h2><p>Complete these steps to get the most from GrantPilot.</p></div><span className="step-count">0 OF 3 COMPLETE</span></div>
    <div className="steps-grid"><button className="step-card" onClick={() => setTab("My startup")}><div className="step-number">01</div><div className="step-icon"><Users size={19}/></div><h3>Build your startup profile</h3><p>Tell us about your organisation, mission, stage and funding needs.</p><span>Set up profile <ArrowUpRight size={15}/></span></button><button className="step-card" onClick={() => setTab("Discover funding")}><div className="step-number">02</div><div className="step-icon"><Globe2 size={19}/></div><h3>Explore funding opportunities</h3><p>Find relevant grants, prizes and other funding calls around the world.</p><span>Discover funding <ArrowUpRight size={15}/></span></button><button className="step-card" onClick={() => setTab("Applications")}><div className="step-number">03</div><div className="step-icon"><FileText size={19}/></div><h3>Prepare your first application</h3><p>Turn verified startup information into a structured proposal draft.</p><span>View applications <ArrowUpRight size={15}/></span></button></div>
    <div className="bottom-grid"><div className="wide-panel"><div className="panel-heading"><div><h3>How GrantPilot works</h3><p>A guided workflow with people in control.</p></div><Sparkles size={19}/></div><div className="workflow"><div><span>1</span><b>Discover</b><small>Find relevant calls</small></div><i/><div><span>2</span><b>Assess</b><small>Check eligibility</small></div><i/><div><span>3</span><b>Prepare</b><small>Draft your proposal</small></div><i/><div><span>4</span><b>Approve</b><small>Founder reviews</small></div></div></div><div className="trust-panel"><div className="trust-icon"><ShieldCheck size={20}/></div><h3>Human-led submissions</h3><p>AI can research and prepare. You remain in control of every external submission.</p></div></div>
  </section>;
}

export default App;

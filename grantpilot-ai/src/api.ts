/** GrantPilot API client — isolated backend (default :8001). */

const API_BASE = import.meta.env.VITE_GRANTPILOT_API_URL || "http://localhost:8001";

export type TokenResponse = {
  access_token: string;
  token_type: string;
  organisation_id: string;
  user_id: string;
};

export type Opportunity = {
  id: string;
  title: string;
  funder: string | null;
  source_url: string | null;
  opportunity_type: string;
  deadline: string | null;
  summary: string | null;
  verification_status: string;
};

export type MatchItem = {
  opportunity_id: string;
  score: number;
  band: string;
  reasons: { code: string; detail: string; weight: number }[];
  gaps: string[];
  title: string | null;
  funder: string | null;
  verification_status: string | null;
  opportunity_type: string | null;
  source_url: string | null;
};

export type EligibilityResult = {
  opportunity_id: string;
  instrument_type: string;
  overall_status: string;
  score: number;
  criteria: {
    id: string;
    label: string;
    status: string;
    profile_citation?: string | null;
    opportunity_citation?: string | null;
    note?: string | null;
  }[];
  warnings: string[];
  match_score?: number | null;
  match_band?: string | null;
  match_gaps?: string[];
};

export type ApplicationRecord = {
  id: string;
  organisation_id: string;
  opportunity_id: string;
  status: string;
  eligibility_json: string | null;
  draft_json: string | null;
  quality_json: string | null;
};

export type SavedOpportunity = {
  id: string;
  organisation_id: string;
  opportunity_id: string;
  status: string;
  notes: string | null;
  opportunity?: Opportunity | null;
};

export type StartupProfile = {
  id: string;
  organisation_id: string;
  company_name: string;
  country: string | null;
  sector: string | null;
  stage: string | null;
  summary: string | null;
};

export type DocumentMeta = {
  id: string;
  organisation_id: string;
  filename: string;
  content_type: string | null;
  category: string;
  size_bytes: number;
  created_at?: string | null;
};

export type AdminSetting = {
  key: string;
  label: string;
  category: string;
  is_secret: boolean;
  configured: boolean;
  value: string | null;
};

export type VerificationItem = {
  id: string;
  title: string;
  funder: string | null;
  source_url: string | null;
  opportunity_type: string;
  summary: string | null;
  verification_status: string;
  evidence_json: string | null;
  last_checked_at: string | null;
};

export type NetworkSource = {
  slug: string;
  name: string;
  official_url: string;
  host: string;
  region: string;
  country_codes: string | null;
  categories: string | null;
};

export type ScanMetric = {
  id: string;
  mode: string;
  region: string | null;
  status: string;
  started_at: string | null;
  finished_at: string | null;
  sources_scanned: number;
  sources_ok: number;
  sources_failed: number;
  opportunities_created: number;
  opportunities_updated: number;
  opportunities_skipped: number;
};

function token(): string | null {
  return localStorage.getItem("grantpilot_token");
}

export function setToken(t: string) {
  localStorage.setItem("grantpilot_token", t);
}

export function clearToken() {
  localStorage.removeItem("grantpilot_token");
}

export function hasToken(): boolean {
  return Boolean(token());
}

async function request(path: string, options: RequestInit = {}) {
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string> | undefined),
  };
  if (!(options.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
  }
  const t = token();
  if (t) headers["Authorization"] = `Bearer ${t}`;

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail));
  }
  if (res.status === 204) return null;
  return res.json();
}

export const api = {
  baseUrl: API_BASE,
  health: () => request("/health"),
  register: (body: {
    email: string;
    password: string;
    organisation_name: string;
    full_name?: string;
  }) => request("/api/v1/auth/register", { method: "POST", body: JSON.stringify(body) }) as Promise<TokenResponse>,
  login: (email: string, password: string) =>
    request("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }) as Promise<TokenResponse>,
  getProfile: () => request("/api/v1/profile") as Promise<StartupProfile | null>,
  putProfile: (body: {
    company_name: string;
    country?: string | null;
    sector?: string | null;
    stage?: string | null;
    summary?: string | null;
  }) => request("/api/v1/profile", { method: "PUT", body: JSON.stringify(body) }) as Promise<StartupProfile>,
  listOpportunities: () => request("/api/v1/opportunities") as Promise<Opportunity[]>,
  listMatches: (minScore = 0) =>
    request(`/api/v1/matches?min_score=${minScore}`) as Promise<MatchItem[]>,
  runEligibility: (opportunity_id: string) =>
    request("/api/v1/agents/eligibility", {
      method: "POST",
      body: JSON.stringify({ opportunity_id }),
    }) as Promise<EligibilityResult>,
  listApplications: () => request("/api/v1/applications") as Promise<ApplicationRecord[]>,
  createApplication: (opportunity_id: string) =>
    request("/api/v1/applications", {
      method: "POST",
      body: JSON.stringify({ opportunity_id }),
    }) as Promise<ApplicationRecord>,
  runApplicationEligibility: (application_id: string) =>
    request(`/api/v1/applications/${application_id}/run-eligibility`, {
      method: "POST",
    }) as Promise<ApplicationRecord>,
  runApplicationDraft: (application_id: string) =>
    request(`/api/v1/applications/${application_id}/run-draft`, {
      method: "POST",
    }) as Promise<ApplicationRecord>,
  requestApplicationApproval: (application_id: string, action = "external_submit") =>
    request(`/api/v1/applications/${application_id}/request-approval`, {
      method: "POST",
      body: JSON.stringify({ action }),
    }) as Promise<{
      application_id: string;
      application_status: string;
      token: string;
      action: string;
      expires_at: string | null;
    }>,
  decideApplicationApproval: (tokenValue: string, decide: "approved" | "rejected") =>
    request("/api/v1/applications/approvals/decide", {
      method: "POST",
      body: JSON.stringify({ token: tokenValue, decide }),
    }) as Promise<{ token_status: string; application_id: string; application_status: string | null }>,
  externalSubmitApplication: (application_id: string, note?: string) =>
    request(`/api/v1/applications/${application_id}/external-submit`, {
      method: "POST",
      body: JSON.stringify({ note }),
    }) as Promise<{ status: string; application_id: string; detail: string }>,
  listSaved: () => request("/api/v1/saved-opportunities") as Promise<SavedOpportunity[]>,
  saveOpportunity: (opportunity_id: string, status = "saved", notes?: string) =>
    request("/api/v1/saved-opportunities", {
      method: "POST",
      body: JSON.stringify({ opportunity_id, status, notes }),
    }) as Promise<SavedOpportunity>,
  deleteSaved: (saved_id: string) =>
    request(`/api/v1/saved-opportunities/${saved_id}`, { method: "DELETE" }),
  listDocuments: () => request("/api/v1/documents") as Promise<DocumentMeta[]>,
  uploadDocument: (file: File, category = "other") => {
    const form = new FormData();
    form.append("file", file);
    form.append("category", category);
    return request("/api/v1/documents", { method: "POST", body: form }) as Promise<DocumentMeta>;
  },
  downloadUrl: (documentId: string) => `${API_BASE}/api/v1/documents/${documentId}/download`,
  adminSettings: () =>
    request("/api/v1/admin/settings") as Promise<{ settings: AdminSetting[]; catalog_size: number }>,
  putAdminSettings: (settings: { key: string; value: string | null }[]) =>
    request("/api/v1/admin/settings", {
      method: "PUT",
      body: JSON.stringify({ settings }),
    }) as Promise<{ updated: string[]; settings: AdminSetting[] }>,
  adminPaymentHealth: () => request("/api/v1/admin/payment-methods/health"),
  adminAllowlist: () => request("/api/v1/admin/discovery/allowlist") as Promise<{ sources: unknown[] }>,
  putAdminAllowlist: (sources: unknown[]) =>
    request("/api/v1/admin/discovery/allowlist", {
      method: "PUT",
      body: JSON.stringify({ sources }),
    }),
  discoverySources: () =>
    request("/api/v1/discovery/sources") as Promise<{ live_enabled: boolean; sources: NetworkSource[] }>,
  runDiscoveryFixtures: () => request("/api/v1/discovery/run", { method: "POST" }),
  runDiscoveryLive: (region = "all") =>
    request("/api/v1/discovery/run-live", {
      method: "POST",
      body: JSON.stringify({ region }),
    }),
  listScans: () => request("/api/v1/discovery/scans") as Promise<{ scans: ScanMetric[] }>,
  verificationQueue: (status = "unverified") =>
    request(`/api/v1/admin/verification/queue?status=${encodeURIComponent(status)}`) as Promise<{
      items: VerificationItem[];
      count: number;
    }>,
  decideVerification: (id: string, decision: "verified" | "rejected", notes?: string) =>
    request(`/api/v1/admin/verification/queue/${id}`, {
      method: "POST",
      body: JSON.stringify({ decision, notes }),
    }),
};

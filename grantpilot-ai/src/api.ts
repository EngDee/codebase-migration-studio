/** GrantPilot API client — cookie session + CSRF (no localStorage token). */

import { resolveApiBase } from "./resolveApiBase";

const API_BASE = resolveApiBase({
  explicit: import.meta.env.VITE_GRANTPILOT_API_URL,
  strict: import.meta.env.VITE_GRANTPILOT_STRICT_API,
  dev: import.meta.env.DEV,
});

/** CSRF synchronizer token kept in memory only — never localStorage/sessionStorage. */
let csrfToken: string | null = null;
let sessionKnown = false;

export type SessionResponse = {
  user_id: string;
  organisation_id: string;
  csrf_token: string;
  role?: string;
  token_type?: string;
};

export type OrgChoice = {
  organisation_id: string;
  name: string;
  role: string;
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
  submission_reference?: string | null;
  submission_notes?: string | null;
  submitted_at?: string | null;
};

export type ApplicationVersion = {
  id: string;
  organisation_id: string;
  application_id: string;
  version_number: number;
  status: string;
  package_hash: string;
  freeze_note?: string | null;
  created_by?: string | null;
  created_at?: string | null;
  frozen_at?: string | null;
};

export type ManifestVerifyResult = {
  version_id: string;
  version_number: number;
  stored_package_hash: string;
  recomputed_package_hash: string;
  matches: boolean;
  integrity_scope: string;
  budget_in_scope?: boolean;
};

export type ObjectVerifyResult = {
  version_id: string;
  integrity_scope: string;
  all_match: boolean;
  documents: {
    document_id: string;
    frozen_content_hash?: string;
    actual_content_hash?: string;
    filename?: string;
    status: string;
    matches: boolean;
  }[];
};

export type DocumentFact = {
  id: string;
  organisation_id: string;
  document_id: string;
  fact_key: string;
  fact_value: string;
  page_ref: string | null;
  excerpt: string | null;
  confidence: number;
  status: string;
  confirmed_by: string | null;
  confirmed_at: string | null;
  extractor_version: string;
};

export type ApprovalPreview = {
  application_id: string;
  status: string;
  opportunity?: {
    id: string;
    title: string | null;
    funder: string | null;
    verification_status: string | null;
    last_checked_at: string | null;
    source_url: string | null;
    application_url?: string | null;
  };
  eligibility?: unknown;
  draft?: {
    title?: string;
    mode?: string;
    sections?: { heading: string; body: string; gaps?: string[]; evidence?: unknown[] }[];
    gaps_summary?: string[];
  } | null;
  quality?: unknown;
  documents?: { id: string; filename: string; category: string; content_hash?: string | null }[];
  frozen?: {
    application_version_id: string;
    version_number: number;
    package_hash: string;
    opportunity?: unknown;
    eligibility?: unknown;
    draft?: unknown;
    quality?: unknown;
    documents?: unknown[];
    facts?: unknown[];
  } | null;
  versions?: {
    id: string;
    version_number: number;
    package_hash: string;
    frozen_at: string | null;
  }[];
  warnings: string[];
  pending_approvals: {
    token: string;
    action: string;
    expires_at: string | null;
    application_version_id?: string | null;
    package_hash?: string | null;
  }[];
  action_being_approved: string;
  mutable_status_note?: string | null;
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
  content_hash?: string | null;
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

export function setSession(csrf: string) {
  csrfToken = csrf;
  sessionKnown = true;
}

export function clearSession() {
  csrfToken = null;
  sessionKnown = false;
}

export function hasSession(): boolean {
  return sessionKnown;
}

export function getCsrfToken(): string | null {
  return csrfToken;
}

/** @deprecated removed — no localStorage token */
export function clearToken() {
  clearSession();
}

/** @deprecated */
export function hasToken(): boolean {
  return hasSession();
}

/** @deprecated */
export function setToken(_t: string) {
  /* no-op: sessions use HttpOnly cookies */
}

async function request(path: string, options: RequestInit = {}) {
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string> | undefined),
  };
  if (!(options.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
  }
  const method = (options.method || "GET").toUpperCase();
  if (csrfToken && !["GET", "HEAD", "OPTIONS"].includes(method)) {
    headers["X-CSRF-Token"] = csrfToken;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    credentials: "include",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    const detail = typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail);
    if (res.status === 401) {
      clearSession();
    }
    throw new Error(detail);
  }
  if (res.status === 204) return null;
  return res.json();
}

export const api = {
  baseUrl: API_BASE,
  health: () => request("/health"),
  register: async (body: {
    email: string;
    password: string;
    organisation_name: string;
    full_name?: string;
  }) => {
    const res = (await request("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify(body),
    })) as SessionResponse;
    if (res.csrf_token) setSession(res.csrf_token);
    return res;
  },
  login: async (email: string, password: string, organisation_id?: string) => {
    const res = await request("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password, organisation_id }),
    });
    if (res && typeof res === "object" && "csrf_token" in res && (res as SessionResponse).csrf_token) {
      setSession((res as SessionResponse).csrf_token);
    }
    return res as SessionResponse | { status: string; organisations: OrgChoice[] };
  },
  logout: async () => {
    try {
      await request("/api/v1/auth/logout", { method: "POST" });
    } finally {
      clearSession();
    }
  },
  me: () => request("/api/v1/auth/me") as Promise<SessionResponse>,
  csrf: async () => {
    const res = (await request("/api/v1/auth/csrf", { method: "POST" })) as { csrf_token: string };
    if (res.csrf_token) setSession(res.csrf_token);
    return res;
  },
  switchOrganisation: async (organisation_id: string) => {
    const res = (await request("/api/v1/auth/switch-organisation", {
      method: "POST",
      body: JSON.stringify({ organisation_id }),
    })) as SessionResponse;
    if (res.csrf_token) setSession(res.csrf_token);
    return res;
  },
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
  saveApplicationDraft: (
    application_id: string,
    body: {
      title?: string;
      sections: { heading: string; body: string; sources_used?: string[]; gaps?: string[] }[];
    },
  ) =>
    request(`/api/v1/applications/${application_id}/draft`, {
      method: "PUT",
      body: JSON.stringify(body),
    }) as Promise<ApplicationRecord>,

  /** R3: list documents associated with an application. */
  listApplicationDocuments: (application_id: string) =>
    request(`/api/v1/applications/${application_id}/documents`) as Promise<DocumentMeta[]>,

  /** R3: replace application evidence associations (transactional). */
  setApplicationDocuments: (application_id: string, document_ids: string[]) =>
    request(`/api/v1/applications/${application_id}/documents`, {
      method: "PUT",
      body: JSON.stringify({ document_ids }),
    }) as Promise<DocumentMeta[]>,

  /** Stage 2A: freeze complete saved association set (no document_ids). */
  freezeApplicationVersion: (
    application_id: string,
    body?: { freeze_note?: string; declarations?: Record<string, unknown> },
  ) =>
    request(`/api/v1/applications/${application_id}/versions`, {
      method: "POST",
      body: JSON.stringify(body || {}),
    }) as Promise<ApplicationVersion>,

  listApplicationVersions: (application_id: string) =>
    request(`/api/v1/applications/${application_id}/versions`) as Promise<ApplicationVersion[]>,

  verifyApplicationVersionHash: (application_id: string, version_id: string) =>
    request(`/api/v1/applications/${application_id}/versions/${version_id}/verify-hash`, {
      method: "POST",
    }) as Promise<ManifestVerifyResult>,

  verifyApplicationVersionObjects: (application_id: string, version_id: string) =>
    request(`/api/v1/applications/${application_id}/versions/${version_id}/verify-objects`, {
      method: "POST",
    }) as Promise<ObjectVerifyResult>,

  approvalPreview: (application_id: string) =>
    request(`/api/v1/applications/${application_id}/approval-preview`) as Promise<ApprovalPreview>,

  requestApplicationApproval: (
    application_id: string,
    body: {
      action?: string;
      application_version_id: string;
      package_hash: string;
      to_email?: string;
      subject?: string;
      body?: string;
      reply_to?: string;
    },
  ) =>
    request(`/api/v1/applications/${application_id}/request-approval`, {
      method: "POST",
      body: JSON.stringify({
        action: body.action || "external_submit",
        application_version_id: body.application_version_id,
        package_hash: body.package_hash,
        to_email: body.to_email,
        subject: body.subject,
        body: body.body,
        reply_to: body.reply_to,
      }),
    }) as Promise<{
      application_id: string;
      application_status: string;
      token: string;
      action: string;
      application_version_id: string;
      package_hash: string;
      expires_at: string | null;
      founder_notification?: { status: string; detail?: string; channel?: string };
    }>,

  decideApplicationApproval: (tokenValue: string, decide: "approved" | "rejected") =>
    request("/api/v1/applications/approvals/decide", {
      method: "POST",
      body: JSON.stringify({ token: tokenValue, decide }),
    }) as Promise<{
      token_status: string;
      application_id: string;
      application_status: string | null;
      application_version_id?: string | null;
      package_hash?: string | null;
    }>,

  externalSubmitApplication: (
    application_id: string,
    body: {
      application_version_id: string;
      package_hash: string;
      note?: string;
      submission_reference?: string;
    },
  ) =>
    request(`/api/v1/applications/${application_id}/external-submit`, {
      method: "POST",
      body: JSON.stringify({
        application_version_id: body.application_version_id,
        package_hash: body.package_hash,
        note: body.note,
        submission_reference: body.submission_reference,
      }),
    }) as Promise<{
      status: string;
      application_id: string;
      detail: string;
      submission_reference?: string | null;
      application_version_id?: string | null;
      package_hash?: string | null;
      approval_token_status?: string;
    }>,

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
  extractDocumentFacts: (documentId: string) =>
    request(`/api/v1/documents/${documentId}/extract`, { method: "POST" }) as Promise<DocumentFact[]>,
  listDocumentFacts: (documentId: string) =>
    request(`/api/v1/documents/${documentId}/facts`) as Promise<DocumentFact[]>,
  confirmDocumentFact: (factId: string, status: "confirmed" | "rejected") =>
    request(`/api/v1/documents/facts/${factId}/confirm`, {
      method: "POST",
      body: JSON.stringify({ status }),
    }) as Promise<DocumentFact>,
  listConfirmedFacts: () =>
    request("/api/v1/documents/facts/confirmed") as Promise<DocumentFact[]>,
  seedE2eOpportunity: () =>
    request("/api/v1/dev/seed-e2e-opportunity", { method: "POST" }) as Promise<{
      id: string;
      title: string;
      verification_status: string;
    }>,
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
  getDiscoveryJob: (jobId: string) => request(`/api/v1/discovery/jobs/${jobId}`),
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

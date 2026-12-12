/** GrantPilot API client — talks to isolated backend on :8001 by default. */

const API_BASE = import.meta.env.VITE_GRANTPILOT_API_URL || "http://localhost:8001";

function token(): string | null {
  return localStorage.getItem("grantpilot_token");
}

export function setToken(t: string) {
  localStorage.setItem("grantpilot_token", t);
}

export function clearToken() {
  localStorage.removeItem("grantpilot_token");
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
  health: () => request("/health"),
  register: (body: {
    email: string;
    password: string;
    organisation_name: string;
    full_name?: string;
  }) => request("/api/v1/auth/register", { method: "POST", body: JSON.stringify(body) }),
  login: (email: string, password: string) =>
    request("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  getProfile: () => request("/api/v1/profile"),
  putProfile: (body: Record<string, unknown>) =>
    request("/api/v1/profile", { method: "PUT", body: JSON.stringify(body) }),
  listOpportunities: () => request("/api/v1/opportunities"),
  listSaved: () => request("/api/v1/saved-opportunities"),
  saveOpportunity: (opportunity_id: string, status = "saved", notes?: string) =>
    request("/api/v1/saved-opportunities", {
      method: "POST",
      body: JSON.stringify({ opportunity_id, status, notes }),
    }),
  listDocuments: () => request("/api/v1/documents"),
  uploadDocument: (file: File, category = "other") => {
    const form = new FormData();
    form.append("file", file);
    form.append("category", category);
    return request("/api/v1/documents", { method: "POST", body: form });
  },
};

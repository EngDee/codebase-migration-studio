/**
 * Canonical browser API base URL.
 *
 * Contract:
 * - Variable: VITE_GRANTPILOT_API_URL (absolute http(s) URL, no trailing slash).
 * - CI and Playwright must set it to the process that actually serves /health.
 *   Current CI uvicorn listens on http://127.0.0.1:8000.
 * - Local `npm run dev` without the variable uses the documented docker-compose
 *   default http://127.0.0.1:8001.
 * - Strict mode (VITE_GRANTPILOT_STRICT_API=1) and production builds refuse to guess.
 */

export const LOCAL_DEV_API_DEFAULT = "http://127.0.0.1:8001";

export type ApiBaseEnv = {
  explicit?: string | null;
  strict?: string | null;
  dev?: boolean;
};

export function resolveApiBase(env: ApiBaseEnv): string {
  const explicit = (env.explicit || "").trim().replace(/\/$/, "");
  if (explicit) {
    if (!/^https?:\/\//i.test(explicit)) {
      throw new Error(
        "VITE_GRANTPILOT_API_URL must be an absolute http(s) URL " +
          `(got ${JSON.stringify(explicit)}).`,
      );
    }
    return explicit;
  }
  if (env.strict === "1" || env.dev === false) {
    throw new Error(
      "VITE_GRANTPILOT_API_URL is required. Refusing to guess a port. " +
        "CI sets http://127.0.0.1:8000. Local docker-compose default is " +
        `${LOCAL_DEV_API_DEFAULT}.`,
    );
  }
  return LOCAL_DEV_API_DEFAULT;
}

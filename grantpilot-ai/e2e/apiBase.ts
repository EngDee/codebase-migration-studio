/** Node-side API base for Playwright. Same contract as src/resolveApiBase.ts. */

export function e2eApiBase(): string {
  const explicit = (process.env.VITE_GRANTPILOT_API_URL || process.env.GRANTPILOT_API_URL || "")
    .trim()
    .replace(/\/$/, "");
  if (explicit) return explicit;
  if (process.env.CI === "true" || process.env.VITE_GRANTPILOT_STRICT_API === "1") {
    throw new Error(
      "VITE_GRANTPILOT_API_URL is required in CI. Expected the API under test (http://127.0.0.1:8000).",
    );
  }
  return "http://127.0.0.1:8001";
}

/**
 * Dedicated browser-context security checks.
 *
 * Distinguishes HTTP localhost test limitations from production HTTPS cookie behaviour.
 * Production Secure / __Host- attributes are asserted via backend unit tests under
 * GRANTPILOT_ENV=production — not claimed as browser-proven on plain HTTP CI.
 */
import { test, expect } from "@playwright/test";

const API = (process.env.VITE_GRANTPILOT_API_URL || process.env.GRANTPILOT_API_URL || "http://127.0.0.1:8001").replace(
  /\/$/,
  "",
);
const PAGE_ORIGIN = (process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:5173").replace(/\/$/, "");

async function registerViaUi(page: import("@playwright/test").Page) {
  const email = `sec-${Date.now()}@example.com`;
  const password = "password12345";
  await page.goto("/");
  await expect(page.getByTestId("auth-screen")).toBeVisible();
  await page.getByTestId("toggle-auth-mode").click();
  await page.getByTestId("auth-email").fill(email);
  await page.getByTestId("auth-password").fill(password);
  await page.getByTestId("auth-org").fill("Sec Org");
  const registerWait = page.waitForResponse(
    (r) => r.url().includes("/api/v1/auth/register") && r.request().method() === "POST",
  );
  await page.getByTestId("auth-submit").click();
  const regRes = await registerWait;
  expect(regRes.status()).toBe(200);
  const regJson = (await regRes.json()) as { csrf_token: string };
  await expect(page.getByTestId("dashboard-overview")).toBeVisible({ timeout: 30_000 });
  return regJson;
}

test.describe("Browser security", () => {
  test("no authentication secrets in localStorage or sessionStorage", async ({ page }) => {
    await registerViaUi(page);
    const probe = await page.evaluate(() => ({
      ls: { ...localStorage },
      ss: { ...sessionStorage },
    }));
    const blob = JSON.stringify(probe);
    expect(blob).not.toMatch(/grantpilot_token|access_token|csrf_token|eyJ[A-Za-z0-9_-]+\./);
  });

  test("session cookie is HttpOnly after register", async ({ page }) => {
    await registerViaUi(page);
    const cookies = await page.context().cookies();
    const session = cookies.find(
      (c) => c.name === "grantpilot_session" || c.name === "__Host-grantpilot_session",
    );
    expect(session).toBeTruthy();
    expect(session!.httpOnly).toBe(true);
    expect((session!.sameSite || "").toLowerCase()).toMatch(/lax/);
    test.info().annotations.push({
      type: "note",
      description:
        "HTTP localhost: Secure/__Host- production attributes are unit-tested under GRANTPILOT_ENV=production, not browser-proven on this HTTP CI origin.",
    });
  });

  test("missing CSRF on unsafe browser request is rejected", async ({ page }) => {
    await registerViaUi(page);
    const status = await page.evaluate(async ({ apiBase }) => {
      const res = await fetch(`${apiBase}/api/v1/profile`, {
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ company_name: "No CSRF" }),
      });
      return res.status;
    }, { apiBase: API });
    expect(status).toBe(403);
  });

  test("invalid CSRF on unsafe browser request is rejected", async ({ page }) => {
    await registerViaUi(page);
    const status = await page.evaluate(async ({ apiBase }) => {
      const res = await fetch(`${apiBase}/api/v1/profile`, {
        method: "PUT",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": "invalid-token-value",
        },
        body: JSON.stringify({ company_name: "Bad CSRF" }),
      });
      return res.status;
    }, { apiBase: API });
    expect(status).toBe(403);
  });

  test("untrusted Origin on unsafe request is rejected", async ({ page }) => {
    const reg = await registerViaUi(page);
    const res = await page.request.put(`${API}/api/v1/profile`, {
      headers: {
        "X-CSRF-Token": reg.csrf_token,
        Origin: "https://evil.example",
        "Content-Type": "application/json",
      },
      data: { company_name: "Evil" },
    });
    expect(res.status()).toBe(403);
  });

  test("missing Origin on unsafe request is rejected", async ({ page }) => {
    const reg = await registerViaUi(page);
    const res = await page.request.put(`${API}/api/v1/profile`, {
      headers: {
        "X-CSRF-Token": reg.csrf_token,
        "Content-Type": "application/json",
      },
      data: { company_name: "No Origin" },
    });
    expect(res.status()).toBe(403);
  });

  test("trusted Origin + valid CSRF succeeds", async ({ page }) => {
    const reg = await registerViaUi(page);
    const res = await page.request.put(`${API}/api/v1/profile`, {
      headers: {
        "X-CSRF-Token": reg.csrf_token,
        Origin: PAGE_ORIGIN,
        "Content-Type": "application/json",
      },
      data: { company_name: "Trusted Origin Co", country: "Kenya" },
    });
    expect(res.status()).toBe(200);
  });

  test("POST CSRF rotation invalidates prior token", async ({ page }) => {
    const reg = await registerViaUi(page);
    const rotated = await page.request.post(`${API}/api/v1/auth/csrf`, {
      headers: { Origin: PAGE_ORIGIN },
    });
    expect(rotated.status()).toBe(200);
    expect((rotated.headers()["cache-control"] || "").toLowerCase()).toContain("no-store");
    const newTok = (await rotated.json()).csrf_token as string;
    expect(newTok).toBeTruthy();
    expect(newTok).not.toBe(reg.csrf_token);

    const stale = await page.request.put(`${API}/api/v1/profile`, {
      headers: {
        "X-CSRF-Token": reg.csrf_token,
        Origin: PAGE_ORIGIN,
        "Content-Type": "application/json",
      },
      data: { company_name: "Stale" },
    });
    expect(stale.status()).toBe(403);

    const ok = await page.request.put(`${API}/api/v1/profile`, {
      headers: {
        "X-CSRF-Token": newTok,
        Origin: PAGE_ORIGIN,
        "Content-Type": "application/json",
      },
      data: { company_name: "Rotated Ok" },
    });
    expect(ok.status()).toBe(200);
  });

  test("GET /auth/csrf returns 405 and does not rotate", async ({ page }) => {
    const reg = await registerViaUi(page);
    const getRes = await page.request.get(`${API}/api/v1/auth/csrf`);
    expect(getRes.status()).toBe(405);

    const stillValid = await page.request.put(`${API}/api/v1/profile`, {
      headers: {
        "X-CSRF-Token": reg.csrf_token,
        Origin: PAGE_ORIGIN,
        "Content-Type": "application/json",
      },
      data: { company_name: "GET did not rotate" },
    });
    expect(stillValid.status()).toBe(200);
  });

  test("logout revokes session; reuse fails", async ({ page }) => {
    const reg = await registerViaUi(page);
    await page.getByRole("button", { name: /Sign out/i }).click();
    await expect(page.getByTestId("auth-screen")).toBeVisible({ timeout: 15_000 });

    const profileStatus = await page.evaluate(async ({ apiBase }) => {
      const res = await fetch(`${apiBase}/api/v1/profile`, { credentials: "include" });
      return res.status;
    }, { apiBase: API });
    expect(profileStatus).toBe(401);

    const mutate = await page.request.put(`${API}/api/v1/profile`, {
      headers: {
        "X-CSRF-Token": reg.csrf_token,
        Origin: PAGE_ORIGIN,
        "Content-Type": "application/json",
      },
      data: { company_name: "After logout" },
    });
    expect(mutate.status()).toBe(401);
  });

  test("security headers present on health response", async ({ page }) => {
    const res = await page.request.get(`${API}/health`);
    expect(res.ok()).toBeTruthy();
    const headers = res.headers();
    expect(headers["x-content-type-options"]).toBe("nosniff");
    expect(headers["x-frame-options"]?.toLowerCase()).toBe("deny");
    expect(headers["content-security-policy"]).toBeTruthy();
    expect(headers["referrer-policy"]).toBeTruthy();
  });
});

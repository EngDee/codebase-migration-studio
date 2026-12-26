import { test, expect, type Page, type Response } from "@playwright/test";
import path from "path";
import { fileURLToPath } from "url";
import fs from "fs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const API = (process.env.VITE_GRANTPILOT_API_URL || process.env.GRANTPILOT_API_URL || "http://127.0.0.1:8001").replace(
  /\/$/,
  "",
);

type ApiNote = { method: string; url: string; status: number };

function redact(url: string): string {
  return url.replace(/Bearer\s+\S+/gi, "Bearer [REDACTED]");
}

async function attachDiagnostics(page: Page, notes: ApiNote[], consoleLines: string[]) {
  const bodyText = await page.locator("body").innerText().catch(() => "");
  const summary = [
    `url=${page.url()}`,
    `api_calls=${notes.map((n) => `${n.method} ${n.status} ${redact(n.url)}`).join(" | ")}`,
    `console=${consoleLines.slice(-20).join(" || ")}`,
    `visible_excerpt=${bodyText.slice(0, 800).replace(/\s+/g, " ")}`,
  ].join("\n");
  await test.info().attach("diagnostics.txt", {
    body: summary,
    contentType: "text/plain",
  });
}

test.describe("Founder journey", () => {
  test("full controlled application journey", async ({ page }) => {
    const apiNotes: ApiNote[] = [];
    const consoleLines: string[] = [];

    page.on("console", (msg) => {
      const t = msg.type();
      if (t === "error" || t === "warning") {
        consoleLines.push(`${t}: ${msg.text().slice(0, 300)}`);
      }
    });
    page.on("pageerror", (err) => {
      consoleLines.push(`pageerror: ${err.message.slice(0, 300)}`);
    });
    page.on("response", (res: Response) => {
      const url = res.url();
      if (url.includes("/api/") || url.includes("/health")) {
        apiNotes.push({ method: res.request().method(), url: redact(url), status: res.status() });
      }
    });

    const health = await fetch(`${API}/health`);
    expect(health.ok, `API health failed at ${API}`).toBeTruthy();

    const email = `founder-${Date.now()}@example.com`;
    const password = "password12345";

    await page.goto("/");
    await expect(page.getByTestId("auth-screen")).toBeVisible();

    await page.getByTestId("toggle-auth-mode").click();
    await page.getByTestId("auth-email").fill(email);
    await page.getByTestId("auth-password").fill(password);
    await page.getByTestId("auth-org").fill("E2E Founder Org");

    const registerWait = page.waitForResponse(
      (r) => r.url().includes("/api/v1/auth/register") && r.request().method() === "POST",
      { timeout: 30_000 },
    );
    await page.getByTestId("auth-submit").click();
    const regRes = await registerWait;
    const regBodyText = await regRes.text().catch(() => "");
    expect(regRes.status(), `register status body=${regBodyText}`).toBe(200);
    const regJson = JSON.parse(regBodyText) as { csrf_token?: string; access_token?: string };
    expect(regJson.access_token, "must not return browser access_token").toBeFalsy();
    expect(regJson.csrf_token, "csrf_token required").toBeTruthy();

    // Session cookie must be present in the browser context (HttpOnly).
    const cookies = await page.context().cookies();
    const sessionCookie = cookies.find(
      (c) => c.name === "grantpilot_session" || c.name === "__Host-grantpilot_session",
    );
    expect(sessionCookie, "session cookie missing after register").toBeTruthy();
    expect(sessionCookie!.httpOnly).toBe(true);

    // No auth secrets in web storage
    const storageProbe = await page.evaluate(() => ({
      ls: { ...localStorage },
      ss: { ...sessionStorage },
    }));
    expect(JSON.stringify(storageProbe)).not.toMatch(/grantpilot_token|access_token|eyJ/);

    await expect(page.getByTestId("dashboard-overview")).toBeVisible({ timeout: 30_000 });
    await expect(page.getByText("Good to have you here")).toBeVisible();

    await page.getByRole("button", { name: "My startup" }).click();
    await expect(page.getByTestId("my-startup")).toBeVisible();
    await page.getByTestId("profile-name").fill("E2E Climate Coop");
    await page.getByTestId("profile-summary").fill("Community climate adaptation cooperative in Kenya.");
    await page.getByTestId("save-profile").click();
    await expect(page.getByText(/Profile saved/i)).toBeVisible({ timeout: 15_000 });

    const fixture = path.join(__dirname, "fixtures", "company-profile.txt");
    expect(fs.existsSync(fixture)).toBeTruthy();
    await page.getByTestId("document-upload").setInputFiles(fixture);
    await expect(page.getByTestId("documents-panel")).toBeVisible();
    await page.getByTestId("extract-facts").click();
    await expect(page.getByTestId("pending-facts")).toBeVisible({ timeout: 20_000 });
    await expect(page.getByText(/registration_number/i).first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/PVT-E2E-2026/i).first()).toBeVisible();

    const confirmBtn = page.getByTestId("confirm-fact-registration_number");
    await expect(confirmBtn).toBeVisible();
    await confirmBtn.click();
    await expect(page.getByText(/confirmed/i).first()).toBeVisible({ timeout: 15_000 });

    // Seed through the *browser* fetch context so the same HttpOnly cookie and the
    // SPA-aligned CSRF token (from register — never rotated via page.request GET /csrf)
    // are used. Calling GET /auth/csrf via page.request would replace the server hash
    // without updating the SPA in-memory token and desync subsequent SPA mutations.
    const seedResult = await page.evaluate(
      async ({ apiBase, csrf }) => {
        const res = await fetch(`${apiBase}/api/v1/dev/seed-e2e-opportunity`, {
          method: "POST",
          credentials: "include",
          headers: {
            "Content-Type": "application/json",
            "X-CSRF-Token": csrf,
          },
        });
        const text = await res.text();
        return { status: res.status, text };
      },
      { apiBase: API, csrf: regJson.csrf_token! },
    );
    expect(seedResult.status, seedResult.text).toBe(200);

    // Prove stale/invalid CSRF is rejected while the SPA token remains valid.
    const staleCsrf = await page.evaluate(
      async ({ apiBase }) => {
        const res = await fetch(`${apiBase}/api/v1/dev/seed-e2e-opportunity`, {
          method: "POST",
          credentials: "include",
          headers: {
            "Content-Type": "application/json",
            "X-CSRF-Token": "definitely-not-the-session-csrf",
          },
        });
        return res.status;
      },
      { apiBase: API },
    );
    expect(staleCsrf).toBe(403);

    await page.getByRole("button", { name: "Applications" }).click();
    await expect(page.getByTestId("application-pipeline")).toBeVisible();
    await page.getByRole("button", { name: /Refresh/i }).first().click();

    await page.getByTestId("select-opportunity").selectOption({ value: "e2e-verified-climate-grant" });
    await page.getByTestId("create-application").click();

    await expect(page.getByTestId("run-eligibility")).toBeVisible({ timeout: 20_000 });
    await page.getByTestId("run-eligibility").click();
    await expect(page.getByTestId("eligibility-panel")).toBeVisible({ timeout: 20_000 });

    // Stage 2A R3: draft/freeze require application-scoped evidence associations.
    // Org upload alone is insufficient — associate via evidence selection UI.
    await expect(page.getByTestId("evidence-selection")).toBeVisible();
    await expect(page.getByTestId("evidence-doc-list")).toBeVisible({ timeout: 15_000 });
    const evidenceCheckbox = page.locator('[data-testid="evidence-doc-list"] input[type="checkbox"]').first();
    await expect(evidenceCheckbox).toBeVisible();
    await evidenceCheckbox.check();

    const associateWait = page.waitForResponse(
      (r) =>
        r.url().includes("/documents") &&
        r.url().includes("/applications/") &&
        r.request().method() === "PUT",
      { timeout: 20_000 },
    );
    await page.getByTestId("save-evidence-selection").click();
    const associateRes = await associateWait;
    expect(associateRes.status(), await associateRes.text().catch(() => "")).toBe(200);
    const associated = (await associateRes.json()) as { id: string }[];
    expect(associated.length, "must associate at least one document").toBeGreaterThanOrEqual(1);
    await expect(page.getByText(/Evidence selection saved/i)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId("evidence-selected-count")).toContainText(/1 selected/);
    await expect(page.getByTestId("evidence-selected-count")).toContainText(/1 saved on application/);

    const draftWait = page.waitForResponse(
      (r) => r.url().includes("/run-draft") && r.request().method() === "POST",
      { timeout: 30_000 },
    );
    await page.getByTestId("run-draft").click();
    const draftRes = await draftWait;
    expect(draftRes.status(), await draftRes.text().catch(() => "")).toBe(200);
    await expect(page.getByTestId("proposal-editor")).toBeVisible({ timeout: 20_000 });
    await expect(page.getByTestId("proposal-editor")).toContainText(/PVT-E2E-2026/);

    const firstSection = page.getByTestId("section-0");
    await expect(firstSection).toBeVisible();
    const edited = (await firstSection.inputValue()) + "\n\n[Founder edit] Verified local adaptation plan.";
    await firstSection.fill(edited);
    await page.getByTestId("save-draft").click();
    await expect(page.getByText(/Draft edits saved/i)).toBeVisible({ timeout: 15_000 });

    await page.getByRole("button", { name: /Refresh/i }).first().click();
    await expect(page.getByTestId("section-0")).toContainText("[Founder edit]");

    // Stage 2A: freeze → verify-hash → verify-objects → request-approval with binding
    const freezeWait = page.waitForResponse(
      (r) =>
        r.url().includes("/versions") &&
        r.request().method() === "POST" &&
        !r.url().includes("verify"),
      { timeout: 30_000 },
    );
    const verifyHashWait = page.waitForResponse(
      (r) => r.url().includes("/verify-hash") && r.request().method() === "POST",
      { timeout: 30_000 },
    );
    const verifyObjectsWait = page.waitForResponse(
      (r) => r.url().includes("/verify-objects") && r.request().method() === "POST",
      { timeout: 30_000 },
    );
    const requestApprovalWait = page.waitForResponse(
      (r) => r.url().includes("/request-approval") && r.request().method() === "POST",
      { timeout: 30_000 },
    );

    await page.getByTestId("request-approval").click();

    const freezeRes = await freezeWait;
    expect(freezeRes.status(), await freezeRes.text().catch(() => "")).toBe(200);
    const freezeJson = (await freezeRes.json()) as {
      id: string;
      package_hash: string;
      version_number: number;
    };
    expect(freezeJson.id).toBeTruthy();
    expect(freezeJson.package_hash).toMatch(/^[0-9a-fA-F]{64}$/);
    expect(freezeJson.version_number).toBeGreaterThanOrEqual(1);

    const hashRes = await verifyHashWait;
    expect(hashRes.status(), await hashRes.text().catch(() => "")).toBe(200);
    const hashJson = (await hashRes.json()) as { matches: boolean; stored_package_hash: string };
    expect(hashJson.matches).toBe(true);
    expect(hashJson.stored_package_hash).toBe(freezeJson.package_hash);

    const objectsRes = await verifyObjectsWait;
    expect(objectsRes.status(), await objectsRes.text().catch(() => "")).toBe(200);
    const objectsJson = (await objectsRes.json()) as { all_match: boolean };
    expect(objectsJson.all_match).toBe(true);

    const approvalRes = await requestApprovalWait;
    expect(approvalRes.status(), await approvalRes.text().catch(() => "")).toBe(200);
    const approvalJson = (await approvalRes.json()) as {
      token: string;
      application_version_id: string;
      package_hash: string;
    };
    expect(approvalJson.token).toBeTruthy();
    expect(approvalJson.application_version_id).toBe(freezeJson.id);
    expect(approvalJson.package_hash).toBe(freezeJson.package_hash);

    // Version binding panel + frozen identity
    await expect(page.getByTestId("version-binding-panel")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId("frozen-version-id")).toContainText(freezeJson.id);
    await expect(page.getByTestId("frozen-package-hash")).toContainText(freezeJson.package_hash);

    // R1: independent locators — no ambiguous .or()
    await expect(page.getByTestId("approval-actions")).toBeVisible({ timeout: 15_000 });
    // requestApproval() loads preview automatically after a successful request
    await expect(page.getByTestId("approval-preview")).toBeVisible({ timeout: 15_000 });

    // R2/R3: pending is not approved
    await expect(page.getByTestId("pending-approval-status")).toBeVisible();
    await expect(page.getByTestId("pending-approval-status")).toContainText(/pending/i);
    await expect(page.getByTestId("approved-version-id")).toHaveCount(0);
    await expect(page.getByTestId("external-submit")).toBeDisabled();
    await expect(page.getByTestId("approve-application")).toBeEnabled();

    await page.getByTestId("approve-application").click();
    await expect(page.getByText(/Approval approved/i)).toBeVisible({ timeout: 15_000 });

    // After decide(approved): approved binding present; submit enabled
    await expect(page.getByTestId("approved-version-id")).toBeVisible({ timeout: 10_000 });
    await expect(page.getByTestId("approved-version-id")).toContainText(freezeJson.id);
    await expect(page.getByTestId("external-submit")).toBeEnabled();

    await page.getByTestId("submission-reference").fill("GRANT-E2E-REF-42");
    const submitWait = page.waitForResponse(
      (r) => r.url().includes("/external-submit") && r.request().method() === "POST",
      { timeout: 20_000 },
    );
    await page.getByTestId("external-submit").click();
    const submitRes = await submitWait;
    expect(submitRes.status(), await submitRes.text().catch(() => "")).toBe(200);
    const submitJson = (await submitRes.json()) as {
      application_version_id?: string;
      package_hash?: string;
      detail?: string;
    };
    expect(submitJson.application_version_id).toBe(freezeJson.id);
    expect(submitJson.package_hash).toBe(freezeJson.package_hash);
    // Product message from POST /external-submit (human-led policy; no automated portal action)
    await expect(page.locator(".notice")).toContainText(
      /Human-led external submit recorded; no automated portal action performed/i,
      { timeout: 15_000 },
    );

    await page.getByRole("button", { name: /Refresh/i }).first().click();
    await expect(page.locator("body")).toContainText("GRANT-E2E-REF-42");

    // Logout — server-side revocation; subsequent authenticated calls fail.
    await page.getByRole("button", { name: /Sign out/i }).click();
    await expect(page.getByTestId("auth-screen")).toBeVisible({ timeout: 15_000 });

    const postLogout = await page.evaluate(async ({ apiBase }) => {
      const res = await fetch(`${apiBase}/api/v1/profile`, { credentials: "include" });
      return res.status;
    }, { apiBase: API });
    expect(postLogout).toBe(401);

    await attachDiagnostics(page, apiNotes, consoleLines);
  });
});

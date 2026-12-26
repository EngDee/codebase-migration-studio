/**
 * S1-08 — Full founder journey using fixture discovery + admin verification.
 * Does NOT call /api/v1/dev/seed-e2e-opportunity.
 *
 * Requires GRANTPILOT_PLATFORM_ADMIN_EMAILS to include the registered email
 * (CI sets e2e-admin@example.com) and GRANTPILOT_DISCOVERY_INLINE=true.
 */
import { test, expect, type Page, type Response } from "@playwright/test";
import path from "path";
import { fileURLToPath } from "url";
import fs from "fs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const API = (process.env.VITE_GRANTPILOT_API_URL || process.env.GRANTPILOT_API_URL || "http://127.0.0.1:8001").replace(
  /\/$/,
  "",
);
const ADMIN_EMAIL = process.env.GRANTPILOT_E2E_ADMIN_EMAIL || "e2e-admin@example.com";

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
  await test.info().attach("diagnostics-full.txt", {
    body: summary,
    contentType: "text/plain",
  });
}

test.describe("Founder journey (full discovery path)", () => {
  test("discovery + verify + eligibility + freeze + approval + human submit", async ({ page }) => {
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

    const email = ADMIN_EMAIL;
    const password = "password12345";

    await page.goto("/");
    await expect(page.getByTestId("auth-screen")).toBeVisible();

    await page.getByTestId("toggle-auth-mode").click();
    await page.getByTestId("auth-email").fill(email);
    await page.getByTestId("auth-password").fill(password);
    await page.getByTestId("auth-org").fill("E2E Full Discovery Org");

    const registerWait = page.waitForResponse(
      (r) => r.url().includes("/api/v1/auth/register") && r.request().method() === "POST",
      { timeout: 30_000 },
    );
    await page.getByTestId("auth-submit").click();
    const regRes = await registerWait;
    const regBodyText = await regRes.text().catch(() => "");
    // Allow re-run: if email exists, log in instead
    let csrf = "";
    if (regRes.status() === 200) {
      const regJson = JSON.parse(regBodyText) as { csrf_token?: string; access_token?: string };
      expect(regJson.access_token, "must not return browser access_token").toBeFalsy();
      expect(regJson.csrf_token).toBeTruthy();
      csrf = regJson.csrf_token!;
    } else {
      await page.getByTestId("toggle-auth-mode").click();
      await page.getByTestId("auth-email").fill(email);
      await page.getByTestId("auth-password").fill(password);
      const loginWait = page.waitForResponse(
        (r) => r.url().includes("/api/v1/auth/login") && r.request().method() === "POST",
        { timeout: 30_000 },
      );
      await page.getByTestId("auth-submit").click();
      const loginRes = await loginWait;
      const loginText = await loginRes.text();
      expect(loginRes.status(), loginText).toBe(200);
      csrf = (JSON.parse(loginText) as { csrf_token: string }).csrf_token;
    }

    await expect(page.getByTestId("dashboard-overview")).toBeVisible({ timeout: 30_000 });

    // --- Fixture discovery (no /dev/seed-e2e-opportunity) ---
    const discovery = await page.evaluate(
      async ({ apiBase, csrfToken }) => {
        const res = await fetch(`${apiBase}/api/v1/discovery/run`, {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
        });
        const text = await res.text();
        return { status: res.status, text };
      },
      { apiBase: API, csrfToken: csrf },
    );
    expect(discovery.status, discovery.text).toBe(200);
    const discoveryJson = JSON.parse(discovery.text) as { job_id: string; status: string };
    expect(discoveryJson.job_id).toBeTruthy();

    // Poll job until completed (inline in CI)
    let jobStatus = "accepted";
    for (let i = 0; i < 20; i++) {
      const job = await page.evaluate(
        async ({ apiBase, jobId }) => {
          const res = await fetch(`${apiBase}/api/v1/discovery/jobs/${jobId}`, {
            credentials: "include",
          });
          return { status: res.status, body: await res.json() };
        },
        { apiBase: API, jobId: discoveryJson.job_id },
      );
      expect(job.status).toBe(200);
      jobStatus = job.body.status;
      if (jobStatus === "completed" || jobStatus === "failed" || jobStatus === "partial") break;
      await page.waitForTimeout(500);
    }
    expect(["completed", "partial"]).toContain(jobStatus);

    // --- Admin verification queue — only actionable open_call with source_url ---
    const queue = await page.evaluate(
      async ({ apiBase }) => {
        const res = await fetch(`${apiBase}/api/v1/admin/verification/queue?status=unverified&limit=50`, {
          credentials: "include",
        });
        return { status: res.status, body: await res.json() };
      },
      { apiBase: API },
    );
    expect(queue.status, JSON.stringify(queue.body)).toBe(200);
    const items = (queue.body.items || []) as {
      id: string;
      title: string;
      record_type?: string;
      source_url?: string;
    }[];
    expect(items.length, "expected unverified fixture opportunities").toBeGreaterThan(0);

    const candidate = items.find(
      (i) =>
        (i.record_type || "").toLowerCase() === "open_call" &&
        Boolean(i.source_url && i.source_url.trim()),
    );
    expect(
      candidate,
      `expected unverified open_call with source_url; queue=${JSON.stringify(items.map((i) => ({ id: i.id, record_type: i.record_type, title: i.title })))}`,
    ).toBeTruthy();

    const verify = await page.evaluate(
      async ({ apiBase, csrfToken, oppId }) => {
        const res = await fetch(`${apiBase}/api/v1/admin/verification/queue/${oppId}`, {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
          body: JSON.stringify({
            decision: "verified",
            notes: "E2E full journey verification",
            official_source_ok: true,
            official_page_ok: true,
            applications_open: true,
            deadline_checked: true,
            eligibility_checked: true,
            instrument_checked: true,
            application_route_checked: true,
          }),
        });
        return { status: res.status, text: await res.text() };
      },
      { apiBase: API, csrfToken: csrf, oppId: candidate!.id },
    );
    expect(verify.status, verify.text).toBe(200);
    const verifyJson = JSON.parse(verify.text) as { id: string; verification_status: string };
    expect(verifyJson.id).toBe(candidate!.id);
    expect(verifyJson.verification_status).toBe("verified");
    const verifiedId = verifyJson.id;

    // Deterministic: founder catalog must include the same identity after verification
    let listedIds: string[] = [];
    for (let i = 0; i < 15; i++) {
      const listed = await page.evaluate(async ({ apiBase }) => {
        const res = await fetch(`${apiBase}/api/v1/opportunities`, { credentials: "include" });
        return { status: res.status, body: await res.json() };
      }, { apiBase: API });
      expect(listed.status).toBe(200);
      listedIds = (listed.body as { id: string }[]).map((o) => o.id);
      if (listedIds.includes(verifiedId)) break;
      await page.waitForTimeout(300);
    }
    expect(listedIds, "verified open_call must appear in /api/v1/opportunities").toContain(verifiedId);

    // Profile + documents
    await page.getByRole("button", { name: "My startup" }).click();
    await expect(page.getByTestId("my-startup")).toBeVisible();
    await page.getByTestId("profile-name").fill("E2E Climate Coop Full");
    await page.getByTestId("profile-summary").fill("Community climate adaptation cooperative in Kenya.");
    await page.getByTestId("save-profile").click();
    await expect(page.getByText(/Profile saved/i)).toBeVisible({ timeout: 15_000 });

    const fixture = path.join(__dirname, "fixtures", "company-profile.txt");
    expect(fs.existsSync(fixture)).toBeTruthy();
    await page.getByTestId("document-upload").setInputFiles(fixture);
    await expect(page.getByTestId("documents-panel")).toBeVisible();
    await page.getByTestId("extract-facts").click();
    await expect(page.getByTestId("pending-facts")).toBeVisible({ timeout: 20_000 });
    await page.getByTestId("confirm-fact-registration_number").click();
    await expect(page.getByText(/confirmed/i).first()).toBeVisible({ timeout: 15_000 });

    // Applications — select verified opportunity (must match API identity)
    await page.getByRole("button", { name: "Applications" }).click();
    await expect(page.getByTestId("application-pipeline")).toBeVisible();

    const listWait = page.waitForResponse(
      (r) => r.url().includes("/api/v1/opportunities") && r.request().method() === "GET",
      { timeout: 30_000 },
    );
    await page.getByRole("button", { name: /Refresh/i }).first().click();
    const listRes = await listWait;
    expect(listRes.status()).toBe(200);
    const listBody = (await listRes.json()) as { id: string }[];
    expect(listBody.map((o) => o.id)).toContain(verifiedId);

    await expect(page.getByTestId("select-opportunity")).toBeVisible();
    await page.getByTestId("select-opportunity").selectOption({ value: verifiedId });
    await page.getByTestId("create-application").click();

    await expect(page.getByTestId("run-eligibility")).toBeVisible({ timeout: 20_000 });
    await page.getByTestId("run-eligibility").click();
    await expect(page.getByTestId("eligibility-panel")).toBeVisible({ timeout: 20_000 });

    await expect(page.getByTestId("evidence-selection")).toBeVisible();
    const evidenceCheckbox = page.locator('[data-testid="evidence-doc-list"] input[type="checkbox"]').first();
    await expect(evidenceCheckbox).toBeVisible({ timeout: 15_000 });
    await evidenceCheckbox.check();
    const associateWait = page.waitForResponse(
      (r) =>
        r.url().includes("/documents") &&
        r.url().includes("/applications/") &&
        r.request().method() === "PUT",
      { timeout: 20_000 },
    );
    await page.getByTestId("save-evidence-selection").click();
    expect((await associateWait).status()).toBe(200);

    const draftWait = page.waitForResponse(
      (r) => r.url().includes("/run-draft") && r.request().method() === "POST",
      { timeout: 30_000 },
    );
    await page.getByTestId("run-draft").click();
    expect((await draftWait).status()).toBe(200);
    await expect(page.getByTestId("proposal-editor")).toBeVisible({ timeout: 20_000 });

    const firstSection = page.getByTestId("section-0");
    const edited = (await firstSection.inputValue()) + "\n\n[Founder edit] Full journey adaptation plan.";
    await firstSection.fill(edited);
    await page.getByTestId("save-draft").click();
    await expect(page.getByText(/Draft edits saved/i)).toBeVisible({ timeout: 15_000 });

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
    expect(freezeRes.status()).toBe(200);
    const freezeJson = (await freezeRes.json()) as {
      id: string;
      package_hash: string;
      version_number: number;
    };
    expect(freezeJson.package_hash).toMatch(/^[0-9a-fA-F]{64}$/);

    expect((await verifyHashWait).status()).toBe(200);
    expect((await verifyObjectsWait).status()).toBe(200);
    const approvalRes = await requestApprovalWait;
    expect(approvalRes.status()).toBe(200);

    await expect(page.getByTestId("version-binding-panel")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId("approval-actions")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId("pending-approval-status")).toContainText(/pending/i);
    await expect(page.getByTestId("external-submit")).toBeDisabled();

    await page.getByTestId("approve-application").click();
    await expect(page.getByText(/Approval approved/i)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId("external-submit")).toBeEnabled();

    await page.getByTestId("submission-reference").fill("GRANT-E2E-FULL-99");
    const submitWait = page.waitForResponse(
      (r) => r.url().includes("/external-submit") && r.request().method() === "POST",
      { timeout: 20_000 },
    );
    await page.getByTestId("external-submit").click();
    const submitRes = await submitWait;
    expect(submitRes.status()).toBe(200);
    const submitJson = (await submitRes.json()) as { application_version_id?: string };
    expect(submitJson.application_version_id).toBe(freezeJson.id);

    await expect(page.locator(".notice")).toContainText(
      /Human-led external submit recorded; no automated portal action performed/i,
      { timeout: 15_000 },
    );

    // Prove seed endpoint was never used in this journey
    const seedCalls = apiNotes.filter((n) => n.url.includes("seed-e2e-opportunity"));
    expect(seedCalls, "S1-08 must not use /dev/seed-e2e-opportunity").toHaveLength(0);

    await page.getByRole("button", { name: /Sign out/i }).click();
    await expect(page.getByTestId("auth-screen")).toBeVisible({ timeout: 15_000 });

    await attachDiagnostics(page, apiNotes, consoleLines);
  });
});

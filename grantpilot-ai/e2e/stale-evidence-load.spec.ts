import { test, expect, type Route } from "@playwright/test";

const API = (process.env.VITE_GRANTPILOT_API_URL || process.env.GRANTPILOT_API_URL || "http://127.0.0.1:8001").replace(
  /\/$/,
  "",
);

/**
 * S2A-FI-07 regression: delayed documents response for application A must not
 * overwrite application B after the founder switches applications.
 *
 * This test is intentional and must fail without the generation guard.
 */
test.describe("Stale evidence load (FI-07)", () => {
  test("late response for app A does not overwrite app B evidence", async ({ page }) => {
    const health = await fetch(`${API}/health`);
    expect(health.ok, `API health failed at ${API}`).toBeTruthy();

    const email = `fi07-${Date.now()}@example.com`;
    const password = "password12345";

    await page.goto("/");
    await expect(page.getByTestId("auth-screen")).toBeVisible();
    await page.getByTestId("toggle-auth-mode").click();
    await page.getByTestId("auth-email").fill(email);
    await page.getByTestId("auth-password").fill(password);
    await page.getByTestId("auth-org").fill("FI07 Org");
    const registerWait = page.waitForResponse(
      (r) => r.url().includes("/api/v1/auth/register") && r.request().method() === "POST",
      { timeout: 30_000 },
    );
    await page.getByTestId("auth-submit").click();
    const regRes = await registerWait;
    expect(regRes.status()).toBe(200);
    const regJson = (await regRes.json()) as { csrf_token: string };

    await expect(page.getByTestId("dashboard-overview")).toBeVisible({ timeout: 30_000 });

    // Seed two distinct opportunities so we can create two applications.
    const seed = await page.evaluate(
      async ({ apiBase, csrf }) => {
        const res = await fetch(`${apiBase}/api/v1/dev/seed-e2e-opportunity`, {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        });
        return { status: res.status, text: await res.text() };
      },
      { apiBase: API, csrf: regJson.csrf_token },
    );
    expect(seed.status, seed.text).toBe(200);

    // Upload two org documents with distinct filenames for later assertion.
    await page.getByRole("button", { name: "My startup" }).click();
    await page.getByTestId("profile-name").fill("FI07 Co");
    await page.getByTestId("save-profile").click();
    await expect(page.getByText(/Profile saved/i)).toBeVisible({ timeout: 15_000 });

    const uploadDoc = async (name: string, body: string) => {
      const result = await page.evaluate(
        async ({ apiBase, csrf, filename, content }) => {
          const fd = new FormData();
          fd.append("file", new Blob([content], { type: "text/plain" }), filename);
          fd.append("category", "other");
          const res = await fetch(`${apiBase}/api/v1/documents`, {
            method: "POST",
            credentials: "include",
            headers: { "X-CSRF-Token": csrf },
            body: fd,
          });
          const text = await res.text();
          return { status: res.status, text };
        },
        { apiBase: API, csrf: regJson.csrf_token, filename: name, content: body },
      );
      expect(result.status, result.text).toBe(200);
      return JSON.parse(result.text) as { id: string; filename: string };
    };

    const docA = await uploadDoc("evidence-A.txt", "document-A-only");
    const docB = await uploadDoc("evidence-B.txt", "document-B-only");

    await page.getByRole("button", { name: "Applications" }).click();
    await expect(page.getByTestId("application-pipeline")).toBeVisible();

    // Create application A
    await page.getByTestId("select-opportunity").selectOption({ index: 1 }).catch(async () => {
      await page.getByTestId("select-opportunity").selectOption({ index: 0 });
    });
    await page.getByTestId("create-application").click();
    await expect(page.getByTestId("evidence-selection")).toBeVisible({ timeout: 20_000 });

    // Associate doc A with application A
    await page.getByTestId(`evidence-doc-${docA.id}`).check();
    await page.getByTestId("save-evidence-selection").click();
    await expect(page.getByTestId("evidence-selected-count")).toContainText(/1 saved on application/i, {
      timeout: 15_000,
    });

    const appButtons = page.locator('[data-testid^="select-application-"]');
    // If testids absent, fall back to status buttons in the app switcher row
    let appAButton = appButtons.first();
    if ((await appButtons.count()) === 0) {
      appAButton = page.locator("button").filter({ hasText: /discovered|eligibility|draft/i }).first();
    }
    await expect(appAButton).toBeVisible();

    // Create application B via second create (same or next opportunity)
    await page.getByTestId("create-application").click();
    await expect(page.getByTestId("evidence-selection")).toBeVisible({ timeout: 20_000 });
    await page.getByTestId(`evidence-doc-${docB.id}`).check();
    await page.getByTestId("save-evidence-selection").click();
    await expect(page.getByTestId("evidence-selected-count")).toContainText(/1 saved on application/i, {
      timeout: 15_000,
    });

    // Identify A and B application ids from switcher buttons if present
    const switcher = page.locator('[data-testid^="select-application-"]');
    let idA = "";
    let idB = "";
    if ((await switcher.count()) >= 2) {
      idB = ((await switcher.nth(0).getAttribute("data-testid")) || "").replace("select-application-", "");
      idA = ((await switcher.nth(1).getAttribute("data-testid")) || "").replace("select-application-", "");
    } else {
      // Resolve via API
      const apps = await page.evaluate(async ({ apiBase }) => {
        const res = await fetch(`${apiBase}/api/v1/applications`, { credentials: "include" });
        return res.json();
      }, { apiBase: API });
      expect(apps.length).toBeGreaterThanOrEqual(2);
      // Newest first typically
      idB = apps[0].id;
      idA = apps[1].id;
    }

    // Hold documents responses: delay A, pass B immediately.
    let releaseA: (() => void) | null = null;
    const aGate = new Promise<void>((resolve) => {
      releaseA = resolve;
    });

    await page.route("**/api/v1/applications/*/documents", async (route: Route) => {
      const url = route.request().url();
      if (route.request().method() !== "GET") {
        await route.continue();
        return;
      }
      if (url.includes(idA)) {
        await aGate;
        await route.continue();
        return;
      }
      await route.continue();
    });

    // Switch to A (starts delayed load), then quickly to B.
    if ((await switcher.count()) >= 2) {
      await switcher.filter({ has: page.locator(`[data-testid="select-application-${idA}"]`) }).click().catch(async () => {
        await page.getByTestId(`select-application-${idA}`).click();
      });
      await page.getByTestId(`select-application-${idB}`).click();
    } else {
      // Click by truncated id text
      await page.locator("button").filter({ hasText: idA.slice(0, 8) }).click();
      await page.locator("button").filter({ hasText: idB.slice(0, 8) }).click();
    }

    // B should settle with evidence-B selected/saved
    await expect(page.getByTestId("evidence-selected-count")).toContainText(/1 saved on application/i, {
      timeout: 20_000,
    });
    await expect(page.getByTestId(`evidence-doc-${docB.id}`)).toBeChecked({ timeout: 10_000 });

    // Release A’s delayed response
    releaseA?.();

    // Give the stale response time to arrive and (incorrectly) apply if unguarded
    await page.waitForTimeout(1500);

    // B must remain; A must not appear as selected
    await expect(page.getByTestId(`evidence-doc-${docB.id}`)).toBeChecked();
    await expect(page.getByTestId(`evidence-doc-${docA.id}`)).not.toBeChecked();
    await expect(page.getByTestId("evidence-selected-count")).toContainText(/1 saved on application/i);
    await expect(page.locator("body")).not.toContainText("document-A-only");
  });
});

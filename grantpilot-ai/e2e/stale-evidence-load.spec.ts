import { test, expect, type Route } from "@playwright/test";

const API = (process.env.VITE_GRANTPILOT_API_URL || process.env.GRANTPILOT_API_URL || "http://127.0.0.1:8001").replace(
  /\/$/,
  "",
);

/**
 * S2A-FI-07 regression: delayed documents response for application A must not
 * overwrite application B after the founder switches applications.
 *
 * Sequencing is deterministic:
 * 1. Route handler signals when GET for A is intercepted
 * 2. A remains held on a release promise
 * 3. Only after interception is observed do we switch to B
 * 4. B completes; then A is released
 * 5. B's evidence must remain
 *
 * Without the generation guard this test fails (A's late payload overwrites B).
 * See also src/generationGuard.ts pure proof (unguarded vs guarded).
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
    const seedJson = JSON.parse(seed.text) as { id: string; secondary_id?: string };
    const oppA = seedJson.id;
    const oppB = seedJson.secondary_id || "e2e-verified-climate-grant-b";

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
    await page.getByRole("button", { name: /Refresh/i }).first().click();

    // Application A
    await page.getByTestId("select-opportunity").selectOption({ value: oppA });
    await page.getByTestId("create-application").click();
    await expect(page.getByTestId("evidence-selection")).toBeVisible({ timeout: 20_000 });
    await page.getByTestId(`evidence-doc-${docA.id}`).check();
    await page.getByTestId("save-evidence-selection").click();
    await expect(page.getByTestId("evidence-selected-count")).toContainText(/1 saved on application/i, {
      timeout: 15_000,
    });

    // Application B (distinct opportunity — unique org+opportunity constraint)
    await page.getByTestId("select-opportunity").selectOption({ value: oppB });
    await page.getByTestId("create-application").click();
    await expect(page.getByTestId("evidence-selection")).toBeVisible({ timeout: 20_000 });
    await page.getByTestId(`evidence-doc-${docB.id}`).check();
    await page.getByTestId("save-evidence-selection").click();
    await expect(page.getByTestId("evidence-selected-count")).toContainText(/1 saved on application/i, {
      timeout: 15_000,
    });

    const apps = await page.evaluate(async ({ apiBase }) => {
      const res = await fetch(`${apiBase}/api/v1/applications`, { credentials: "include" });
      return res.json();
    }, { apiBase: API });
    expect(apps.length).toBeGreaterThanOrEqual(2);
    const appA = apps.find((a: { opportunity_id: string }) => a.opportunity_id === oppA);
    const appB = apps.find((a: { opportunity_id: string }) => a.opportunity_id === oppB);
    expect(appA?.id).toBeTruthy();
    expect(appB?.id).toBeTruthy();
    const idA = appA.id as string;
    const idB = appB.id as string;

    // Deterministic hold: signal when A enters the route handler; release separately.
    let releaseA: (() => void) | null = null;
    const aReleaseGate = new Promise<void>((resolve) => {
      releaseA = resolve;
    });

    let signalAIntercepted: (() => void) | null = null;
    const aIntercepted = new Promise<void>((resolve) => {
      signalAIntercepted = resolve;
    });
    let aInterceptCount = 0;

    await page.route("**/api/v1/applications/*/documents", async (route: Route) => {
      if (route.request().method() !== "GET") {
        await route.continue();
        return;
      }
      const url = route.request().url();
      if (url.includes(idA)) {
        aInterceptCount += 1;
        signalAIntercepted?.();
        await aReleaseGate;
        await route.continue();
        return;
      }
      await route.continue();
    });

    // 1) Click A so its documents GET is issued and intercepted.
    await page.getByTestId(`select-application-${idA}`).click();

    // 2) Await interception of A before switching (finite timeout).
    await expect
      .poll(() => aInterceptCount, {
        timeout: 15_000,
        message: "GET documents for application A was never intercepted",
      })
      .toBeGreaterThanOrEqual(1);
    await aIntercepted;

    // 3) Only then switch to B; B must complete while A is still held.
    await page.getByTestId(`select-application-${idB}`).click();

    await expect(page.getByTestId(`evidence-doc-${docB.id}`)).toBeChecked({ timeout: 20_000 });
    await expect(page.getByTestId(`evidence-doc-${docA.id}`)).not.toBeChecked();
    await expect(page.getByTestId("evidence-selected-count")).toContainText(/1 saved on application/i);

    // Snapshot B selection before releasing A.
    const selectedBeforeRelease = await page.getByTestId("evidence-selected-count").textContent();

    // 4) Release A — late payload must not overwrite B.
    releaseA?.();
    await page.waitForTimeout(1500);

    await expect(page.getByTestId(`evidence-doc-${docB.id}`)).toBeChecked();
    await expect(page.getByTestId(`evidence-doc-${docA.id}`)).not.toBeChecked();
    await expect(page.getByTestId("evidence-selected-count")).toHaveText(selectedBeforeRelease || "");
    await expect(page.getByTestId("evidence-selected-count")).toContainText(/1 saved on application/i);

    // Explicit proof for the report: A was intercepted before B switch.
    expect(aInterceptCount, "A must have been intercepted before switching to B").toBeGreaterThanOrEqual(1);
  });
});

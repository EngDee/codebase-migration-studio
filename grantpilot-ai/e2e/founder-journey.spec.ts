import { test, expect } from "@playwright/test";
import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const API = process.env.VITE_GRANTPILOT_API_URL || process.env.GRANTPILOT_API_URL || "http://127.0.0.1:8001";

test.describe("Founder journey", () => {
  test("register → profile → document facts → application path UI", async ({ page }) => {
    // Skip gracefully if API is down (CI job starts API separately when configured)
    try {
      const health = await fetch(`${API.replace(/\/$/, "")}/health`);
      if (!health.ok) test.skip(true, "API health not ok");
    } catch {
      test.skip(true, "API not reachable");
    }

    const email = `founder-${Date.now()}@example.com`;
    const password = "password12345";

    await page.goto("/");
    await expect(page.getByTestId("auth-screen")).toBeVisible();

    await page.getByTestId("toggle-auth-mode").click();
    await page.getByTestId("auth-email").fill(email);
    await page.getByTestId("auth-password").fill(password);
    await page.getByTestId("auth-org").fill("E2E Founder Org");
    await page.getByTestId("auth-submit").click();

    await expect(page.getByText("FUNDING COMMAND CENTRE").or(page.getByText("Good to have you here"))).toBeVisible({
      timeout: 30_000,
    });

    // Profile
    await page.getByRole("button", { name: "My startup" }).click();
    await page.getByTestId("profile-name").fill("E2E Climate Coop");
    await page.getByTestId("profile-summary").fill("Community climate adaptation cooperative in Kenya.");
    await page.getByTestId("save-profile").click();

    // Document upload + extract
    const fixture = path.join(__dirname, "fixtures", "company-profile.txt");
    await page.getByTestId("document-upload").setInputFiles(fixture);
    await page.getByTestId("extract-facts").click({ timeout: 30_000 }).catch(() => {});
    // Confirm registration if present
    const confirmBtn = page.getByTestId("confirm-fact-registration_number");
    if (await confirmBtn.isVisible().catch(() => false)) {
      await confirmBtn.click();
    }

    // Applications tab
    await page.getByRole("button", { name: "Applications" }).click();
    await expect(page.getByTestId("application-pipeline")).toBeVisible();
  });
});

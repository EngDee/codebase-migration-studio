/**
 * Controlled proof (no browser): unguarded stale race loses B; guarded keeps B.
 * Product remains guarded — this does not deploy an unguarded implementation.
 */
import { test, expect } from "@playwright/test";
import { simulateStaleRace } from "../src/generationGuard";

test.describe("FI-07 generation guard pure proof", () => {
  test("unguarded: late A overwrites B", () => {
    const state = simulateStaleRace("unguarded");
    expect(state.selectedDocIds).toEqual(["docA"]);
    expect(state.selectedDocIds).not.toEqual(["docB"]);
  });

  test("guarded: late A does not overwrite B", () => {
    const state = simulateStaleRace("guarded");
    expect(state.selectedDocIds).toEqual(["docB"]);
    expect(state.appDocuments).toEqual(["docB"]);
    expect(state.selectedDocIds).not.toContain("docA");
  });
});

/**
 * Controlled proof that the pre-guard race loses B to late A, and the guarded
 * path keeps B. Product code remains guarded; this does not leave the app
 * unguarded.
 */
import { describe, expect, it } from "vitest";
import { simulateStaleRace } from "./generationGuard";

describe("FI-07 generation guard race proof", () => {
  it("unguarded: late A overwrites B (must fail product correctness)", () => {
    const state = simulateStaleRace("unguarded");
    // Pre-guard defect: A wins
    expect(state.selectedDocIds).toEqual(["docA"]);
    expect(state.selectedDocIds).not.toEqual(["docB"]);
  });

  it("guarded: late A does not overwrite B", () => {
    const state = simulateStaleRace("guarded");
    expect(state.selectedDocIds).toEqual(["docB"]);
    expect(state.appDocuments).toEqual(["docB"]);
    expect(state.selectedDocIds).not.toContain("docA");
  });
});

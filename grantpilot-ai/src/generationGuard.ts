/**
 * Pure generation-guard algorithm used by useAppDocuments (S2A-FI-07).
 *
 * Extracted so we can prove unguarded race failure vs guarded success without
 * leaving the product code unguarded.
 */

export type DocState = { appDocuments: string[]; selectedDocIds: string[] };

/** Pre-guard behaviour: always apply the completed response. */
export function applyUnguarded(
  state: DocState,
  responseDocIds: string[],
): DocState {
  return {
    appDocuments: responseDocIds,
    selectedDocIds: responseDocIds,
  };
}

/** Guarded behaviour: only the latest generation may write. */
export function applyGuarded(
  state: DocState,
  responseDocIds: string[],
  responseGen: number,
  currentGen: number,
): DocState {
  if (responseGen !== currentGen) {
    return state;
  }
  return {
    appDocuments: responseDocIds,
    selectedDocIds: responseDocIds,
  };
}

/**
 * Simulate: load A starts (gen=1), switch to B (gen=2, B completes),
 * then A completes late with docA.
 */
export function simulateStaleRace(mode: "unguarded" | "guarded"): DocState {
  let state: DocState = { appDocuments: [], selectedDocIds: [] };
  let gen = 0;

  // Start A
  const genA = ++gen;
  state = { appDocuments: [], selectedDocIds: [] };

  // Switch to B — invalidate A, load B
  const genB = ++gen;
  state = { appDocuments: [], selectedDocIds: [] };
  // B completes first
  if (mode === "unguarded") {
    state = applyUnguarded(state, ["docB"]);
  } else {
    state = applyGuarded(state, ["docB"], genB, gen);
  }

  // A completes late
  if (mode === "unguarded") {
    state = applyUnguarded(state, ["docA"]);
  } else {
    state = applyGuarded(state, ["docA"], genA, gen);
  }

  return state;
}

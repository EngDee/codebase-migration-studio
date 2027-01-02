import assert from "node:assert/strict";
import { LOCAL_DEV_API_DEFAULT, resolveApiBase } from "./resolveApiBase.ts";

assert.equal(
  resolveApiBase({ explicit: "http://127.0.0.1:8000/", strict: "1", dev: true }),
  "http://127.0.0.1:8000",
);
assert.equal(resolveApiBase({ explicit: "", strict: "0", dev: true }), LOCAL_DEV_API_DEFAULT);
assert.throws(
  () => resolveApiBase({ explicit: "", strict: "1", dev: true }),
  /VITE_GRANTPILOT_API_URL is required/,
);
assert.throws(() => resolveApiBase({ explicit: "", dev: false }), /VITE_GRANTPILOT_API_URL is required/);
assert.throws(
  () => resolveApiBase({ explicit: "127.0.0.1:8000", strict: "1" }),
  /absolute http/,
);
console.log("resolveApiBase: 5 passed, 0 failed");

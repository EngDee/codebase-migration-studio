/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_GRANTPILOT_API_URL?: string;
  /** Set to "1" in CI so a missing API URL fails instead of guessing a port. */
  readonly VITE_GRANTPILOT_STRICT_API?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}

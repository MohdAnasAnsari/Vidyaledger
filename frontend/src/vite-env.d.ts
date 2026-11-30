/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** The API's direct /health URL, called to wake Render (set by vite.config.ts; may be ''). */
  readonly VITE_API_WAKE_URL: string;
}

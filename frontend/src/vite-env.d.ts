/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Backend API base URL including `/api`, e.g. `https://api.example.com/api`. Default: `/api`. */
  readonly VITE_API_BASE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}

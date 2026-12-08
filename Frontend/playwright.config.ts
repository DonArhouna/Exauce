import { defineConfig } from '@playwright/test';

// Test de bout en bout du site public. L'API n'est pas requise : quand elle est
// absente, les pages retombent sur leurs données locales (voir les pages).
export default defineConfig({
  testDir: './e2e',
  timeout: 30_000,
  use: {
    baseURL: 'http://127.0.0.1:4173',
    trace: 'retain-on-failure',
  },
  webServer: {
    command: 'npm run dev -- --host 127.0.0.1 --port 4173 --strictPort',
    url: 'http://127.0.0.1:4173/fr',
    reuseExistingServer: true,
    timeout: 120_000,
  },
});

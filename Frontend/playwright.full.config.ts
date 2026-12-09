import { defineConfig } from '@playwright/test';

/**
 * Parcours complet **contre la pile Compose** (API, Frontend, Backoffice,
 * PostgreSQL, MailHog), par opposition à `playwright.config.ts` qui teste le
 * Frontend seul. Aucun `webServer` : la pile doit déjà tourner
 * (`docker compose up -d --build`).
 *
 *   npm run test:e2e:full
 */
export default defineConfig({
  testDir: './e2e-full',
  timeout: 240_000,
  expect: { timeout: 20_000 },
  workers: 1,
  fullyParallel: false,
  reporter: [
    ['list'],
    ['html', { outputFolder: 'playwright-report-full', open: 'never' }],
  ],
  use: {
    locale: 'fr-FR',
    trace: 'retain-on-failure',
    video: 'retain-on-failure',
  },
});

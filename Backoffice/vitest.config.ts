import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import path from 'node:path';

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { '@': path.resolve(__dirname, './src') } },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/__tests__/setup.ts'],
    restoreMocks: true,
    // 5 s (défaut Vitest) est trop court sur un poste chargé : les parcours qui
    // tapent du texte avec userEvent dépassent parfois 5 s (constat 2026-12-09
    // sur redirections et paramètres). Les suites lourdes posent déjà 20–30 s
    // par test ; on aligne le défaut sur la valeur dominante.
    testTimeout: 20_000,
  },
});

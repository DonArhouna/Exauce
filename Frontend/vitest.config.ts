import { configDefaults, defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import path from 'node:path';

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { '@': path.resolve(__dirname, './src') } },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/__tests__/setup.ts'],
    // Les specs Playwright (`e2e/`, `e2e-full/`) ne sont pas des tests Vitest.
    exclude: [...configDefaults.exclude, 'e2e/**', 'e2e-full/**'],
  },
});

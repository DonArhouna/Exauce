import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import path from 'node:path';

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { '@': path.resolve(__dirname, './src') } },
  test: {
    environment: 'jsdom',
    globals: true,
    // Les tests rendent l'application entière ; 5 s est trop court sous Windows.
    testTimeout: 15000,
    setupFiles: ['./src/__tests__/setup.ts'],
    restoreMocks: true,
  },
});

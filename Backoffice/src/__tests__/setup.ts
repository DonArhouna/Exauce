import '@testing-library/jest-dom/vitest';
import { afterEach, beforeAll } from 'vitest';
import { cleanup, configure } from '@testing-library/react';
import i18n from '@/i18n';

// Les routes sont chargées en lazy : 1 s suffit en local, pas sous charge.
configure({ asyncUtilTimeout: 5000 });

beforeAll(async () => {
  await i18n.changeLanguage('fr');
});

afterEach(async () => {
  cleanup();
  await i18n.changeLanguage('fr');
});

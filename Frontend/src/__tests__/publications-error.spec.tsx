import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { I18nextProvider } from 'react-i18next';
import i18n from '@/i18n';
import PublicationsPage from '@/pages/PublicationsPage';
import PublicationDetailPage from '@/pages/PublicationDetailPage';

/**
 * Production : la démo n'existe pas (`loadDemoPublications` renvoie `[]`, comme
 * le module écarté du bundle Vite). Une API injoignable doit alors afficher
 * l'état d'erreur — jamais de fausses publications ni un faux article.
 */
vi.mock('@/data/publications', () => ({
  loadDemoPublications: () => Promise.resolve([]),
}));

function renderRoute(path: string) {
  return render(
    <I18nextProvider i18n={i18n}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/:lang/publications" element={<PublicationsPage />} />
          <Route path="/:lang/publications/:slug" element={<PublicationDetailPage />} />
        </Routes>
      </MemoryRouter>
    </I18nextProvider>,
  );
}

describe('Publications — API injoignable sans démonstration', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('fr');
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new TypeError('réseau'))));
  });

  it('liste : état d’erreur avec réessai, aucune publication factice', async () => {
    const view = renderRoute('/fr/publications');

    await waitFor(() => expect(view.getByRole('alert')).toBeTruthy());
    expect(view.container.textContent).toContain('Échec du chargement des publications');
    expect(view.container.textContent).toContain('Réessayer');
    expect(view.container.textContent).not.toContain('Exemple — Juridique et fiscal');
    view.unmount();
  });

  it('détail : état d’erreur, aucun article factice', async () => {
    const view = renderRoute('/fr/publications/exemple-cartographie-des-risques');

    await waitFor(() =>
      expect(view.container.textContent).toContain('Échec du chargement des publications'),
    );
    expect(view.container.textContent).not.toContain('Cartographie des risques :');
    view.unmount();
  });
});

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { I18nextProvider } from 'react-i18next';
import i18n from '@/i18n';
import PartnersPage from '@/pages/PartnersPage';

/**
 * Design de la page Partenaires (3b) : 6 cartes par page, filtre par catégorie
 * en liste fermée et pagination « Précédent / Suivant · page x sur y ».
 */

function renderPage() {
  return render(
    <I18nextProvider i18n={i18n}>
      <MemoryRouter initialEntries={['/fr/partenaires']}>
        <Routes>
          <Route path="/:lang/partenaires" element={<PartnersPage />} />
        </Routes>
      </MemoryRouter>
    </I18nextProvider>,
  );
}

describe('Page Partenaires — 6 cartes par page et catégories', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('fr');
    vi.unstubAllGlobals();
    // API muette : la démo de développement prend le relais (8 partenaires).
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new TypeError('réseau'))));
  });

  it('affiche 6 cartes puis 2 à la page suivante', async () => {
    renderPage();

    expect(await screen.findByText('Partenaire Alpha')).toBeInTheDocument();
    expect(screen.getAllByRole('article')).toHaveLength(6);
    expect(screen.getByText('page 1 sur 2')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /suivant/i }));

    expect(screen.getAllByRole('article')).toHaveLength(2);
    expect(screen.getByText('page 2 sur 2')).toBeInTheDocument();
    expect(screen.queryByText('Partenaire Alpha')).not.toBeInTheDocument();
  });

  it('filtre par catégorie de la liste fermée et revient en page 1', async () => {
    renderPage();
    expect(await screen.findByText('Partenaire Alpha')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Formation' }));

    expect(screen.getAllByRole('article')).toHaveLength(1);
    expect(screen.getByText('Partenaire Eta')).toBeInTheDocument();
    expect(screen.queryByText('Partenaire Alpha')).not.toBeInTheDocument();
  });
});

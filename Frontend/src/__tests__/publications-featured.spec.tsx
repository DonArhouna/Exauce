import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { I18nextProvider } from 'react-i18next';
import i18n from '@/i18n';
import PublicationsPage from '@/pages/PublicationsPage';

/**
 * Design de la page Publications (3c) : publication marquée `featured` en tête
 * (« à la une »), 6 cartes par page et pagination « Précédent / Suivant · page
 * x sur y ».
 */

function publication(index: number, featured = false) {
  return {
    id: `pub-${index}`,
    slug: `pub-${index}`,
    slugs: { fr: `pub-${index}`, en: `pub-${index}` },
    title: `Publication ${index}`,
    excerpt: `Résumé ${index}`,
    category_code: 'audit',
    category_unknown: false,
    published_at: `2025-0${index}-10T09:00:00Z`,
    cover_url: null,
    is_fallback: false,
    featured,
  };
}

function renderPage() {
  return render(
    <I18nextProvider i18n={i18n}>
      <MemoryRouter initialEntries={['/fr/publications']}>
        <Routes>
          <Route path="/:lang/publications" element={<PublicationsPage />} />
        </Routes>
      </MemoryRouter>
    </I18nextProvider>,
  );
}

describe('Page Publications — à la une et pagination', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('fr');
    vi.unstubAllGlobals();
  });

  it('met en avant la publication marquée featured, puis 6 cartes par page', async () => {
    const items = [1, 2, 3, 4, 5, 6, 7].map((index) => publication(index, index === 3));
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve({ items, next_cursor: null }),
        } as Response),
      ),
    );

    renderPage();

    expect(await screen.findByText('Publication 3')).toBeInTheDocument();
    const headings = screen.getAllByRole('heading', { level: 2 });
    expect(headings[0]).toHaveTextContent('Publication 3');
    expect(headings).toHaveLength(6);
    expect(screen.getByText('À la une')).toBeInTheDocument();
    expect(screen.getByText('page 1 sur 2')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /suivant/i }));

    expect(screen.getAllByRole('heading', { level: 2 })).toHaveLength(1);
    expect(screen.getByText('page 2 sur 2')).toBeInTheDocument();
  });
});

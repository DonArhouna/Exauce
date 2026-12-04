import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { I18nextProvider } from 'react-i18next';
import i18n from '@/i18n';
import { PublicationsSection } from '@/components/sections/PublicationsSection';
import PublicationsPage from '@/pages/PublicationsPage';
import fixtures from './fixtures/publications.json';

/**
 * Aperçu des publications de l'accueil — branché sur `GET /publications`.
 *
 * La réponse est **figée** (`fixtures/publications.json`) : l'aperçu doit
 * afficher exactement les trois mêmes publications que la page Publications
 * (mêmes titres, résumés, catégories), sans démonstration. Une liste vide donne
 * le texte d'attente du site ; une API en échec, l'état d'erreur.
 */

const RECORDED = fixtures.list.fr;
const EXPECTED = RECORDED.items.slice(0, 3).map((item) => ({
  title: item.title,
  excerpt: item.excerpt,
}));

function jsonResponse(payload: unknown): Response {
  return {
    ok: true,
    status: 200,
    json: () => Promise.resolve(payload),
  } as Response;
}

function stubList(payload: unknown = RECORDED) {
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL) => {
      const url = new URL(String(input));
      return Promise.resolve(
        url.pathname.endsWith('/v1/publications') ? jsonResponse(payload) : jsonResponse({}),
      );
    }),
  );
}

function renderSection() {
  return render(
    <I18nextProvider i18n={i18n}>
      <MemoryRouter initialEntries={['/fr']}>
        <Routes>
          <Route path="/:lang" element={<PublicationsSection />} />
        </Routes>
      </MemoryRouter>
    </I18nextProvider>,
  );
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

/** Cartes d'un écran : titre (niveau de heading) et premier paragraphe. */
function cards(level: 2 | 3) {
  return screen.getAllByRole('heading', { level }).map((heading) => {
    const card = heading.closest('article, li') ?? heading.parentElement!;
    const first = Array.from(card.querySelectorAll('p'))[0];
    return { title: heading.textContent?.trim() ?? '', excerpt: first?.textContent?.trim() ?? '' };
  });
}

describe('Accueil — aperçu des publications servi par l’API', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('fr');
    vi.unstubAllGlobals();
  });

  it('affiche les trois mêmes publications que la page Publications (réponse figée)', async () => {
    stubList();
    const page = renderPage();
    expect(await screen.findByText(EXPECTED[0].title)).toBeInTheDocument();
    const pageCards = cards(2);
    expect(pageCards).toEqual(EXPECTED);
    page.unmount();

    renderSection();
    expect(await screen.findByText(EXPECTED[0].title)).toBeInTheDocument();
    // Parité stricte : mêmes titres, mêmes résumés, même ordre.
    expect(cards(3)).toEqual(pageCards);
    // Les catégories du contrat sont rendues (pas de « Non classé » ici).
    expect(screen.getByText('Audit')).toBeInTheDocument();
    expect(screen.queryByText(i18n.t('publications.sampleBadge'))).not.toBeInTheDocument();
  });

  it('une seule requête, bornée à trois éléments dans la langue demandée', async () => {
    stubList();
    renderSection();
    expect(await screen.findByText(EXPECTED[0].title)).toBeInTheDocument();

    expect(vi.mocked(fetch)).toHaveBeenCalledTimes(1);
    const requested = String(vi.mocked(fetch).mock.calls[0][0]);
    expect(requested).toContain('/v1/publications');
    expect(requested).toContain('lang=fr');
    expect(requested).toContain('limit=3');
    expect(screen.getAllByRole('heading', { level: 3 })).toHaveLength(3);
  });

  it('sans aucune publication : texte d’attente du site, pas une erreur', async () => {
    stubList({ items: [], next_cursor: null });
    renderSection();

    expect(
      await screen.findByText(i18n.t('home.publicationsPlaceholder')),
    ).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.queryAllByRole('heading', { level: 3 })).toHaveLength(0);
  });

  it('API en échec : état d’erreur, jamais de démonstration ; « Réessayer » recharge', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new TypeError('réseau'))));
    renderSection();

    expect(await screen.findByRole('alert')).toHaveTextContent(i18n.t('publications.error'));
    // Aucune publication factice ne prend la place de l'erreur.
    expect(screen.queryAllByRole('heading', { level: 3 })).toHaveLength(0);
    expect(screen.queryByText(/Cartographie des risques/)).not.toBeInTheDocument();

    stubList();
    fireEvent.click(screen.getByRole('button', { name: i18n.t('publications.retry') }));
    expect(await screen.findByText(EXPECTED[0].title)).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });
});

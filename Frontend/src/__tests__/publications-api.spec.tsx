import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { I18nextProvider } from 'react-i18next';
import i18n from '@/i18n';
import PublicationsPage from '@/pages/PublicationsPage';
import PublicationDetailPage from '@/pages/PublicationDetailPage';
import { PUBLICATIONS_MOCK } from '@/data/content.data';
import { fetchPublicationBySlug, fetchPublications } from '@/services/api/api';
import type { Lang, Publication } from '@/types/content';

/**
 * Publications lues par l'API (`/v1/publications`) avec repli sur
 * `PUBLICATIONS_MOCK`. Les charges utiles ci-dessous sont construites à partir
 * des locales : si le mapping ou les pages s'écartent du repli, les tests de
 * parité de rendu échouent.
 */

type Mode = 'ok' | 'down';

function summary(pub: Publication, lang: Lang, categoryCode: string = pub.category) {
  return {
    id: pub.id,
    slug: pub.slug[lang],
    title: pub.title[lang],
    excerpt: pub.excerpt[lang],
    category_code: categoryCode,
    category_unknown: categoryCode === '',
    published_at: `${pub.date}T09:00:00Z`,
    cover_url: null,
    is_fallback: false,
  };
}

function detail(pub: Publication, lang: Lang, categoryCode: string = pub.category) {
  return {
    ...summary(pub, lang, categoryCode),
    body: { value: pub.body?.[lang] ?? '', is_fallback: false },
    author_name: pub.author ?? null,
  };
}

/** Réponse `lang=all` : un appel pour les deux langues publiées. */
function detailAllLangs(pub: Publication, categoryCode: string = pub.category) {
  return {
    ...detail(pub, 'fr', categoryCode),
    titles: { fr: pub.title.fr, en: pub.title.en },
    slugs: { fr: pub.slug.fr, en: pub.slug.en },
    bodies: { fr: pub.body?.fr ?? '', en: pub.body?.en ?? '' },
    excerpts: { fr: pub.excerpt.fr, en: pub.excerpt.en },
    authors: pub.author ? { fr: pub.author, en: pub.author } : {},
  };
}

/** Stub de l'API publique : liste et détail, ou réseau indisponible. */
function stubApi(mode: Mode, categoryCode?: (pub: Publication) => string) {
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL) => {
      if (mode === 'down') return Promise.reject(new TypeError('réseau'));
      const url = new URL(String(input));
      const lang = url.searchParams.get('lang') ?? 'fr';
      // `lang` peut valoir `all` : la liste est toujours mono-langue.
      const loc: Lang = lang === 'en' ? 'en' : 'fr';
      const match = url.pathname.match(/\/v1\/publications(?:\/([^/]+))?$/);
      if (!match) {
        return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) } as Response);
      }
      const slug = match[1] ? decodeURIComponent(match[1]) : null;
      if (!slug) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () =>
            Promise.resolve({
              items: PUBLICATIONS_MOCK.map((pub) =>
                summary(pub, loc, categoryCode ? categoryCode(pub) : pub.category),
              ),
              next_cursor: null,
            }),
        } as Response);
      }
      // Le slug est localisé : le détail accepte l'une ou l'autre langue.
      const found = PUBLICATIONS_MOCK.find(
        (pub) => pub.slug.fr === slug || pub.slug.en === slug,
      );
      if (!found) {
        return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) } as Response);
      }
      const code = categoryCode ? categoryCode(found) : found.category;
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () =>
          Promise.resolve(lang === 'all' ? detailAllLangs(found, code) : detail(found, loc, code)),
      } as Response);
    }),
  );
}

/** Chemin courant, pour vérifier les redirections de slug. */
function LocationProbe() {
  const location = useLocation();
  return <p data-testid="location">{location.pathname}</p>;
}

function renderRoute(path: string) {
  return render(
    <I18nextProvider i18n={i18n}>
      <MemoryRouter initialEntries={[path]}>
        <LocationProbe />
        <Routes>
          <Route path="/:lang/publications" element={<PublicationsPage />} />
          <Route path="/:lang/publications/:slug" element={<PublicationDetailPage />} />
        </Routes>
      </MemoryRouter>
    </I18nextProvider>,
  );
}

/** Texte, liens et images rendus — l'empreinte comparable d'une page. */
function snapshot(container: HTMLElement) {
  const normalize = (value: string | null) => (value ?? '').replace(/\s+/g, ' ').trim();
  return {
    text: normalize(container.textContent),
    links: Array.from(container.querySelectorAll('a')).map(
      (link) => `${link.getAttribute('href')}|${normalize(link.textContent)}`,
    ),
    images: Array.from(container.querySelectorAll('img')).map(
      (img) => `${img.getAttribute('src')}|${img.getAttribute('alt')}`,
    ),
  };
}

/** Laisse les effets asynchrones se terminer, puis vérifie que le rendu est stable. */
async function settledSnapshot(container: HTMLElement) {
  await waitFor(() => expect(vi.mocked(fetch)).toHaveBeenCalled());
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
  const first = snapshot(container);
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 30));
  });
  const second = snapshot(container);
  expect(second).toEqual(first);
  return second;
}

describe('Publications — lecture API et repli', () => {
  beforeEach(async () => {
    vi.unstubAllGlobals();
    await i18n.changeLanguage('fr');
  });

  it('mappe chaque publication publiée à l’identique des locales', async () => {
    stubApi('ok');
    const publications = await fetchPublications();
    expect(publications).not.toBeNull();
    expect(publications).toHaveLength(PUBLICATIONS_MOCK.length);

    for (const [index, local] of PUBLICATIONS_MOCK.entries()) {
      const mapped = publications![index];
      expect(mapped.id).toBe(local.id);
      expect(mapped.slug).toEqual(local.slug);
      expect(mapped.title).toEqual(local.title);
      expect(mapped.excerpt).toEqual(local.excerpt);
      expect(mapped.category).toBe(local.category);
      expect(mapped.date).toBe(local.date);
      // Médias simulés : repris du jeu local tant qu'aucun binaire n'est servi.
      expect(mapped.media).toEqual(local.media);
      expect(mapped.coverId).toBe(local.coverId);
      expect(mapped.status).toBe('published');
    }
  });

  it('résout un slug localisé dans les deux langues', async () => {
    stubApi('ok');
    const publication = await fetchPublicationBySlug('exemple-ressources-humaines-video');
    expect(publication?.id).toBe('pub-4');
    expect(publication?.slug.en).toBe('sample-human-resources-video');
    expect(publication?.title.en).toBe(
      'Sample — Human resources: scoping interview (video)',
    );
    expect(publication?.media).toHaveLength(1);
    expect(publication?.media?.[0].type).toBe('video');

    const english = await fetchPublicationBySlug('sample-legal-tax-gallery');
    expect(english?.id).toBe('pub-6');
    expect(english?.slug.fr).toBe('exemple-juridique-fiscal-galerie');
  });

  it('détail : une seule requête réseau pour les deux langues', async () => {
    stubApi('ok');
    vi.mocked(fetch).mockClear();

    const publication = await fetchPublicationBySlug('sample-risk-mapping');

    expect(vi.mocked(fetch)).toHaveBeenCalledTimes(1);
    expect(String(vi.mocked(fetch).mock.calls[0][0])).toContain('lang=all');
    expect(publication?.title).toEqual({
      fr: 'Exemple — Cartographie des risques',
      en: 'Sample — Risk mapping',
    });
  });

  it('retourne null quand l’API est indisponible', async () => {
    stubApi('down');
    await expect(fetchPublications()).resolves.toBeNull();
    await expect(fetchPublicationBySlug('exemple-cartographie-des-risques')).resolves.toBeNull();
  });

  it('retourne null sur une réponse HTTP en erreur', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) } as Response),
      ),
    );
    await expect(fetchPublications()).resolves.toBeNull();
  });

  it('liste : rendu identique avec l’API et avec le repli', async () => {
    stubApi('ok');
    const fromApi = renderRoute('/fr/publications');
    const apiView = await settledSnapshot(fromApi.container);
    fromApi.unmount();
    expect(apiView.text).toContain('Exemple — Juridique et fiscal');

    stubApi('down');
    const fromFallback = renderRoute('/fr/publications');
    const fallbackView = await settledSnapshot(fromFallback.container);
    fromFallback.unmount();

    expect(apiView).toEqual(fallbackView);
  });

  it('détail : rendu identique avec l’API et avec le repli', async () => {
    stubApi('ok');
    const fromApi = renderRoute('/fr/publications/exemple-cartographie-des-risques');
    const apiView = await settledSnapshot(fromApi.container);
    fromApi.unmount();
    expect(apiView.text).toContain('Cartographie des risques');

    stubApi('down');
    const fromFallback = renderRoute('/fr/publications/exemple-cartographie-des-risques');
    const fallbackView = await settledSnapshot(fromFallback.container);
    fromFallback.unmount();

    expect(apiView).toEqual(fallbackView);
  });

  it('catégorie inconnue : la publication reste visible, repli sur la locale', async () => {
    const local = PUBLICATIONS_MOCK.find((pub) => pub.id === 'pub-4');
    // Code retiré du référentiel : la publication ne doit pas disparaître.
    stubApi('ok', (pub) => (pub.id === 'pub-4' ? 'categorie-retiree' : pub.category));
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
    try {
      const publications = await fetchPublications();
      expect(publications).not.toBeNull();
      expect(publications).toHaveLength(PUBLICATIONS_MOCK.length);
      expect(publications?.some((pub) => pub.id === 'pub-4')).toBe(true);
      expect(publications?.find((pub) => pub.id === 'pub-4')?.category).toBe(local?.category);
      expect(warn.mock.calls.map((args) => String(args[0])).join(' ')).toContain(
        'categorie-retiree',
      );
    } finally {
      warn.mockRestore();
    }
  });

  it('catégorie inconnue sans repli local : liste API écartée, jamais amputée', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const lang = new URL(String(input)).searchParams.get('lang') ?? 'fr';
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () =>
            Promise.resolve({
              items: [
                {
                  id: 'aaaaaaaa-0001-4001-8001-000000000001',
                  slug: `publication-hors-referentiel-${lang}`,
                  title: 'Publication hors référentiel',
                  excerpt: null,
                  category_code: 'categorie-retiree',
                  category_unknown: true,
                  published_at: '2026-11-01T00:00:00Z',
                  cover_url: null,
                  is_fallback: false,
                },
              ],
              next_cursor: null,
            }),
        } as Response);
      }),
    );
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
    try {
      // Le repli se fait sur PUBLICATIONS_MOCK entier, pas sur une liste tronquée.
      await expect(fetchPublications()).resolves.toBeNull();
    } finally {
      warn.mockRestore();
    }
  });

  it('détail : slug de l’autre langue redirigé vers le slug canonique', async () => {
    stubApi('ok');
    const view = renderRoute('/fr/publications/sample-risk-mapping');
    await settledSnapshot(view.container);
    expect(view.container.textContent).toContain('Cartographie des risques');
    expect(view.getByTestId('location').textContent).toBe(
      '/fr/publications/exemple-cartographie-des-risques',
    );
    view.unmount();
  });
});

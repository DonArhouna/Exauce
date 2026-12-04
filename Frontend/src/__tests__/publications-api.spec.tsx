import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { I18nextProvider } from 'react-i18next';
import i18n from '@/i18n';
import PublicationsPage from '@/pages/PublicationsPage';
import PublicationDetailPage from '@/pages/PublicationDetailPage';
import { PUBLICATIONS_MOCK } from '@/data/publications.demo';
import { fetchPublicationBySlug, fetchPublications } from '@/services/api/api';
import type { Lang, Publication } from '@/types/content';

/**
 * Publications lues par l'API (`/v1/publications`) avec repli de démonstration
 * en développement. Les charges utiles ci-dessous sont construites à partir des
 * locales : si le mapping ou les pages s'écartent du repli, les tests de parité
 * de rendu échouent.
 */

type Mode = 'ok' | 'down';

function summary(pub: Publication, lang: Lang, categoryCode: string = pub.category ?? '') {
  return {
    id: pub.id,
    slug: pub.slug[lang],
    slugs: { fr: pub.slug.fr, en: pub.slug.en },
    title: pub.title[lang],
    excerpt: pub.excerpt[lang],
    category_code: categoryCode,
    category_unknown: categoryCode === '',
    published_at: `${pub.date}T09:00:00Z`,
    cover_url: null,
    is_fallback: false,
  };
}

/** Élément lié : résumé de la langue demandée + cartes des deux langues. */
function relatedItem(pub: Publication) {
  return {
    ...summary(pub, 'fr'),
    titles: { fr: pub.title.fr, en: pub.title.en },
    excerpts: { fr: pub.excerpt.fr, en: pub.excerpt.en },
  };
}

/** Liées attendues pour une publication : même catégorie, hors elle-même. */
function expectedRelated(pub: Publication) {
  return PUBLICATIONS_MOCK.filter(
    (candidate) => candidate.id !== pub.id && candidate.category === pub.category,
  )
    .slice(0, 3)
    .map(relatedItem);
}

function detailAllLangs(
  pub: Publication,
  categoryCode: string = pub.category ?? '',
  related: unknown[] = expectedRelated(pub),
) {
  return {
    ...summary(pub, 'fr', categoryCode),
    body: { value: pub.body?.fr ?? '', is_fallback: false },
    author_name: pub.author ?? null,
    titles: { fr: pub.title.fr, en: pub.title.en },
    bodies: { fr: pub.body?.fr ?? '', en: pub.body?.en ?? '' },
    excerpts: { fr: pub.excerpt.fr, en: pub.excerpt.en },
    authors: pub.author ? { fr: pub.author, en: pub.author } : {},
    related,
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
                summary(pub, loc, categoryCode ? categoryCode(pub) : (pub.category ?? '')),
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
      const code = categoryCode ? categoryCode(found) : (found.category ?? '');
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve(detailAllLangs(found, code)),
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

/** Badges « Exemple » : marque des contenus de démonstration. */
function sampleBadges(container: HTMLElement) {
  return Array.from(container.querySelectorAll('span')).filter(
    (span) => span.textContent?.trim() === 'Exemple',
  ).length;
}

/** Laisse les effets asynchrones se terminer, puis vérifie que le rendu est stable. */
async function settledSnapshot(container: HTMLElement) {
  await waitFor(() => expect(vi.mocked(fetch)).toHaveBeenCalled());
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
  const first = snapshot(container);
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 50));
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
    const publications = await fetchPublications({ lang: 'fr' });
    expect(publications).not.toBeNull();
    expect(publications).toHaveLength(PUBLICATIONS_MOCK.length);

    for (const [index, local] of PUBLICATIONS_MOCK.entries()) {
      const mapped = publications![index];
      expect(mapped.id).toBe(local.id);
      expect(mapped.slug).toEqual(local.slug);
      // Liste mono-langue : le texte servi est celui de la langue demandée.
      expect(mapped.title.fr).toBe(local.title.fr);
      expect(mapped.excerpt.fr).toBe(local.excerpt.fr);
      expect(mapped.category).toBe(local.category);
      expect(mapped.date).toBe(local.date);
      // Médias simulés : repris du jeu local tant qu'aucun binaire n'est servi.
      expect(mapped.media).toEqual(local.media);
      expect(mapped.coverId).toBe(local.coverId);
      expect(mapped.status).toBe('published');
    }
  });

  it('liste : une seule requête, slugs des deux langues par élément', async () => {
    stubApi('ok');
    vi.mocked(fetch).mockClear();

    const publications = await fetchPublications({ lang: 'en' });

    expect(vi.mocked(fetch)).toHaveBeenCalledTimes(1);
    expect(String(vi.mocked(fetch).mock.calls[0][0])).toContain('lang=en');
    for (const [index, local] of PUBLICATIONS_MOCK.entries()) {
      // Sans second appel, le sélecteur de langue et hreflang disposent des
      // deux slugs — et le texte affiché est bien celui de la langue demandée.
      expect(publications?.[index].slug).toEqual(local.slug);
      expect(publications?.[index].title.en).toBe(local.title.en);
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

  it('détail : les liées viennent de l’API, plus du jeu local', async () => {
    // Cartes fabriquées côté API : aucune ne correspond à une publication de
    // démonstration, preuve que le bloc ne sort pas du jeu local.
    const cards = ['pub-3', 'pub-5', 'pub-6'].map((id, index) => {
      const local = PUBLICATIONS_MOCK.find((item) => item.id === id)!;
      return {
        ...summary(local, 'fr'),
        id: `api-related-${index}`,
        slug: `api-related-${index}-fr`,
        slugs: { fr: `api-related-${index}-fr`, en: `api-related-${index}-en` },
        titles: { fr: `Liée API ${index}`, en: `API related ${index}` },
        excerpts: { fr: `Résumé lié ${index}`, en: `Related excerpt ${index}` },
      };
    });
    const current = PUBLICATIONS_MOCK.find((item) => item.id === 'pub-2')!;
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve(detailAllLangs(current, 'audit', cards)),
        } as Response),
      ),
    );

    const publication = await fetchPublicationBySlug('exemple-cartographie-des-risques');
    expect(publication?.related?.map((item) => item.id)).toEqual([
      'api-related-0',
      'api-related-1',
      'api-related-2',
    ]);
    // Cartes par langue : le bloc lié reste lisible en FR comme en EN.
    expect(publication?.related?.[0].title).toEqual({
      fr: 'Liée API 0',
      en: 'API related 0',
    });
    expect(publication?.related?.[0].slug).toEqual({
      fr: 'api-related-0-fr',
      en: 'api-related-0-en',
    });

    const view = renderRoute('/fr/publications/exemple-cartographie-des-risques');
    await waitFor(() => expect(view.container.textContent).toContain('Liée API 0'));
    expect(view.container.textContent).not.toContain('Exemple — Reporting financier');
    view.unmount();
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

  it('retourne null sur une réponse invalide', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve({ items: [{ id: 42 }] }),
        } as Response),
      ),
    );
    await expect(fetchPublications()).resolves.toBeNull();
  });

  it('liste : rendu API sans badge « Exemple », repli local avec', async () => {
    stubApi('ok');
    const fromApi = renderRoute('/fr/publications');
    const apiView = await settledSnapshot(fromApi.container);
    const apiBadges = sampleBadges(fromApi.container);
    fromApi.unmount();
    expect(apiView.text).toContain('Exemple — Juridique et fiscal');
    expect(apiBadges).toBe(0);

    stubApi('down');
    const fromFallback = renderRoute('/fr/publications');
    const fallbackView = await settledSnapshot(fromFallback.container);
    const fallbackBadges = sampleBadges(fromFallback.container);
    fromFallback.unmount();

    // Le repli garde les mêmes cartes, plus la marque « Exemple » sur chacune.
    expect(fallbackView.text).toContain('Exemple — Juridique et fiscal');
    const hrefs = (view: { links: string[] }) => view.links.map((link) => link.split('|')[0]);
    expect(hrefs(fallbackView)).toEqual(hrefs(apiView));
    // 6 cartes par page (décision design 2026-12-04) : six marques « Exemple ».
    expect(fallbackBadges).toBe(6);
  });

  it('catégorie inconnue : la publication reste visible avec les autres', async () => {
    // Code retiré du référentiel : la publication ne doit ni disparaître ni
    // changer de catégorie — elle s'affiche sans pastille (« Non classé »).
    stubApi('ok', (pub) => (pub.id === 'pub-4' ? 'categorie-retiree' : (pub.category ?? '')));
    const publications = await fetchPublications({ lang: 'fr' });
    expect(publications).not.toBeNull();
    expect(publications).toHaveLength(PUBLICATIONS_MOCK.length);
    expect(publications?.find((pub) => pub.id === 'pub-4')?.category).toBeNull();

    const view = renderRoute('/fr/publications');
    await waitFor(() =>
      expect(view.container.textContent).toContain('Ressources humaines : entretien de cadrage'),
    );
    expect(view.container.textContent).toContain('Non classé');
    // Les autres publications de la page restent là.
    expect(view.container.textContent).toContain('Systèmes d’information : galerie commentée');
    view.unmount();
  });

  it('détail : rendu API sans badge « Exemple », repli local avec', async () => {
    stubApi('ok');
    const fromApi = renderRoute('/fr/publications/exemple-cartographie-des-risques');
    const apiView = await settledSnapshot(fromApi.container);
    const apiBadges = sampleBadges(fromApi.container);
    fromApi.unmount();
    expect(apiView.text).toContain('Cartographie des risques');
    expect(apiBadges).toBe(0);

    stubApi('down');
    const fromFallback = renderRoute('/fr/publications/exemple-cartographie-des-risques');
    const fallbackView = await settledSnapshot(fromFallback.container);
    const fallbackBadges = sampleBadges(fromFallback.container);
    fromFallback.unmount();

    expect(fallbackView.text).toContain('Cartographie des risques');
    expect(fallbackBadges).toBe(1);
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

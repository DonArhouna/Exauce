import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchPublicationBySlug, fetchPublications } from '@/services/api/api';
import { PUBLICATIONS_MOCK } from '@/data/publications.demo';
import fixtures from './fixtures/publications.json';

/**
 * Publications lues sur une **réponse API enregistrée** (figée), en plus de la
 * comparaison au jeu local (`publications-api.spec.tsx`) : les identifiants,
 * dates, slugs et textes viennent du contrat, pas du module de démo. Les médias
 * restent simulés (aucun binaire n'est servi).
 */

const RECORDED = fixtures.list;

function jsonResponse(payload: unknown): Response {
  return {
    ok: true,
    status: 200,
    json: () => Promise.resolve(payload),
  } as Response;
}

function notFound(): Response {
  return { ok: false, status: 404, json: () => Promise.resolve({}) } as Response;
}

function stubRecordedApi() {
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL) => {
      const url = new URL(String(input));
      const lang = url.searchParams.get('lang') ?? 'fr';
      const detail = url.pathname.match(/\/v1\/publications\/([^/]+)$/);
      if (detail) {
        const slug = decodeURIComponent(detail[1]);
        // Le backend résout le slug dans n'importe quelle langue publiée.
        const recordedSlugs = Object.values(fixtures.detail.response.slugs);
        if (lang === 'all' && recordedSlugs.includes(slug)) {
          return Promise.resolve(jsonResponse(fixtures.detail.response));
        }
        return Promise.resolve(notFound());
      }
      if (!url.pathname.endsWith('/v1/publications')) return Promise.resolve(notFound());
      const payload = RECORDED[lang as 'fr' | 'en'];
      return Promise.resolve(payload ? jsonResponse(payload) : notFound());
    }),
  );
}

describe('Publications — réponse API enregistrée', () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
    stubRecordedApi();
  });

  it('liste : une seule requête, identifiants, slugs, catégories et dates', async () => {
    vi.mocked(fetch).mockClear();

    const publications = await fetchPublications({ lang: 'fr' });

    expect(vi.mocked(fetch)).toHaveBeenCalledTimes(1);
    expect(String(vi.mocked(fetch).mock.calls[0][0])).toContain('lang=fr');
    expect(publications).toHaveLength(RECORDED.fr.items.length);
    expect(
      publications?.map((pub) => ({
        id: pub.id,
        slugFr: pub.slug.fr,
        slugEn: pub.slug.en,
        titleFr: pub.title.fr,
        category: pub.category,
        date: pub.date,
        status: pub.status,
      })),
    ).toEqual(
      RECORDED.fr.items.map((item) => ({
        id: item.id,
        slugFr: item.slug,
        slugEn: item.slugs.en,
        titleFr: item.title,
        category: item.category_code,
        date: item.published_at.slice(0, 10),
        status: 'published',
      })),
    );
  });

  it('liste : la langue demandée fait foi, sans second appel', async () => {
    const publications = await fetchPublications({ lang: 'en' });
    const english = new Map(RECORDED.en.items.map((item) => [item.id, item]));

    for (const pub of publications ?? []) {
      const recorded = english.get(pub.id);
      expect(pub.slug.en).toBe(recorded?.slug);
      expect(pub.slug.fr).toBe(recorded?.slugs.fr);
      expect(pub.title.en).toBe(recorded?.title);
      expect(pub.excerpt.en).toBe(recorded?.excerpt);
      // Médias simulés : repris du jeu local quand un slug y correspond
      // (`sample-risk-mapping` est aussi le slug EN d'une démo).
      expect(pub.media).toEqual(
        PUBLICATIONS_MOCK.find((candidate) => candidate.slug.en === pub.slug.en)?.media ?? [],
      );
    }
  });

  it('liste : une catégorie hors référentiel reste visible, sans pastille', async () => {
    const payload = {
      items: RECORDED.fr.items.map((item, index) =>
        index === 0 ? { ...item, category_code: 'categorie-retiree' } : item,
      ),
      next_cursor: null,
    };
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve(jsonResponse(payload))),
    );

    const publications = await fetchPublications({ lang: 'fr' });
    expect(publications).toHaveLength(RECORDED.fr.items.length);
    expect(publications?.[0].category).toBeNull();
    expect(publications?.slice(1).every((pub) => pub.category !== null)).toBe(true);
  });

  it('détail : une seule requête, deux langues complètes', async () => {
    vi.mocked(fetch).mockClear();

    const publication = await fetchPublicationBySlug(fixtures.detail.slug);
    const recorded = fixtures.detail.response;

    expect(vi.mocked(fetch)).toHaveBeenCalledTimes(1);
    expect(String(vi.mocked(fetch).mock.calls[0][0])).toContain('lang=all');

    expect(publication?.id).toBe(recorded.id);
    expect(publication?.slug).toEqual(recorded.slugs);
    expect(publication?.title).toEqual(recorded.titles);
    expect(publication?.excerpt).toEqual(recorded.excerpts);
    expect(publication?.body).toEqual(recorded.bodies);
    expect(publication?.author).toBe(recorded.author_name);
    expect(publication?.category).toBe(recorded.category_code);
    expect(publication?.date).toBe(recorded.published_at.slice(0, 10));
  });

  it('détail : le slug français enregistré retrouve les deux langues', async () => {
    const publication = await fetchPublicationBySlug(fixtures.detail.response.slugs.fr);
    expect(publication?.slug.en).toBe(fixtures.detail.response.slugs.en);
    expect(publication?.title.en).toBe(fixtures.detail.response.titles.en);
  });

  it('détail : 404 sur un slug inconnu, la page garde son repli', async () => {
    await expect(fetchPublicationBySlug('publication-absente')).resolves.toBeNull();
  });
});

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchPartners } from '@/services/api/api';

describe('fetchPartners - lecture API avec repli', () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
  });

  it('mappe les données de l’API vers le format Partner', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve({
          ok: true,
          status: 200,
          json: () =>
            Promise.resolve({
              items: [
                {
                  id: '11111111-1111-1111-1111-111111111111',
                  code: 'p1',
                  logo_media_id: null,
                  website_url: null,
                  position: 1,
                  is_active: true,
                  translations: {
                    fr: { name: 'Partenaire API', description: 'Desc API' },
                    en: { name: 'API Partner', description: 'API Desc' },
                  },
                },
              ],
            }),
        } as Response),
      ),
    );
    const partners = await fetchPartners('fr');
    expect(partners).toHaveLength(1);
    const p = partners![0];
    expect(p.id).toBe('11111111-1111-1111-1111-111111111111');
    expect(p.name).toBe('Partenaire API');
    expect(p.description.fr).toBe('Desc API');
    expect(p.description.en).toBe('API Desc');
    expect(p.url).toBeUndefined();
  });

  it('retourne null quand l’API est indisponible (repli)', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new TypeError('réseau'))));
    const partners = await fetchPartners('fr');
    expect(partners).toBeNull();
  });

  it('retourne null sur une réponse HTTP en erreur', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve({
          ok: false,
          status: 500,
          json: () => Promise.resolve({}),
        } as Response),
      ),
    );
    const partners = await fetchPartners('fr');
    expect(partners).toBeNull();
  });
});

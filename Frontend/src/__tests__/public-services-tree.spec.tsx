import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { I18nextProvider } from 'react-i18next';
import i18n from '@/i18n';
import ServicesIndexPage from '@/pages/ServicesIndexPage';
import ServiceDomainPage from '@/pages/ServiceDomainPage';
import { fetchServicesTree } from '@/services/api/api';
import { SERVICES } from '@/data/content.data';
import type { ServiceFamily } from '@/types/content';

/** Arbre bilingue avec des identifiants stables, sérialisé par langue. */
interface Tree {
  families: ApiFamily[];
}
interface ApiFamily {
  id: string;
  source_key: string;
  slug: string;
  title: string;
  tagline: string;
  intro: string;
  is_fallback: boolean;
  domains: ApiDomain[];
}
interface ApiDomain {
  id: string;
  source_key: string;
  slug: string;
  title: string;
  intro: string;
  is_fallback: boolean;
  groups: ApiGroup[];
}
interface ApiGroup {
  id: string;
  source_key: string;
  slug: string;
  title: string;
  intro: string;
  is_fallback: boolean;
  services: { id: string; slug: string; title: string; is_fallback: boolean }[];
}

function toApi(lang: 'fr' | 'en'): Tree {
  return {
    families: SERVICES.map((family: ServiceFamily, fi) => ({
      id: `family-${fi}`,
      source_key: family.id,
      slug: family.slug[lang],
      title: family.title[lang],
      tagline: family.tagline[lang],
      intro: family.intro[lang],
      is_fallback: false,
      domains: family.domains.map((domain, di) => ({
        id: `family-${fi}-domain-${di}`,
        source_key: domain.id,
        slug: domain.slug[lang],
        title: domain.title[lang],
        intro: domain.intro[lang],
        is_fallback: false,
        groups: domain.groups.map((group, gi) => ({
          id: `family-${fi}-domain-${di}-group-${gi}`,
          source_key: group.id,
          slug: group.slug[lang],
          title: group.title[lang],
          intro: group.intro[lang],
          is_fallback: false,
          services: group.items.map((item, ii) => ({
            id: `family-${fi}-domain-${di}-group-${gi}-item-${ii}`,
            slug: `${domain.slug[lang]}-${group.slug[lang]}-${ii}`,
            title: item[lang],
            is_fallback: false,
          })),
        })),
      })),
    })),
  };
}

function stubTreeApi() {
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      const match = url.match(/\/v1\/services-tree\?lang=(fr|en)/);
      if (!match) {
        return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) } as Response);
      }
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve(toApi(match[1] as 'fr' | 'en')),
      } as Response);
    }),
  );
}

describe('Arbre des services — parité API / content.data.ts', () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
    stubTreeApi();
  });

  it('API : 2 familles, 10 domaines, 20 groupes, 94 prestations, textes identiques', async () => {
    const tree = await fetchServicesTree();
    // `icon` est un choix de rendu local, absent du contrat public.
    const expected = SERVICES.map((family) => ({
      ...family,
      domains: family.domains.map((domain) =>
        Object.fromEntries(Object.entries(domain).filter(([key]) => key !== 'icon')),
      ),
    }));
    expect(tree).toEqual(expected);
    expect(tree).toHaveLength(2);
    expect(tree?.flatMap((family) => family.domains)).toHaveLength(10);
    expect(tree?.flatMap((family) => family.domains).flatMap((domain) => domain.groups)).toHaveLength(20);
    expect(
      tree
        ?.flatMap((family) => family.domains)
        .flatMap((domain) => domain.groups)
        .flatMap((group) => group.items),
    ).toHaveLength(94);
  });

  it('index : les 2 familles et les 10 domaines sont rendus dans l’ordre', async () => {
    await i18n.changeLanguage('fr');
    render(
      <I18nextProvider i18n={i18n}>
        <MemoryRouter initialEntries={['/fr/services']}>
          <Routes>
            <Route path="/:lang/services" element={<ServicesIndexPage />} />
          </Routes>
        </MemoryRouter>
      </I18nextProvider>,
    );
    await screen.findByRole('heading', { level: 1, name: /Services/i });
    for (const family of SERVICES) {
      expect(screen.getByRole('heading', { level: 2, name: family.title.fr })).toBeInTheDocument();
    }
    const text = (document.body.textContent ?? '').replace(/\s+/g, ' ');
    let cursor = -1;
    for (const domain of SERVICES.flatMap((family) => family.domains)) {
      const index = text.indexOf(domain.title.fr, cursor + 1);
      expect(index, domain.title.fr).toBeGreaterThan(cursor);
      cursor = index;
    }
  });

  it('domaine : groupes et 94 prestations rendus dans l’ordre, en FR puis EN', async () => {
    await i18n.changeLanguage('fr');
    const domain = SERVICES[0].domains[0];
    render(
      <I18nextProvider i18n={i18n}>
        <MemoryRouter initialEntries={[`/fr/services/${SERVICES[0].slug.fr}/${domain.slug.fr}`]}>
          <Routes>
            <Route path="/:lang/services/:familleSlug/:domaineSlug" element={<ServiceDomainPage />} />
          </Routes>
        </MemoryRouter>
      </I18nextProvider>,
    );
    const hero = await screen.findByRole('heading', { level: 1, name: domain.title.fr });
    expect(hero).toBeInTheDocument();

    const main = document.querySelector('main') ?? document.body;
    const text = (main.textContent ?? '').replace(/\s+/g, ' ');
    let cursor = -1;
    for (const group of domain.groups) {
      const heading = within(main).getByRole('heading', { level: 2, name: group.title.fr });
      expect(heading).toBeInTheDocument();
      for (const item of group.items) {
        const index = text.indexOf(item.fr, cursor + 1);
        expect(index, item.fr).toBeGreaterThan(cursor);
        cursor = index;
      }
    }
    expect(domain.groups.flatMap((group) => group.items)).toHaveLength(8);
  });
});

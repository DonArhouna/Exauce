import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { I18nextProvider } from 'react-i18next';
import i18n from '@/i18n';
import HomePage from '@/pages/HomePage';

const apiBase = 'http://localhost:8000/api';

function mockFetch(response: unknown, status = 200) {
  vi.stubGlobal(
    'fetch',
    vi.fn(() =>
      Promise.resolve({
        ok: status === 200,
        status,
        json: () => Promise.resolve(response),
      } as Response),
    ),
  );
}

describe('API - fetchPage', () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
  });

  it('retourne le détail de page depuis l’API', async () => {
    mockFetch(
      {
        id: '11111111-1111-1111-1111-111111111111',
        page_key: 'home',
        status: 'published',
        revision: 3,
        titles: { fr: 'Accueil EXAUCE', en: 'EXAUCE Home' },
        sections: [],
      },
    );
    const { fetchPage } = await import('@/services/api/api');
    const page = await fetchPage('home', 'fr');
    expect(page).toMatchObject({
      page_key: 'home',
      titles: { fr: 'Accueil EXAUCE', en: 'EXAUCE Home' },
      revision: 3,
    });
    expect(globalThis.fetch).toHaveBeenCalledWith(
      `${apiBase}/v1/pages/home?lang=fr`,
      expect.objectContaining({ headers: expect.objectContaining({ Accept: 'application/json' }) }),
    );
  });

  it('retourne null quand l’API est indisponible (repli locales)', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new TypeError('réseau'))));
    const { fetchPage } = await import('@/services/api/api');
    const page = await fetchPage('home', 'fr');
    expect(page).toBeNull();
  });

  it('retourne null sur une réponse HTTP en erreur', async () => {
    mockFetch({ detail: 'Page introuvable' }, 404);
    const { fetchPage } = await import('@/services/api/api');
    const page = await fetchPage('home', 'fr');
    expect(page).toBeNull();
  });
});

describe('Page d’accueil - lecture API avec repli sur les locales', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('fr');
    vi.unstubAllGlobals();
  });

  it('rend les sections locales quand l’API est indisponible (repli)', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new TypeError('réseau'))));
    render(
      <I18nextProvider i18n={i18n}>
        <MemoryRouter initialEntries={['/']}>
          <Routes>
            <Route path="/" element={<HomePage />} />
          </Routes>
        </MemoryRouter>
      </I18nextProvider>,
    );

    // Les sections locales (i18n + content.data.ts) s’affichent en repli.
    await waitFor(() =>
      expect(screen.getByRole('heading', { level: 1, name: /EXAUCE/i })).toBeInTheDocument(),
    );
    // Le titre du document reflète les locales (repli), pas l’API.
    await waitFor(() => expect(document.title).toBe(i18n.t('meta.homeTitle')));
    // Pas de provenance API (repli silencieux).
    expect(screen.queryByText(/Contenu éditorial depuis l'API/)).not.toBeInTheDocument();
  });

  it('rend les sections publiées de l’API, champ par champ', async () => {
    mockFetch({
      id: '11111111-1111-1111-1111-111111111111',
      page_key: 'home',
      status: 'published',
      revision: 5,
      titles: { fr: 'Accueil EXAUCE', en: 'EXAUCE Home' },
      sections: [
        {
          section_type: 'hero',
          data: {
            fr: {
              brand_line1: 'MARQUE API',
              brand_line2: 'Conseils API',
              subtitle: 'Sous-titre API',
            },
          },
        },
        {
          section_type: 'trust_bar',
          data: { fr: { items: [{ key: 'onecca', text: 'Texte ONECCA API' }] } },
        },
        {
          section_type: 'stats',
          data: {
            fr: {
              kicker: 'Chiffres API',
              items: [{ key: 'domains', label: 'Domaines API' }],
            },
          },
        },
        {
          section_type: 'cta',
          data: { fr: { title: 'CTA API', text: 'Texte CTA API', secondary_label: 'Contact API' } },
        },
      ],
    });
    render(
      <I18nextProvider i18n={i18n}>
        <MemoryRouter initialEntries={['/']}>
          <Routes>
            <Route path="/" element={<HomePage />} />
          </Routes>
        </MemoryRouter>
      </I18nextProvider>,
    );

    await waitFor(() =>
      expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('MARQUE API Conseils API'),
    );
    expect(screen.getByText('Sous-titre API')).toBeInTheDocument();
    expect(screen.getByText('Texte ONECCA API')).toBeInTheDocument();
    expect(screen.getByText('Chiffres API')).toBeInTheDocument();
    expect(screen.getByText('Domaines API')).toBeInTheDocument();
    expect(screen.getByText('CTA API')).toBeInTheDocument();
    expect(screen.getByText('Contact API')).toBeInTheDocument();
    // Les champs non publiés gardent les locales.
    expect(screen.getByText(i18n.t('home.trust.uemoa'))).toBeInTheDocument();
    expect(screen.getByText(i18n.t('home.statsSectors'))).toBeInTheDocument();
  });

  it('retombe sur le SEO quand la page n’a pas de titre éditorial', async () => {
    mockFetch({
      id: '11111111-1111-1111-1111-111111111111',
      page_key: 'home',
      status: 'published',
      revision: 2,
      title: { value: '', is_fallback: false },
      titles: { fr: '', en: '' },
      seo_title: { fr: 'SEO API de l’accueil', en: 'API home SEO' },
      seo_description: { fr: 'Description SEO API', en: 'API SEO description' },
      sections: [],
    });
    render(
      <I18nextProvider i18n={i18n}>
        <MemoryRouter initialEntries={['/']}>
          <Routes>
            <Route path="/" element={<HomePage />} />
          </Routes>
        </MemoryRouter>
      </I18nextProvider>,
    );

    await waitFor(() => expect(document.title).toBe('SEO API de l’accueil'));
    expect(
      document.head.querySelector('meta[name="description"]')?.getAttribute('content'),
    ).toBe('Description SEO API');
    expect(
      document.head.querySelector('meta[property="og:title"]')?.getAttribute('content'),
    ).toBe('SEO API de l’accueil');
    expect(
      document.head.querySelector('meta[property="og:description"]')?.getAttribute('content'),
    ).toBe('Description SEO API');
  });

  it('garde les locales pour une section absente de la réponse', async () => {
    mockFetch({
      id: '11111111-1111-1111-1111-111111111111',
      page_key: 'home',
      status: 'published',
      revision: 1,
      titles: { fr: 'Accueil EXAUCE' },
      sections: [],
    });
    render(
      <I18nextProvider i18n={i18n}>
        <MemoryRouter initialEntries={['/']}>
          <Routes>
            <Route path="/" element={<HomePage />} />
          </Routes>
        </MemoryRouter>
      </I18nextProvider>,
    );

    await waitFor(() =>
      expect(screen.getByRole('heading', { level: 1, name: /EXAUCE/i })).toBeInTheDocument(),
    );
    expect(screen.getByText(i18n.t('home.ctaTitle'))).toBeInTheDocument();
    expect(screen.getByText(i18n.t('home.domainsTitle'))).toBeInTheDocument();
  });

  it('rend le titre et la révision de l’API quand elle répond', async () => {
    mockFetch(
      {
        id: '11111111-1111-1111-1111-111111111111',
        page_key: 'home',
        status: 'published',
        revision: 5,
        titles: { fr: 'Accueil EXAUCE', en: 'EXAUCE Home' },
        sections: [],
      },
    );
    render(
      <I18nextProvider i18n={i18n}>
        <MemoryRouter initialEntries={['/']}>
          <Routes>
            <Route path="/" element={<HomePage />} />
          </Routes>
        </MemoryRouter>
      </I18nextProvider>,
    );

    // La provenance API s’affiche avec la révision renvoyée.
    await waitFor(() =>
      expect(screen.getByText(/Contenu éditorial depuis l'API/)).toBeInTheDocument(),
    );
    expect(screen.getByText(/révision 5/)).toBeInTheDocument();
    // Le titre du document reflète l’API.
    await waitFor(() => expect(document.title).toBe('Accueil EXAUCE'));
  });
});

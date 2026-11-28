import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { I18nextProvider } from 'react-i18next';
import i18n from '@/i18n';
import { Page } from '@/components/layout/Page';

function mockFetch(response: unknown) {
  vi.stubGlobal(
    'fetch',
    vi.fn(() =>
      Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve(response),
      } as Response),
    ),
  );
}

function renderPage() {
  return render(
    <I18nextProvider i18n={i18n}>
      <MemoryRouter initialEntries={['/fr/a-propos']}>
        <Page pageKey="about" title="Titre local" description="Description locale">
          <p>contenu</p>
        </Page>
      </MemoryRouter>
    </I18nextProvider>,
  );
}

describe('Page — SEO publié (seo_title / seo_description)', () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
  });

  it('alimente title, description, og:title et og:description depuis l’API', async () => {
    mockFetch({
      page_key: 'about',
      seo_title: { fr: 'SEO à propos', en: 'About SEO' },
      seo_description: { fr: 'Description à propos', en: 'About description' },
      titles: { fr: 'Titre publié', en: 'Published title' },
    });
    renderPage();

    await waitFor(() => expect(document.title).toBe('SEO à propos'));
    const meta = (selector: string) =>
      document.head.querySelector(selector)?.getAttribute('content');
    expect(meta('meta[name="description"]')).toBe('Description à propos');
    expect(meta('meta[property="og:title"]')).toBe('SEO à propos');
    expect(meta('meta[property="og:description"]')).toBe('Description à propos');
  });

  it('garde les locales quand l’API est indisponible', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new TypeError('réseau'))));
    renderPage();

    await waitFor(() => expect(document.title).toBe('Titre local'));
    const meta = (selector: string) =>
      document.head.querySelector(selector)?.getAttribute('content');
    expect(meta('meta[name="description"]')).toBe('Description locale');
    expect(meta('meta[property="og:title"]')).toBe('Titre local');
  });
});

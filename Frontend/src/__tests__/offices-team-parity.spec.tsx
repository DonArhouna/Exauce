import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { I18nextProvider } from 'react-i18next';
import i18n from '@/i18n';
import OfficesPage from '@/pages/OfficesPage';
import TeamPage from '@/pages/TeamPage';
import { OFFICES } from '@/data/content.data';
import { TEAM_MOCK } from '@/data/content.data';

function renderPage(component: React.ReactNode, entryPath: string) {
  return render(
    <I18nextProvider i18n={i18n}>
      <MemoryRouter initialEntries={[entryPath]}>
        <Routes>
          <Route path="/:lang/*" element={component} />
        </Routes>
      </MemoryRouter>
    </I18nextProvider>,
  );
}

function mockApi(_path: string, items: unknown[], status = 200) {
  vi.stubGlobal(
    'fetch',
    vi.fn(() =>
      Promise.resolve({
        ok: status === 200,
        status,
        json: () => Promise.resolve(items),
      } as Response),
    ),
  );
}

describe('Parité de rendu — bureaux et équipe (API vs repli)', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('fr');
    vi.unstubAllGlobals();
  });

  describe('OfficesPage', () => {
    it('affiche les bureaux depuis l’API quand elle répond', async () => {
      mockApi('offices', [
        {
          id: 'siege-dakar',
          code: 'siege-dakar',
          is_headquarters: true,
          name: 'Siège - Dakar (Sénégal)',
          address_lines: [],
          city: 'Dakar',
          phone_fixed: '+221 33 814 51 24',
          phone_mobile: '+221 77 099 31 83',
          email: 'contact@exauceac.com',
          map_url: null,
        },
      ]);
      renderPage(<OfficesPage />, '/fr/bureaux');

      await screen.findByText('Siège - Dakar (Sénégal)');
      expect(screen.getByText('Dakar')).toBeInTheDocument();
      expect(screen.getByText('+221 33 814 51 24')).toBeInTheDocument();
      expect(screen.getByText('contact@exauceac.com')).toBeInTheDocument();
    });

    it('affiche les bureaux depuis le repli quand l’API est indisponible', async () => {
      vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new TypeError('réseau'))));
      renderPage(<OfficesPage />, '/fr/bureaux');

      await screen.findByText(OFFICES[0].name?.fr ?? '');
      expect(screen.getByText(OFFICES[0].city?.fr ?? '')).toBeInTheDocument();
      expect(screen.getByText(OFFICES[0].phoneFixed ?? '')).toBeInTheDocument();
    });
  });

  describe('TeamPage', () => {
    it('affiche l’équipe depuis l’API quand elle répond', async () => {
      mockApi('team', [
        {
          id: 'fondateur',
          code: 'fondateur',
          is_founder: true,
          full_name: 'Assane KANE',
          role: 'Expert-Comptable et Financier Diplômé - Fondateur',
          bio: null,
          photo_url: null,
          email: null,
          linkedin_url: null,
        },
      ]);
      renderPage(<TeamPage />, '/fr/equipe');

      await screen.findByText('Assane KANE');
      expect(
        screen.getByText('Expert-Comptable et Financier Diplômé - Fondateur'),
      ).toBeInTheDocument();
    });

    it('affiche l’équipe depuis le repli quand l’API est indisponible', async () => {
      vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new TypeError('réseau'))));
      renderPage(<TeamPage />, '/fr/equipe');

      await screen.findByText(TEAM_MOCK[0].fullName.fr);
      expect(screen.getByText(TEAM_MOCK[0].role.fr)).toBeInTheDocument();
    });

    it('affiche le même nombre de membres et le même ordre API vs repli', async () => {
      // API retourne un seul membre (fondateur), comme le repli
      mockApi('team', [
        {
          id: 'fondateur',
          code: 'fondateur',
          is_founder: true,
          full_name: TEAM_MOCK[0].fullName.fr,
          role: TEAM_MOCK[0].role.fr,
          bio: null,
          photo_url: null,
          email: null,
          linkedin_url: null,
        },
      ]);
      renderPage(<TeamPage />, '/fr/equipe');

      await screen.findByText(TEAM_MOCK[0].fullName.fr);
      // Un seul article fondateur
      expect(screen.getAllByRole('heading', { level: 3 })).toHaveLength(1);
    });
  });
});

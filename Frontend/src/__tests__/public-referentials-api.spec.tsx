import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { I18nextProvider } from 'react-i18next';
import i18n from '@/i18n';
import SectorsPage from '@/pages/SectorsPage';
import {
  fetchInterventions,
  fetchOffices,
  fetchSectors,
  fetchTeam,
} from '@/services/api/api';
import { INTERVENTIONS, OFFICES, SECTORS, TEAM_MOCK } from '@/data/content.data';
import fixtures from './fixtures/public-referentials.json';

interface Payload {
  fr: unknown[];
  en: unknown[];
}

const API_PATHS: Record<string, Payload> = {
  sectors: fixtures.sectors,
  'intervention-types': fixtures.interventions,
  offices: fixtures.offices,
  team: fixtures.team,
};

function stubPublicApi() {
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      const match = url.match(/\/v1\/([^?]+)\?lang=(fr|en)/);
      const payload = match ? API_PATHS[match[1]] : undefined;
      if (!payload) {
        return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) } as Response);
      }
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve(payload[match![2] as 'fr' | 'en']),
      } as Response);
    }),
  );
}

describe('Référentiels publics — parité API / content.data.ts', () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
    stubPublicApi();
  });

  it('secteurs : mêmes textes, même ordre et mêmes sous-catégories', async () => {
    const sectors = await fetchSectors();
    expect(sectors).toEqual(SECTORS);
    expect(sectors?.map((sector) => sector.id)).toEqual(['public', 'prive', 'non-gouvernemental']);
    expect(sectors?.map((sector) => sector.categories.length)).toEqual([3, 2, 4]);
  });

  it('interventions : mêmes volets, même ordre', async () => {
    const interventions = await fetchInterventions();
    expect(interventions).toEqual(INTERVENTIONS);
    expect(interventions?.map((item) => item.id)).toEqual(['recurrentes', 'ponctuelles']);
  });

  it('bureaux : mêmes coordonnées et même ordre', async () => {
    const offices = await fetchOffices();
    expect(
      offices?.map(({ isHeadquarters, name, city, phoneFixed, phoneMobile, email }) => ({
        isHeadquarters,
        name,
        city,
        phoneFixed,
        phoneMobile,
        email,
      })),
    ).toEqual(
      OFFICES.map(({ isHeadquarters, name, city, phoneFixed, phoneMobile, email }) => ({
        isHeadquarters,
        name,
        city,
        phoneFixed,
        phoneMobile,
        email,
      })),
    );
  });

  it('équipe : fondateur, nom et rôle identiques', async () => {
    const team = await fetchTeam();
    expect(team).toEqual(TEAM_MOCK);
  });

  it('secteurs : numérotation 01/02/03 puis 1.1 à 3.4, dans l’ordre', async () => {
    await i18n.changeLanguage('fr');
    render(
      <I18nextProvider i18n={i18n}>
        <MemoryRouter initialEntries={['/fr/secteurs']}>
          <Routes>
            <Route path="/:lang/secteurs" element={<SectorsPage />} />
          </Routes>
        </MemoryRouter>
      </I18nextProvider>,
    );
    await screen.findByRole('heading', { level: 1, name: /Secteurs/i });
    const text = (document.body.textContent ?? '').replace(/\s+/g, ' ');
    const numbering = ['01', '1.1', '1.2', '1.3', '02', '2.1', '2.2', '03', '3.1', '3.2', '3.3', '3.4'];
    let cursor = -1;
    for (const marker of numbering) {
      const index = text.indexOf(marker, cursor + 1);
      expect(index, marker).toBeGreaterThan(cursor);
      cursor = index;
    }
  });
});

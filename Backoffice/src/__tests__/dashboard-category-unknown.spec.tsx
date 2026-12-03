import { screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { resetMockBackend } from '@/services/api/mock/db';
import { renderApp, signIn } from './harness';

/**
 * `category_unknown_count` est optionnel dans le contrat : son absence vaut 0.
 * Le Backoffice ne doit donc afficher l'alerte que si le compteur est positif,
 * sans dépendre d'un backend à jour.
 */
const state = vi.hoisted(() => ({ categoryUnknown: null as number | null }));

vi.mock('@/services/api/mock/dashboard', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/services/api/mock/dashboard')>();
  return {
    ...actual,
    getMockDashboard: () => {
      const full = actual.getMockDashboard();
      const publications: Record<string, unknown> = { ...full.publications };
      if (state.categoryUnknown === null) delete publications.category_unknown_count;
      else publications.category_unknown_count = state.categoryUnknown;
      return { ...full, publications };
    },
  };
});

async function dashboard() {
  renderApp('/connexion');
  await signIn('fondateur@exauceac.com', 'exauce-fondateur-2026');
  return screen.findByRole('heading', { name: /tableau de bord/i });
}

describe('tableau de bord — publications sans catégorie', () => {
  beforeEach(() => {
    resetMockBackend();
    state.categoryUnknown = null;
  });

  it('affiche le compteur quand des publications sont concernées', async () => {
    state.categoryUnknown = 2;
    await dashboard();

    expect(await screen.findByRole('alert')).toHaveTextContent(
      '2 publication(s) sans catégorie connue',
    );
  });

  it('traite l’absence du compteur comme 0 : aucune alerte', async () => {
    await dashboard();

    expect(screen.queryByText(/sans catégorie connue/)).not.toBeInTheDocument();
  });
});

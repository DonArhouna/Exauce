import type { Partner } from '@/types/content';

/**
 * Partenaires de démonstration — **développement uniquement**.
 *
 * Même garde que `loadDemoPublications` : le module n'est importé que derrière
 * `import.meta.env.DEV`, donc absent du bundle de production, et
 * `scripts/check-bundle.mjs` vérifie qu'aucun nom fictif n'y figure. En
 * production, l'API injoignable laisse la page sur son état d'erreur.
 */
export async function loadDemoPartners(): Promise<Partner[]> {
  if (!import.meta.env.DEV) return [];
  const { PARTNERS_MOCK } = await import('./partners.demo');
  return PARTNERS_MOCK;
}

import type { Publication } from '@/types/content';

/**
 * Publications de démonstration — **développement uniquement**.
 *
 * Le module de démo n'est importé que derrière `import.meta.env.DEV` : Vite
 * l'écarte du bundle de production, et `scripts/check-bundle.mjs` (lancé par
 * `npm run build`) échoue si un de ses slugs s'y retrouve. En production,
 * l'API injoignable donne un état d'erreur — jamais de fausses publications.
 *
 * Les entrées renvoyées portent `sample: true` : les pages affichent alors le
 * badge « Exemple », y compris quand le repli est local.
 */
export async function loadDemoPublications(): Promise<Publication[]> {
  if (!import.meta.env.DEV) return [];
  const { PUBLICATIONS_MOCK } = await import('./publications.demo');
  return PUBLICATIONS_MOCK.map((publication) => ({ ...publication, sample: true }));
}

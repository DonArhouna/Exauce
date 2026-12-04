import type { Partner, PartnerCategory } from '@/types/content';

/**
 * Liste fermée des catégories de partenaires (décision design 2026-12-04).
 *
 * Le vocabulaire est fixe : aucune catégorie libre n'est acceptée. Le contrat
 * ne porte pas encore ce champ — la catégorie reste un attribut d'affichage
 * local, servi par la démo en développement et ignoré quand l'API ne le
 * fournit pas (voir la note `reste-a-faire.md`).
 */
export const PARTNER_CATEGORIES: readonly PartnerCategory[] = [
  'advisory',
  'audit',
  'training',
  'technology',
  'institution',
] as const;

/** Vrai si la valeur appartient à la liste fermée. */
export function isPartnerCategory(value: unknown): value is PartnerCategory {
  return (
    typeof value === 'string' && (PARTNER_CATEGORIES as readonly string[]).includes(value)
  );
}

/**
 * Catégories effectivement représentées, dans l'ordre de la liste fermée.
 *
 * Seules les catégories présentes sont proposées au filtre : une puce sans
 * partenaire derrière ne mène qu'à une liste vide. Un partenaire sans catégorie
 * (API plus ancienne) reste visible sous « Tous ».
 */
export function representedCategories(partners: Partner[]): PartnerCategory[] {
  const present = new Set(
    partners.map((partner) => partner.category).filter(isPartnerCategory),
  );
  return PARTNER_CATEGORIES.filter((category) => present.has(category));
}

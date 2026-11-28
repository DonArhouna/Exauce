import type { PageDetail } from './api';

/**
 * Lecture des sections éditoriales renvoyées par `GET /pages/{key}`.
 *
 * Le Backend n'expose que du contenu **publié**, langue par langue. Chaque
 * composant de section reçoit son bloc (`content`) et retombe champ par champ
 * sur les locales (`i18n` + `content.data.ts`) : sans API, ou pour un champ
 * absent, le rendu reste celui d'avant la liaison.
 */
export type SectionContent = Record<string, unknown>;

export type PageSectionMap = Record<string, SectionContent | undefined>;

type SectionRow = NonNullable<PageDetail['sections']>[number];

/**
 * Indexe les sections d'une page par `section_type`.
 *
 * La langue demandée est privilégiée ; à défaut, la première langue publiée du
 * bloc (repli déjà calculé côté serveur pour le titre). Un bloc sans donnée est
 * laissé `undefined`.
 */
export function pageSections(page: PageDetail | null, lang: string): PageSectionMap {
  const map: PageSectionMap = {};
  const rows = (page?.sections ?? []) as SectionRow[];
  for (const section of rows) {
    const type = section.section_type;
    const data = section.data as Record<string, SectionContent> | undefined;
    if (!type || !data) continue;
    const chosen = data[lang] ?? Object.values(data)[0];
    if (!chosen || typeof chosen !== 'object') continue;
    map[type] = chosen;
  }
  return map;
}

/** Texte non vide d'un champ de section (`undefined` si absent ou vide). */
export function readText(section: SectionContent | undefined, key: string): string | undefined {
  if (!section) return undefined;
  const value = section[key];
  if (typeof value !== 'string') return undefined;
  const trimmed = value.trim();
  return trimmed === '' ? undefined : trimmed;
}

/**
 * Texte d'un élément de liste tel qu'il est semé : une **liste d'objets**
 * portant un champ `key` (ex. `[{key: 'onecca', text: '...'}]`). L'ancienne
 * forme objet (`items.onecca.text`) reste lue pour les réponses qui n'ont pas
 * encore été migrées.
 */
export function readItemText(
  section: SectionContent | undefined,
  item: string,
  field = 'text',
): string | undefined {
  const items = section?.items;
  if (!items || typeof items !== 'object') return undefined;

  const entry = Array.isArray(items)
    ? items.find(
        (candidate) =>
          candidate !== null &&
          typeof candidate === 'object' &&
          (candidate as Record<string, unknown>).key === item,
      )
    : (items as Record<string, unknown>)[item];

  if (!entry || typeof entry !== 'object') return undefined;
  const value = (entry as Record<string, unknown>)[field];
  if (typeof value !== 'string') return undefined;
  const trimmed = value.trim();
  return trimmed === '' ? undefined : trimmed;
}

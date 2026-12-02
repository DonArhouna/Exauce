import {
  InterventionType,
  Lang,
  LocalizedText,
  Location,
  Partner,
  Publication,
  PublicationCategory,
  Sector,
  ServiceFamily,
  TeamMember,
} from '@/types/content';
import type { components } from './generated/schema';
import { API_URL } from './client';
import { PUBLICATIONS_MOCK, PUBLICATION_CATEGORIES } from '@/data/content.data';

export type PageDetail = components['schemas']['PageDetail'];

/* ── Publications (lecture publique, repli PUBLICATIONS_MOCK) ───── */

interface PublicationApiSummary {
  id: string;
  slug: string;
  title: string;
  excerpt: string | null;
  category_code: string;
  category_unknown?: boolean;
  published_at: string | null;
  cover_url: string | null;
  is_fallback: boolean;
}

interface PublicationApiDetail extends PublicationApiSummary {
  body?: { value?: string; is_fallback?: boolean } | null;
  author_name?: string | null;
  /** Cartes servies avec `lang=all` (optionnelles : backend plus ancien). */
  titles?: Record<string, string>;
  slugs?: Record<string, string>;
  bodies?: Record<string, string>;
  excerpts?: Record<string, string>;
  authors?: Record<string, string>;
}

interface PublicationApiList {
  items: PublicationApiSummary[];
  next_cursor: string | null;
}

const PUBLICATION_CATEGORIES_SET = new Set<string>(PUBLICATION_CATEGORIES);

async function fetchPublicationJson<T>(
  path: string,
  lang: Lang | 'all',
  limit?: number,
): Promise<T | null> {
  const query = new URLSearchParams({ lang });
  if (limit !== undefined) query.set('limit', String(limit));
  try {
    const response = await fetch(`${API_URL}/v1/${path}?${query.toString()}`, {
      headers: { Accept: 'application/json' },
    });
    if (!response.ok) return null;
    return (await response.json()) as T;
  } catch {
    return null;
  }
}

/**
 * Médias simulés : aucun binaire n'est stocké côté Backend (médias gelés), le
 * jeu local fournit les visuels par slug, pour un rendu identique au repli.
 * TODO API: lire `media` / `cover_media_id` du détail quand ils seront servis.
 */
function simulatedMedia(slug: LocalizedText): Pick<Publication, 'media' | 'coverId'> {
  const local = PUBLICATIONS_MOCK.find(
    (candidate) => candidate.slug.fr === slug.fr || candidate.slug.en === slug.en,
  );
  return { media: local?.media ?? [], coverId: local?.coverId };
}

/** Date ISO de l'API → `YYYY-MM-DD`, le format attendu par les cartes. */
function publicationDate(value: string | null): string {
  return (value ?? '').slice(0, 10);
}

/**
 * Catégorie d'affichage d'une publication.
 *
 * Un code inconnu **n'écarte jamais** la publication : même règle que pour les
 * autres référentiels, on replie au lieu de faire disparaître. La catégorie du
 * jeu local est reprise pour la même entrée (même logique que les médias
 * simulés) ; sans correspondance locale, `null` fait basculer toute la liste
 * sur `PUBLICATIONS_MOCK` plutôt que de rendre une liste amputée.
 */
function publicationCategory(
  item: PublicationApiSummary,
  slug: LocalizedText,
): PublicationCategory | null {
  if (PUBLICATION_CATEGORIES_SET.has(item.category_code)) {
    return item.category_code as PublicationCategory;
  }
  const local = PUBLICATIONS_MOCK.find(
    (candidate) =>
      candidate.id === item.id ||
      candidate.slug.fr === slug.fr ||
      candidate.slug.en === slug.en,
  );
  const code = item.category_code || '(vide)';
  if (local) {
    console.warn(
      `publication ${item.id} : catégorie « ${code} » hors référentiel, repli sur « ${local.category} »`,
    );
    return local.category;
  }
  console.warn(
    `publication ${item.id} : catégorie « ${code} » hors référentiel et sans repli local`,
  );
  return null;
}

/** Résumé FR + sa paire EN → objet bilingue `Publication`, `null` sans repli. */
function mapPublication(
  fr: PublicationApiSummary,
  en: PublicationApiSummary | undefined,
): Publication | null {
  const slug = { fr: fr.slug, en: en?.slug ?? fr.slug };
  const category = publicationCategory(fr, slug);
  if (!category) return null;
  return {
    id: fr.id,
    slug,
    title: { fr: fr.title, en: en?.title ?? fr.title },
    excerpt: { fr: fr.excerpt ?? '', en: en?.excerpt ?? fr.excerpt ?? '' },
    category,
    date: publicationDate(fr.published_at),
    status: 'published',
    ...simulatedMedia(slug),
  };
}

/**
 * GET /publications — publications publiées, lues en FR et EN en parallèle
 * pour reconstruire les objets bilingues. `null` (réseau ou HTTP en erreur)
 * laisse l'appelant sur PUBLICATIONS_MOCK.
 *
 * `params` reste honoré par les pages (filtre et recherche locales) : la
 * liste publique est bornée (`limit=100`), donc l'API n'est pas interrogée
 * deux fois pour un même écran.
 */
export async function fetchPublications(params?: {
  category?: PublicationCategory;
  q?: string;
}): Promise<Publication[] | null> {
  void params;
  const [fr, en] = await Promise.all([
    fetchPublicationJson<PublicationApiList>('publications', 'fr', 100),
    fetchPublicationJson<PublicationApiList>('publications', 'en', 100),
  ]);
  if (!fr || !en) return null;
  const english = new Map(en.items.map((item) => [item.id, item]));
  const mapped = fr.items.map((item) => mapPublication(item, english.get(item.id)));
  // Une entrée sans repli de catégorie écarte la **liste API**, jamais la
  // publication seule : la page rend alors PUBLICATIONS_MOCK, complet.
  if (mapped.some((item) => item === null)) return null;
  return mapped as Publication[];
}

/** Texte d'une carte bilingue, repli sur le champ scalaire (langue par défaut). */
function fromLangs(
  map: Record<string, string> | undefined,
  code: Lang,
  scalar: string | null | undefined,
): string {
  return map?.[code] ?? scalar ?? '';
}

/**
 * GET /publications/{slug}?lang=all — **une** requête pour la publication
 * entière : le backend résout le slug dans n'importe quelle langue publiée et
 * renvoie les cartes par langue. `null` (404, réseau ou catégorie sans repli)
 * laisse la page sur PUBLICATIONS_MOCK.
 *
 * Les cartes sont optionnelles : face à un backend qui ne les sert pas encore,
 * les deux langues retombent sur les champs scalaires (rendu FR), sans second
 * appel.
 */
export async function fetchPublicationBySlug(slug: string): Promise<Publication | null> {
  const detail = await fetchPublicationJson<PublicationApiDetail>(
    `publications/${encodeURIComponent(slug)}`,
    'all',
  );
  if (!detail) return null;

  const slugs = {
    fr: detail.slugs?.fr ?? detail.slug,
    en: detail.slugs?.en ?? detail.slugs?.fr ?? detail.slug,
  };
  const category = publicationCategory(detail, slugs);
  if (!category) return null;

  const body = {
    fr: fromLangs(detail.bodies, 'fr', detail.body?.value),
    en: fromLangs(detail.bodies, 'en', detail.body?.value),
  };
  const author =
    fromLangs(detail.authors, 'en', detail.author_name) ||
    fromLangs(detail.authors, 'fr', detail.author_name);

  return {
    id: detail.id,
    slug: slugs,
    title: {
      fr: fromLangs(detail.titles, 'fr', detail.title),
      en: fromLangs(detail.titles, 'en', detail.title),
    },
    excerpt: {
      fr: fromLangs(detail.excerpts, 'fr', detail.excerpt),
      en: fromLangs(detail.excerpts, 'en', detail.excerpt),
    },
    category,
    date: publicationDate(detail.published_at),
    status: 'published',
    ...simulatedMedia(slugs),
    body: body.fr || body.en ? body : undefined,
    author: author || undefined,
  };
}

export interface ContactPayload {
  name: string;
  email: string;
  phone?: string;
  subject: string;
  message: string;
  lang: string;
  honeypot?: string;
  elapsed_ms?: number;
}

export interface ContactResponse {
  id: string;
  status: 'new';
}

/**
 * Envoi réel du formulaire de contact (POST /contact - EF-301..303).
 * Toute réponse autre que 202 ou tout corps invalide lève, pour que la page
 * affiche l'erreur sans jamais feindre un succès.
 */
export async function sendContactMessage(
  payload: ContactPayload,
  options?: { idempotencyKey?: string },
): Promise<ContactResponse> {
  const idempotencyKey =
    options?.idempotencyKey ??
    (typeof crypto !== 'undefined' && crypto.randomUUID
      ? crypto.randomUUID()
      : 'c0a80101-0000-4000-8000-000000000001');
  const response = await fetch(`${API_URL}/v1/contact`, {
    method: 'POST',
    headers: {
      Accept: 'application/json',
      'Content-Type': 'application/json',
      'Idempotency-Key': idempotencyKey,
    },
    body: JSON.stringify(payload),
  });
  if (response.status !== 202) {
    throw new Error(`contact: HTTP ${response.status}`);
  }
  const body = (await response.json()) as Partial<ContactResponse>;
  if (!body.id || body.status !== 'new') {
    throw new Error('contact: réponse invalide');
  }
  return { id: body.id, status: 'new' };
}

/**
 * Connexion Espace Client — UI uniquement pour l'instant.
 * POST /auth/login (à venir — le mock échoue volontairement poliment)
 */
export async function mockLogin(
  inputs: { username: string; password: string },
): Promise<never> {
  void inputs;
  await new Promise((r) => setTimeout(r, 500));
  throw new Error('not-implemented');
}

/**
 * GET /pages/{key} - page éditoriale et ses sections (contrat OpenAPI, EF-107).
 * Retourne `null` en cas d'erreur réseau ou HTTP pour que l'appelant puisse
 * appliquer un repli sur les locales (i18n / content.data.ts).
 */
export async function fetchPage(
  key: string,
  lang: string = 'fr',
): Promise<PageDetail | null> {
  try {
    const response = await fetch(
      `${API_URL}/v1/pages/${encodeURIComponent(key)}?lang=${encodeURIComponent(lang)}`,
      { headers: { Accept: 'application/json' } },
    );
    if (!response.ok) return null;
    return (await response.json()) as PageDetail;
  } catch {
    return null;
  }
}

/**
 * Référentiels publics — lecture sur l'API avec repli sur content.data.ts.
 */

interface PartnerApiItem {
  id: string;
  code: string | null;
  logo_media_id: string | null;
  website_url: string | null;
  position: number;
  is_active: boolean;
  translations: Record<string, { name: string; description: string | null }>;
}

function mapPartner(item: PartnerApiItem): Partner {
  const fr = item.translations.fr ?? { name: '', description: '' };
  const en = item.translations.en ?? { name: '', description: '' };
  return {
    id: item.id,
    logo: item.logo_media_id ? `/medias/${item.logo_media_id}` : '',
    alt: { fr: fr.name, en: en.name },
    name: fr.name,
    description: { fr: fr.description ?? '', en: en.description ?? '' },
    url: item.website_url ?? undefined,
  };
}

interface SectorApiItem {
  id: string;
  code: string;
  kind: 'sector' | 'subcategory';
  slug: string | null;
  title: string | null;
  intro: string | null;
  subcategories: SectorApiItem[];
}

interface InterventionApiItem {
  id: string;
  code: string;
  slug: string | null;
  title: string | null;
  intro: string | null;
  signature: string | null;
  sort_order: number;
}

interface OfficeApiItem {
  id: string;
  code: string;
  is_headquarters: boolean;
  name: string | null;
  address_lines: string[];
  city: string | null;
  phone_fixed: string | null;
  phone_mobile: string | null;
  email: string | null;
  map_url: string | null;
}

interface TeamApiItem {
  id: string;
  code: string;
  is_founder: boolean;
  full_name: string | null;
  role: string | null;
  bio: string | null;
  photo_url: string | null;
  email: string | null;
  linkedin_url: string | null;
}

async function fetchPublicJson<T>(path: string, lang: string): Promise<T | null> {
  try {
    const response = await fetch(
      `${API_URL}/v1/${path}?lang=${encodeURIComponent(lang)}`,
      { headers: { Accept: 'application/json' } },
    );
    if (!response.ok) return null;
    return (await response.json()) as T;
  } catch {
    return null;
  }
}

/**
 * Les référentiels localisés renvoient une langue par appel : on lit FR et EN
 * en parallèle pour reconstruire un objet bilingue identique aux mocks.
 */
async function fetchLocalizedPair<T>(path: string): Promise<[T[], T[]] | null> {
  const [fr, en] = await Promise.all([
    fetchPublicJson<T[]>(path, 'fr'),
    fetchPublicJson<T[]>(path, 'en'),
  ]);
  if (!fr || !en) return null;
  return [fr, en];
}

function mapSector(item: SectorApiItem, translations: Map<string, SectorApiItem>): Sector {
  const english = translations.get(item.code);
  return {
    id: item.code,
    slug: {
      fr: item.slug ?? item.code,
      en: english?.slug ?? item.code,
    },
    title: {
      fr: item.title ?? '',
      en: english?.title ?? item.title ?? '',
    },
    intro: {
      fr: item.intro ?? '',
      en: english?.intro ?? item.intro ?? '',
    },
    categories: item.subcategories.map((sub) => {
      const subEnglish = english?.subcategories.find((candidate) => candidate.code === sub.code);
      return {
        id: sub.code,
        slug: {
          fr: sub.slug ?? sub.code,
          en: subEnglish?.slug ?? sub.code,
        },
        title: {
          fr: sub.title ?? '',
          en: subEnglish?.title ?? sub.title ?? '',
        },
      };
    }),
  };
}

/** GET /sectors - univers et sous-catégories, repli sur SECTORS. */
export async function fetchSectors(): Promise<Sector[] | null> {
  const pair = await fetchLocalizedPair<SectorApiItem>('sectors');
  if (!pair) return null;
  const [fr, en] = pair;
  const byCode = new Map(en.map((item) => [item.code, item]));
  return fr.map((item) => mapSector(item, byCode));
}

/** GET /intervention-types - volets d'intervention, repli sur INTERVENTIONS. */
export async function fetchInterventions(): Promise<InterventionType[] | null> {
  const pair = await fetchLocalizedPair<InterventionApiItem>('intervention-types');
  if (!pair) return null;
  const [fr, en] = pair;
  const byCode = new Map(en.map((item) => [item.code, item]));
  return fr.map((item) => {
    const english = byCode.get(item.code);
    return {
      id: item.code,
      slug: { fr: item.slug ?? item.code, en: english?.slug ?? item.code },
      title: { fr: item.title ?? '', en: english?.title ?? item.title ?? '' },
      intro: { fr: item.intro ?? '', en: english?.intro ?? item.intro ?? '' },
    };
  });
}

/** GET /offices - bureaux actifs, repli sur OFFICES. */
export async function fetchOffices(): Promise<Location[] | null> {
  const pair = await fetchLocalizedPair<OfficeApiItem>('offices');
  if (!pair) return null;
  const [fr, en] = pair;
  const byCode = new Map(en.map((item) => [item.code, item]));
  return fr.map((item) => {
    const english = byCode.get(item.code);
    return {
      id: item.code,
      isHeadquarters: item.is_headquarters,
      name:
        item.name || english?.name
          ? { fr: item.name ?? '', en: english?.name ?? item.name ?? '' }
          : null,

      addressLines: item.address_lines,
      city: { fr: item.city ?? '', en: english?.city ?? item.city ?? '' },
      phoneFixed: item.phone_fixed ?? undefined,
      phoneMobile: item.phone_mobile ?? undefined,
      email: item.email ?? undefined,
      mapUrl: item.map_url ?? undefined,
    };
  });
}

/** GET /team - équipe et fondateur actifs, repli sur TEAM_MOCK. */
export async function fetchTeam(): Promise<TeamMember[] | null> {
  const pair = await fetchLocalizedPair<TeamApiItem>('team');
  if (!pair) return null;
  const [fr, en] = pair;
  const byCode = new Map(en.map((item) => [item.code, item]));
  return fr.map((item) => {
    const english = byCode.get(item.code);
    return {
      id: item.code,
      isFounder: item.is_founder,
      fullName: { fr: item.full_name ?? '', en: english?.full_name ?? item.full_name ?? '' },
      role: { fr: item.role ?? '', en: english?.role ?? item.role ?? '' },
      bio:
        item.bio || english?.bio
          ? { fr: item.bio ?? '', en: english?.bio ?? item.bio ?? '' }
          : undefined,
      photoUrl: item.photo_url ?? undefined,
      email: item.email ?? undefined,
      linkedinUrl: item.linkedin_url ?? undefined,
    };
  });
}

/** GET /partners - partenaires actifs, repli sur PARTNERS_MOCK. */
export async function fetchPartners(lang: string = 'fr'): Promise<Partner[] | null> {
  try {
    const response = await fetch(
      `${API_URL}/v1/partners?lang=${encodeURIComponent(lang)}`,
      { headers: { Accept: 'application/json' } },
    );
    if (!response.ok) return null;
    const data = (await response.json()) as { items: PartnerApiItem[] };
    return data.items.map((item) => mapPartner(item));
  } catch {
    return null;
  }
}

/* ── Arbre des services (lecture publique, repli SERVICES) ──────── */

interface ServiceItemApi {
  id: string;
  source_key?: string | null;
  slug: string | null;
  title: string | null;
  is_fallback: boolean;
}

interface ServiceGroupApi {
  id: string;
  source_key?: string | null;
  slug: string | null;
  title: string | null;
  intro: string | null;
  is_fallback: boolean;
  services: ServiceItemApi[];
}

interface ServiceDomainApi {
  id: string;
  source_key?: string | null;
  slug: string | null;
  title: string | null;
  intro: string | null;
  is_fallback: boolean;
  groups: ServiceGroupApi[];
}

interface ServiceFamilyApi {
  id: string;
  source_key?: string | null;
  slug: string | null;
  title: string | null;
  tagline: string | null;
  intro: string | null;
  is_fallback: boolean;
  domains: ServiceDomainApi[];
}

interface ServicesTreeApi {
  families: ServiceFamilyApi[];
}

/** Un texte localisé : la langue demandée, sinon le repli renvoyé par l'API. */
function localizedText(fr: string | null, en: string | null): { fr: string; en: string } {
  return { fr: fr ?? '', en: en ?? fr ?? '' };
}

/**
 * GET /services-tree — 2 familles → 10 domaines → 20 groupes → 94 prestations.
 * FR et EN sont lus en parallèle pour reconstruire les objets bilingues des
 * pages. `null` (réseau ou contrat invalide) laisse l'appelant sur SERVICES.
 */
export async function fetchServicesTree(): Promise<ServiceFamily[] | null> {
  const [fr, en] = await Promise.all([
    fetchPublicJson<ServicesTreeApi>('services-tree', 'fr'),
    fetchPublicJson<ServicesTreeApi>('services-tree', 'en'),
  ]);
  if (!fr || !en || !Array.isArray(fr.families) || fr.families.length === 0) return null;
  const enFamilies = new Map(en.families.map((family) => [family.id, family]));

  return fr.families.map((family) => {
    const familyEn = enFamilies.get(family.id);
    const enDomains = new Map((familyEn?.domains ?? []).map((domain) => [domain.id, domain]));
    return {
      id: family.source_key ?? family.slug ?? family.id,
      slug: localizedText(family.slug, familyEn?.slug ?? family.slug),
      title: localizedText(family.title, familyEn?.title ?? family.title),
      tagline: localizedText(family.tagline, familyEn?.tagline ?? family.tagline),
      intro: localizedText(family.intro, familyEn?.intro ?? family.intro),
      domains: family.domains.map((domain) => {
        const domainEn = enDomains.get(domain.id);
        const enGroups = new Map((domainEn?.groups ?? []).map((group) => [group.id, group]));
        return {
          id: domain.source_key ?? domain.slug ?? domain.id,
          slug: localizedText(domain.slug, domainEn?.slug ?? domain.slug),
          title: localizedText(domain.title, domainEn?.title ?? domain.title),
          intro: localizedText(domain.intro, domainEn?.intro ?? domain.intro),
          groups: domain.groups.map((group) => {
            const groupEn = enGroups.get(group.id);
            const enItems = new Map((groupEn?.services ?? []).map((item) => [item.id, item]));
            return {
              id: group.source_key ?? group.slug ?? group.id,
              slug: localizedText(group.slug, groupEn?.slug ?? group.slug),
              title: localizedText(group.title, groupEn?.title ?? group.title),
              intro: localizedText(group.intro, groupEn?.intro ?? group.intro),
              items: group.services.map((item) => {
                const itemEn = enItems.get(item.id);
                return localizedText(item.title, itemEn?.title ?? item.title);
              }),
            };
          }),
        };
      }),
    };
  });
}


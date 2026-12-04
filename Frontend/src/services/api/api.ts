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
import { PUBLICATION_CATEGORIES } from '@/data/content.data';
import { isPartnerCategory } from '@/lib/partners';

export type PageDetail = components['schemas']['PageDetail'];

/* ── Publications (lecture publique, repli démo en développement) ─ */

interface PublicationApiSummary {
  id: string;
  slug: string;
  /** Slugs par langue publiée (optionnel : backend plus ancien). */
  slugs?: Record<string, string>;
  title: string;
  excerpt: string | null;
  category_code: string;
  category_unknown?: boolean;
  published_at: string | null;
  cover_url: string | null;
  is_fallback: boolean;
  /** Publication « à la une » — servie par un contrat à venir. */
  featured?: boolean;
}

/** Élément lié : résumé + cartes par langue (`titles`, `excerpts`). */
interface PublicationApiCard extends PublicationApiSummary {
  titles?: Record<string, string>;
  excerpts?: Record<string, string>;
}

interface PublicationApiDetail extends PublicationApiSummary {
  body?: { value?: string; is_fallback?: boolean } | null;
  author_name?: string | null;
  /** Cartes servies avec `lang=all` (optionnelles : backend plus ancien). */
  titles?: Record<string, string>;
  bodies?: Record<string, string>;
  excerpts?: Record<string, string>;
  authors?: Record<string, string>;
  related?: PublicationApiCard[];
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

/** Réponse exploitable : un écart de forme vaut échec (jamais un rendu partiel). */
function isPublicationSummary(value: unknown): value is PublicationApiSummary {
  if (!value || typeof value !== 'object') return false;
  const item = value as Record<string, unknown>;
  return (
    typeof item.id === 'string' &&
    typeof item.slug === 'string' &&
    typeof item.title === 'string' &&
    typeof item.category_code === 'string'
  );
}

/**
 * Médias simulés — **développement uniquement**.
 *
 * Aucun binaire n'est stocké côté Backend (médias gelés) : le jeu de démo fournit
 * les visuels par slug, pour un rendu identique au repli. En production, le jeu
 * de démo n'est pas chargé (Vite l'écarte du bundle) : la galerie reste vide
 * tant que l'API ne sert pas `media`.
 */
let demoMediaCache: Publication[] | null = null;

async function demoMedia(): Promise<Publication[]> {
  if (!import.meta.env.DEV) return [];
  demoMediaCache ??= (await import('@/data/publications.demo')).PUBLICATIONS_MOCK;
  return demoMediaCache;
}

function simulatedMedia(
  slug: LocalizedText,
  demo: Publication[],
): Pick<Publication, 'media' | 'coverId'> {
  const local = demo.find(
    (candidate) => candidate.slug.fr === slug.fr || candidate.slug.en === slug.en,
  );
  return { media: local?.media ?? [], coverId: local?.coverId };
}

/** Date ISO de l'API → `YYYY-MM-DD`, le format attendu par les cartes. */
function publicationDate(value: string | null): string {
  return (value ?? '').slice(0, 10);
}

/**
 * Catégorie d'affichage, `null` quand le code est hors référentiel.
 *
 * La publication reste **visible** sans pastille (libellé « Non classé ») :
 * l'anomalie est journalisée côté API et comptée dans le Backoffice, jamais
 * traduite par une disparition ni par un repli inventé.
 */
function publicationCategory(item: PublicationApiSummary): PublicationCategory | null {
  return PUBLICATION_CATEGORIES_SET.has(item.category_code)
    ? (item.category_code as PublicationCategory)
    : null;
}

/** Slugs par langue ; un backend plus ancien ne sert que le slug courant. */
function publicationSlugs(item: PublicationApiSummary): { fr: string; en: string } {
  return { fr: item.slugs?.fr ?? item.slug, en: item.slugs?.en ?? item.slug };
}

/**
 * Résumé → `Publication`. La liste est mono-langue : seule la langue demandée
 * est servie, l'autre champ reprend le même texte (le détail sert les deux).
 */
function mapPublication(item: PublicationApiSummary, demo: Publication[]): Publication | null {
  if (!isPublicationSummary(item)) return null;
  const slug = publicationSlugs(item);
  return {
    id: item.id,
    slug,
    title: { fr: item.title, en: item.title },
    excerpt: { fr: item.excerpt ?? '', en: item.excerpt ?? '' },
    category: publicationCategory(item),
    date: publicationDate(item.published_at),
    status: 'published',
    featured: item.featured === true,
    ...simulatedMedia(slug, demo),
  };
}

/** Élément lié → `Publication` bilingue (cartes `titles` / `excerpts`). */
function mapRelated(card: PublicationApiCard, demo: Publication[]): Publication | null {
  if (!isPublicationSummary(card)) return null;
  const slug = publicationSlugs(card);
  return {
    id: card.id,
    slug,
    title: { fr: card.titles?.fr ?? card.title, en: card.titles?.en ?? card.title },
    excerpt: {
      fr: card.excerpts?.fr ?? card.excerpt ?? '',
      en: card.excerpts?.en ?? card.excerpt ?? '',
    },
    category: publicationCategory(card),
    date: publicationDate(card.published_at),
    status: 'published',
    featured: card.featured === true,
    ...simulatedMedia(slug, demo),
  };
}

/**
 * GET /publications — **une** requête dans la langue demandée. Chaque élément
 * porte ses slugs par langue : le sélecteur de langue et `hreflang` n'ont plus
 * besoin d'un second appel. `null` (réseau, HTTP en erreur, réponse invalide)
 * laisse l'appelant décider : repli de démo en développement, état d'erreur en
 * production.
 *
 * `params` reste honoré par les pages (filtre et recherche locales) : la liste
 * publique est bornée (`limit=100`), donc l'API n'est pas interrogée deux fois
 * pour un même écran.
 */
export async function fetchPublications(params?: {
  category?: PublicationCategory;
  q?: string;
  lang?: Lang;
  /** Nombre demandé à l'API (défaut 100) — l'aperçu de l'accueil en demande 3. */
  limit?: number;
}): Promise<Publication[] | null> {
  void params?.category;
  void params?.q;
  const lang = params?.lang ?? 'fr';
  const [list, demo] = await Promise.all([
    fetchPublicationJson<PublicationApiList>('publications', lang, params?.limit ?? 100),
    demoMedia(),
  ]);
  if (!list || !Array.isArray(list.items)) return null;
  const mapped = list.items.map((item) => mapPublication(item, demo));
  // Une réponse dont un élément est illisible est invalide : repli ou erreur,
  // jamais une liste amputée.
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
 * renvoie les cartes par langue, ainsi que `related`. `null` (404, réseau ou
 * réponse invalide) laisse la page sur son repli de développement ou sur un
 * état d'erreur.
 *
 * Les cartes sont optionnelles : face à un backend qui ne les sert pas encore,
 * les deux langues retombent sur les champs scalaires (rendu FR), sans second
 * appel.
 */
export async function fetchPublicationBySlug(slug: string): Promise<Publication | null> {
  const [detail, demo] = await Promise.all([
    fetchPublicationJson<PublicationApiDetail>(
      `publications/${encodeURIComponent(slug)}`,
      'all',
    ),
    demoMedia(),
  ]);
  if (!detail || !isPublicationSummary(detail)) return null;

  const slugs = publicationSlugs(detail);
  const body = {
    fr: fromLangs(detail.bodies, 'fr', detail.body?.value),
    en: fromLangs(detail.bodies, 'en', detail.body?.value),
  };
  const author =
    fromLangs(detail.authors, 'en', detail.author_name) ||
    fromLangs(detail.authors, 'fr', detail.author_name);

  const related = (detail.related ?? [])
    .map((card) => mapRelated(card, demo))
    .filter((item): item is Publication => item !== null);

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
    category: publicationCategory(detail),
    date: publicationDate(detail.published_at),
    status: 'published',
    featured: detail.featured === true,
    ...simulatedMedia(slugs, demo),
    body: body.fr || body.en ? body : undefined,
    author: author || undefined,
    related,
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
  /** Catégorie de la liste fermée — servie par un contrat à venir. */
  category?: string | null;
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
    code: item.code ?? undefined,
    // Liste fermée : une valeur inconnue est ignorée, jamais affichée brute.
    category: isPartnerCategory(item.category) ? item.category : undefined,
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

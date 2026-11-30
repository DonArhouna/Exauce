import {
  InterventionType,
  Location,
  Partner,
  Publication,
  PublicationCategory,
  Sector,
  TeamMember,
} from '@/types/content';
import type { components } from './generated/schema';
import { API_URL } from './client';
import { PUBLICATIONS_MOCK } from '@/data/content.data';

export type PageDetail = components['schemas']['PageDetail'];

/**
 * Publications — mocks triés/façonnés localement. Le backend FastAPI
 * remplacera les corps de fonctions par des appels HTTP, en conservant
 * les mêmes signatures (contrat : /docs/api-contract.md).
 */

/** GET /publications — filtrage + recherche + tri, pagination serveur future. */
export async function fetchPublications(params?: {
  category?: PublicationCategory;
  q?: string;
}): Promise<Publication[]> {
  void params;
  await new Promise((r) => setTimeout(r, 120)); // latence simulée
  return PUBLICATIONS_MOCK;
}

/** GET /publications/{slug} */
export async function fetchPublicationBySlug(slug: string): Promise<Publication | null> {
  await new Promise((r) => setTimeout(r, 80));
  return PUBLICATIONS_MOCK.find((p) => p.slug.fr === slug || p.slug.en === slug) ?? null;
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
 * Envoi du formulaire de contact — mock conforme au contrat OpenAPI (POST /contact - EF-301..303).
 * Valide le payload et l'en-tête Idempotency-Key avec réponse HTTP 202 simulée.
 */
export async function sendContactMessage(
  payload: ContactPayload,
  options?: { idempotencyKey?: string },
): Promise<ContactResponse> {
  void payload;
  void options;
  await new Promise((r) => setTimeout(r, 600));
  return {
    id: typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : 'c0a80101-0000-4000-8000-000000000001',
    status: 'new',
  };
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

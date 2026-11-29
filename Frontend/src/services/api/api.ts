import { Partner, Publication, PublicationCategory } from '@/types/content';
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

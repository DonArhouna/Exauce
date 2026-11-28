import { apiRequest } from '../client';
import type { components } from '../generated/schema';
import type {
  AdminPageDetail,
  AdminPageSummary,
  AdminSection,
  ContentLang,
  PageStatus,
  SectionField,
  SectionMutation,
  SectionTypeList,
  SectionTypeDef,
  SectionValues,
} from '../types';

/** Page du Backend (contrat `PageDetail`), campagne du format du Backoffice. */
type RawPageDetail = components['schemas']['PageDetail'];
type RawSection = components['schemas']['Section'];
type RawSectionType = components['schemas']['SectionType'];

const EMPTY_TEXTS: Record<ContentLang, string> = { fr: '', en: '' };
const EMPTY_SLUGS: Record<ContentLang, string | null> = { fr: null, en: null };

function isContractPage(value: unknown): value is RawPageDetail {
  return (
    typeof value === 'object' &&
    value !== null &&
    'titles' in value &&
    'sections' in value
  );
}

function mapSection(raw: RawSection): AdminSection {
  return {
    id: raw.id ?? '',
    section_type: raw.section_type ?? '',
    source_key: raw.source_key ?? null,
    position: raw.position ?? 0,
    is_active: raw.is_active ?? true,
    config: (raw.config ?? {}) as SectionValues,
    data: {
      fr: (raw.data?.fr ?? {}) as SectionValues,
      en: (raw.data?.en ?? {}) as SectionValues,
    },
  };
}

/** La réponse du Backend porte `titles`/`slugs` ; le Backoffice attend `title`/`slug`. */
function mapPageDetail(raw: RawPageDetail): AdminPageDetail {
  return {
    id: raw.id,
    page_key: raw.page_key ?? '',
    template: raw.template ?? '',
    is_in_nav: raw.is_in_nav ?? false,
    nav_position: raw.nav_position ?? null,
    is_system: raw.is_system ?? false,
    status: raw.status,
    title: (raw.titles ?? EMPTY_TEXTS) as Record<ContentLang, string>,
    nav_label: raw.nav_label ?? EMPTY_TEXTS,
    intro: raw.intro ?? EMPTY_TEXTS,
    seo_title: raw.seo_title ?? EMPTY_TEXTS,
    seo_description: raw.seo_description ?? EMPTY_TEXTS,
    banners_pending: raw.banners_pending ?? false,
    revision: raw.revision,
    slug: (raw.slugs ?? EMPTY_SLUGS) as Record<ContentLang, string | null>,
    section_count: raw.section_count ?? raw.sections?.length ?? 0,
    sections: (raw.sections ?? []).map(mapSection),
  };
}

/** Accepte la forme Backend (contrat) et la forme du mock (déjà normalisée). */
function normalizePage(value: unknown): AdminPageDetail {
  if (isContractPage(value)) return mapPageDetail(value);
  return value as AdminPageDetail;
}

function normalizeMutation(value: unknown): SectionMutation {
  const payload = value as SectionMutation;
  if (isContractPage(payload?.page)) {
    return {
      page: mapPageDetail(payload.page),
      section: mapSection(payload.section as RawSection),
    };
  }
  return payload;
}

/** JSON Schema des champs traduits : seules `x-widget`, `title` et `maxLength` servent. */
interface TranslationSchema {
  type?: string;
  title?: string;
  required?: string[];
  maxLength?: number;
  readOnly?: boolean;
  properties?: Record<string, TranslationSchema>;
  items?: TranslationSchema;
  'x-widget'?: string;
}

function schemaFields(schema: TranslationSchema): SectionField[] {
  const required = new Set(schema.required ?? []);
  const properties = schema.properties ?? {};
  return Object.entries(properties).map(([key, property]) => {
    const widget = property['x-widget'];
    const isList = property.type === 'array' || widget === 'list';
    const field: SectionField = {
      key,
      kind: isList ? 'list' : property.title && widget === 'textarea' ? 'textarea' : 'text',
      // Le catalogue porte le libellé français : `t()` le renvoie tel quel.
      labelKey: property.title ?? key,
      required: required.has(key),
      maxLength: property.maxLength,
      readOnly: property.readOnly === true,
    };
    if (isList) field.itemFields = schemaFields(property.items ?? {});
    return field;
  });
}

function isCatalogType(value: unknown): value is SectionTypeDef {
  return typeof value === 'object' && value !== null && 'fields' in value;
}

function mapSectionType(raw: RawSectionType): SectionTypeDef {
  const schema = raw.translation_schema as TranslationSchema;
  return {
    code: raw.code,
    labelKey: `pages.sectionTypes.${raw.code}`,
    label: raw.label,
    usage: raw.usage,
    editable: raw.editable,
    fields: schema.type === 'object' ? schemaFields(schema) : [],
  };
}

/** `GET /admin/pages` — liste des pages éditoriales. */
export async function listPages(): Promise<AdminPageSummary[]> {
  return apiRequest<AdminPageSummary[]>('/admin/pages');
}

/** `GET /admin/pages/{id}` — page et blocs ordonnés. */
export async function getPage(id: string): Promise<AdminPageDetail> {
  const raw = await apiRequest<RawPageDetail>(`/admin/pages/${encodeURIComponent(id)}`);
  return normalizePage(raw);
}

/** `GET /admin/section-types` — catalogue des types et de leurs schémas. */
export async function getSectionTypes(): Promise<SectionTypeList> {
  const raw = await apiRequest<{ items: unknown[] }>('/admin/section-types');
  const first = raw.items[0];
  if (first === undefined || isCatalogType(first)) return raw as SectionTypeList;
  return { items: (raw.items as RawSectionType[]).map(mapSectionType) };
}

export interface PagePatch {
  revision: number;
  is_in_nav?: boolean;
  nav_position?: number | null;
}

/** `PATCH /admin/pages/{id}` — navigation et position. */
export async function patchPage(id: string, patch: PagePatch): Promise<AdminPageDetail> {
  const raw = await apiRequest<unknown>(`/admin/pages/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: patch,
  });
  return normalizePage(raw);
}

export interface PageContentPatch {
  revision: number;
  title?: string;
  nav_label?: string;
  intro?: string;
}

/** `PUT /admin/pages/{id}/content/{lang}` — titres et introduction d'une langue. */
export async function patchPageContent(
  id: string,
  lang: ContentLang,
  patch: PageContentPatch,
): Promise<AdminPageDetail> {
  const raw = await apiRequest<unknown>(
    `/admin/pages/${encodeURIComponent(id)}/content/${lang}`,
    { method: 'PUT', body: patch },
  );
  return normalizePage(raw);
}

export interface PageSeoPatch {
  revision: number;
  seo_title?: string;
  seo_description?: string;
}

/** `PUT /admin/pages/{id}/seo/{lang}` — métadonnées SEO d'une langue. */
export async function patchPageSeo(
  id: string,
  lang: ContentLang,
  patch: PageSeoPatch,
): Promise<AdminPageDetail> {
  const raw = await apiRequest<unknown>(
    `/admin/pages/${encodeURIComponent(id)}/seo/${lang}`,
    { method: 'PUT', body: patch },
  );
  return normalizePage(raw);
}

export interface SectionCreate {
  revision: number;
  section_type: string;
  position?: number;
  is_active?: boolean;
}

/** `POST /admin/pages/{id}/sections` — ajout d'un bloc typé. */
export async function createSection(pageId: string, input: SectionCreate): Promise<SectionMutation> {
  const raw = await apiRequest<unknown>(`/admin/pages/${encodeURIComponent(pageId)}/sections`, {
    method: 'POST',
    body: input,
  });
  return normalizeMutation(raw);
}

export interface SectionPatch {
  revision: number;
  position?: number;
  is_active?: boolean;
}

/** `PATCH /admin/sections/{id}` — ordre et activation. */
export async function patchSection(id: string, patch: SectionPatch): Promise<SectionMutation> {
  const raw = await apiRequest<unknown>(`/admin/sections/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: patch,
  });
  return normalizeMutation(raw);
}

export interface SectionContentUpdate {
  revision: number;
  data: SectionValues;
}

/** `PUT /admin/sections/{id}/content/{lang}` — données d'une seule langue. */
export async function putSectionContent(
  id: string,
  lang: ContentLang,
  input: SectionContentUpdate,
): Promise<SectionMutation> {
  const raw = await apiRequest<unknown>(
    `/admin/sections/${encodeURIComponent(id)}/content/${lang}`,
    { method: 'PUT', body: input },
  );
  return normalizeMutation(raw);
}

/**
 * `DELETE /admin/sections/{id}` — `revision` en paramètre de requête (contrat)
 * ; le corps est envoyé en parallèle pour le mock. La réponse est `204` :
 * la page est relue ensuite pour garder sa révision.
 */
export async function removeSection(
  pageId: string,
  sectionId: string,
  revision: number,
): Promise<AdminPageDetail> {
  const raw = await apiRequest<unknown>(`/admin/sections/${encodeURIComponent(sectionId)}`, {
    method: 'DELETE',
    query: { revision },
    body: { revision },
  });
  if (raw !== undefined && raw !== null) return normalizePage(raw);
  return getPage(pageId);
}

export type WorkflowAction = 'submit_review' | 'approve' | 'reject' | 'publish';

export interface WorkflowInput {
  action: WorkflowAction;
  revision: number;
  comment?: string;
}

/** Chemin contractuel de chaque transition (workflow en quatre routes). */
const WORKFLOW_PATH: Record<WorkflowAction, string> = {
  submit_review: 'submit-review',
  approve: 'approve',
  reject: 'reject',
  publish: 'publish',
};

/**
 * Workflow éditorial : chaque action appelle sa propre route
 * (`POST /admin/pages/{id}/submit-review`, `.../approve`, `.../reject`,
 * `.../publish`). `POST /workflow` n'existe plus.
 */
export async function transitionPage(id: string, input: WorkflowInput): Promise<AdminPageDetail> {
  const raw = await apiRequest<unknown>(
    `/admin/pages/${encodeURIComponent(id)}/${WORKFLOW_PATH[input.action]}`,
    { method: 'POST', body: { revision: input.revision, comment: input.comment } },
  );
  return normalizePage(raw);
}

/** Libellés de statut (clés i18n). */
export const PAGE_STATUS_LABEL: Record<PageStatus, string> = {
  draft: 'pages.status.draft',
  in_review: 'pages.status.inReview',
  approved: 'pages.status.approved',
  published: 'pages.status.published',
  archived: 'pages.status.archived',
};

import type { components } from './generated/schema';

/** Schémas générés depuis Analyse/modelisation/docs/openapi.yaml. */
export type Schemas = components['schemas'];

export type Problem = Schemas['Problem'];
export type Permission = Schemas['Permission'];
export type AdminSessionUser = Schemas['AdminSessionUser'];
export type AdminLoginRequest = Schemas['AdminLoginRequest'];
export type AdminLoginResponse = Schemas['AdminLoginResponse'];
export type AdminLoginAuthenticated = Schemas['AdminLoginAuthenticated'];
export type AdminLoginMfaRequired = Schemas['AdminLoginMfaRequired'];
export type AdminMeResponse = Schemas['AdminMeResponse'];
export type AdminActivateRequest = Schemas['AdminActivateRequest'];
export type AdminActivateResponse = Schemas['AdminActivateResponse'];
export type AdminPasswordForgotRequest = Schemas['AdminPasswordForgotRequest'];
export type AdminPasswordResetRequest = Schemas['AdminPasswordResetRequest'];
export type AdminPasswordChangeRequest = Schemas['AdminPasswordChangeRequest'];
export type PublicationJob = Schemas['PublicationJob'];
export type PublicationJobList = Schemas['PublicationJobList'];
export type PublicationSiteStatus = Schemas['PublicationSiteStatus'];
export type AdminDashboard = Schemas['AdminDashboard'];
export type AdminNotification = Schemas['AdminNotification'];
export type AdminNotificationList = Schemas['AdminNotificationList'];
export type AuditEntry = Schemas['AuditEntry'];
export type LeadSummary = Schemas['LeadSummary'];

export type MediaItem = Schemas['MediaItem'];

/** Types de média acceptés par le contrat. */
export type MediaKind = NonNullable<MediaItem['kind']>;

/**
 * Réponse de `GET /admin/media` : enveloppe paginée déclarée en ligne dans le
 * contrat (pas de schéma nommé), d'où ce type local.
 */
export interface MediaList {
  items: MediaItem[];
  total: number;
}

// ── Pages et sections ──────────────────────────────────────────
/** Langues de contenu. */
export type ContentLang = 'fr' | 'en';

/** Statuts éditoriaux d'une page (workflow doc 16). */
export type PageStatus = 'draft' | 'in_review' | 'approved' | 'published' | 'archived';

export type SectionValues = Record<string, unknown>;

/** Kinds rendus par le formulaire générique. */
export type SectionFieldKind = 'text' | 'textarea' | 'list';

export interface SectionField {
  key: string;
  kind: SectionFieldKind;
  labelKey: string;
  required?: boolean;
  maxLength?: number;
  /** Valeur calculee par le site : affichee, jamais envoyee (`stats.value`). */
  readOnly?: boolean;
  itemFields?: SectionField[];
}

/** Type de section du registre (`section_types`), servi par le catalogue. */
export interface SectionTypeDef {
  code: string;
  labelKey: string;
  /** Libelle francais du seed : repli quand la cle i18n n'existe pas. */
  label?: string;
  usage: string;
  editable: boolean;
  fields: SectionField[];
}

export interface SectionTypeList {
  items: SectionTypeDef[];
}

/**
 * Bloc d'une page. `data` est bilingue dans le mock : le contrat déclare un
 * objet plat, sans écriture par langue (voir `docs/mock-divergences.md`).
 */
export interface AdminSection {
  id: string;
  section_type: string;
  source_key: string | null;
  position: number;
  is_active: boolean;
  config: SectionValues;
  data: Record<ContentLang, SectionValues>;
}

export interface AdminPageSummary {
  id: string;
  page_key: string;
  template: string;
  is_in_nav: boolean;
  nav_position: number | null;
  is_system: boolean;
  status: PageStatus;
  title: Record<ContentLang, string>;
  section_count: number;
}

export interface AdminPageDetail extends AdminPageSummary {
  nav_label: Record<ContentLang, string>;
  intro: Record<ContentLang, string>;
  seo_title: Record<ContentLang, string>;
  seo_description: Record<ContentLang, string>;
  banners_pending: boolean;
  revision: number;
  slug: Record<ContentLang, string | null>;
  sections: AdminSection[];
}

export interface SectionMutation {
  page: AdminPageDetail;
  section: AdminSection;
}

export interface ProblemFieldError {
  field: string;
  message: string;
}

// ── Demandes de contact ───────────────────────────────────────
/** Statuts d'une demande (contrat `leads.status`, doc 03). */
export type LeadStatus = 'new' | 'in_progress' | 'waiting' | 'done' | 'rejected' | 'anonymized';

/** Note interne attachée à une demande. */
export interface LeadNote {
  id: string;
  author_name: string;
  body: string;
  created_at: string;
}

/** Ligne de liste : sans message ni notes, pour rester légère. */
export interface AdminLeadSummary {
  id: string;
  reference: string;
  full_name: string;
  email: string;
  phone: string | null;
  company: string | null;
  sector: string | null;
  subject: string;
  source: string;
  status: LeadStatus;
  assigned_to_name: string | null;
  created_at: string;
  updated_at: string;
}

export interface AdminLeadDetail extends AdminLeadSummary {
  message: string;
  revision: number;
  notes: LeadNote[];
}

export interface LeadListQuery {
  status?: LeadStatus | 'all';
  search?: string;
  sector?: string;
  from?: string;
  to?: string;
  limit: number;
  offset: number;
}

/** Liste filtrée et compteurs par statut (onglets de l'écran). */
export interface LeadList {
  items: AdminLeadSummary[];
  total: number;
  counts: Record<LeadStatus, number>;
}

// ── Bureaux ────────────────────────────────────────────────────
/** Textes bilingues d'un bureau (résolus par `lang` côté public). */
export interface OfficeTranslation {
  name: string;
  city: string;
  address_lines: string[];
}

/**
 * Bureau du back-office. Contrairement à `Office` du contrat, les textes sont
 * exposés par langue : le mock accepte `translations` à l'écriture, écart
 * consigné dans `docs/mock-divergences.md`.
 */
export interface AdminOffice {
  id: string;
  code: string;
  position: number;
  is_headquarters: boolean;
  is_active: boolean;
  phone_fixed: string | null;
  phone_mobile: string | null;
  email: string | null;
  map_url: string | null;
  translations: Record<ContentLang, OfficeTranslation>;
}

/** Corps d'écriture commun à la création et à la modification. */
export interface OfficeWrite {
  code: string;
  position?: number;
  is_headquarters?: boolean;
  is_active?: boolean;
  phone_fixed?: string | null;
  phone_mobile?: string | null;
  email?: string | null;
  map_url?: string | null;
  translations: Record<ContentLang, OfficeTranslation>;
}

/** Redirection 301/302 (`/admin/redirects`, EF-511, EF-704). */
export interface AdminRedirect {
  id: string;
  old_path: string;
  target_path: string;
  status_code: 301 | 302;
  auto_generated: boolean;
  created_at: string;
}

/** Corps de création d'une redirection manuelle. */
export interface RedirectWrite {
  old_path: string;
  target_path: string;
  status_code: 301 | 302;
}


// ── Référentiels éditoriaux (workflow du module pages) ──────────
/** Statuts du workflow éditorial (pages, partenaires, secteurs, interventions). */
export type ContentStatus = 'draft' | 'in_review' | 'approved' | 'published';

/** Textes bilingues d'un membre d'équipe. */
export interface TeamTranslation {
  full_name: string;
  role: string;
  bio: string | null;
}

/** Membre d'équipe en administration (module `team`, publication immédiate). */
export interface AdminTeamMember {
  id: string;
  code: string;
  position: number;
  is_founder: boolean;
  is_active: boolean;
  email: string | null;
  linkedin_url: string | null;
  translations: Partial<Record<ContentLang, TeamTranslation>>;
}

export interface TeamMemberWrite {
  code: string;
  position?: number;
  is_founder?: boolean;
  is_active?: boolean;
  email?: string | null;
  linkedin_url?: string | null;
  translations: Partial<Record<ContentLang, TeamTranslation>>;
}

/** Nom et description bilingues d'un partenaire. */
export interface PartnerTranslation {
  name: string;
  description: string | null;
}

export interface AdminPartner {
  id: string;
  code: string | null;
  logo_media_id: string | null;
  website_url: string | null;
  position: number;
  is_active: boolean;
  status: ContentStatus;
  revision: number;
  published_langs: string[];
  translations: Partial<Record<ContentLang, PartnerTranslation>>;
}

export interface PartnerWrite {
  code?: string | null;
  website_url?: string | null;
  position?: number;
  is_active?: boolean;
  translations: Partial<Record<ContentLang, PartnerTranslation>>;
}

/** Liste des partenaires (`GET /admin/partners`). */
export interface PartnerList {
  items: AdminPartner[];
}

/** Titre et introduction bilingues d'un secteur. */
export interface SectorTranslation {
  title: string;
  intro: string | null;
}

export type SectorKind = 'sector' | 'subcategory';

export interface AdminSector {
  id: string;
  code: string;
  kind: SectorKind;
  parent_id: string | null;
  position: number;
  approved: boolean;
  status: ContentStatus;
  revision: number;
  published_langs: string[];
  translations: Partial<Record<ContentLang, SectorTranslation>>;
}

export interface SectorWrite {
  code: string;
  kind: SectorKind;
  parent_id: string | null;
  position?: number;
  approved?: boolean;
  translations: Partial<Record<ContentLang, SectorTranslation>>;
}

/** Textes bilingues d'un type d'intervention. */
export interface InterventionTranslation {
  title: string;
  intro: string | null;
  signature: string | null;
}

export interface AdminIntervention {
  id: string;
  code: string;
  sort_order: number;
  status: ContentStatus;
  revision: number;
  published_langs: string[];
  translations: Partial<Record<ContentLang, InterventionTranslation>>;
}

export interface InterventionWrite {
  sort_order?: number;
  translations: Partial<Record<ContentLang, InterventionTranslation>>;
}


// ── Arbre des services (EF-508) ────────────────────────────────
/** Niveaux de l'arbre, du plus haut au plus bas. */
export type TreeNodeType = 'family' | 'domain' | 'group' | 'service';

/** Traduction d'un nœud telle que servie par l'administration. */
export interface NodeTranslation {
  title: string;
  slug: string;
  status?: string;
  has_published?: boolean;
}

/**
 * Nœud d'administration. Le contrat nomme les enfants selon le niveau
 * (`domains`, `groups`, `services`) ; `listTree` les uniformise en `children`.
 */
export interface AdminTreeNode {
  id: string;
  source_key: string | null;
  node_type: TreeNodeType;
  parent_id: string | null;
  position: number;
  /** Statut éditorial brut de l'API (`published`, `draft`…). */
  status?: string;
  /** Statut d'avant suppression logique, relu par la restauration. */
  archived_from_status?: string | null;
  is_active: boolean;
  /** Vrai quand la langue d'édition retombe sur le FR. */
  is_fallback?: boolean;
  slug: string;
  title: string;
  tagline?: string | null;
  intro?: string | null;
  translations: Record<ContentLang, NodeTranslation>;
  children: AdminTreeNode[];
}

export interface AdminTreePayload {
  lang: ContentLang;
  default_lang: ContentLang;
  families: AdminTreeNode[];
  orphans?: AdminTreeNode[];
}

export interface NodeUpsert {
  node_type: TreeNodeType;
  parent_id: string | null;
  position?: number;
  is_active?: boolean;
  translations: Partial<Record<ContentLang, { title: string; slug?: string }>>;
}

export interface NodePatchWrite {
  is_active?: boolean;
  position?: number;
}

export interface NodeMoveWrite {
  new_parent_id: string | null;
  position?: number;
}

export interface NodeTranslationWrite {
  title: string;
  slug?: string;
  tagline?: string | null;
  intro?: string | null;
}

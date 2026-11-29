import type { MockRequest, MockResponse } from './backend';
import type {
  AdminIntervention,
  AdminPartner,
  AdminSector,
  AdminTeamMember,
  ContentLang,
  ContentStatus,
} from '../types';

/**
 * Mock des référentiels éditoriaux (partenaires, secteurs, interventions,
 * équipe). Il ne sert qu'au mode `mock` (développement hors ligne) : le mode
 * `http` appelle le Backend, seule autorité de publication et de RBAC.
 */

type Guard = (module: string, action: string, lang?: string) => MockResponse | { account: unknown };

export interface EditorialHelpers {
  problem: (status: number, code: string, detail: string) => MockResponse;
  requirePages: Guard;
  requireSessionAndCsrf: (request: MockRequest) => MockResponse | null;
}

interface Store {
  partners: AdminPartner[];
  sectors: AdminSector[];
  interventions: AdminIntervention[];
  team: AdminTeamMember[];
}

const LANGS: ContentLang[] = ['fr', 'en'];

function translations<T>(fr: T, en: T): Partial<Record<ContentLang, T>> {
  return { fr, en };
}

function seeded(): Store {
  const sectorId = (code: string) => `sector-${code}`;
  const sectors: AdminSector[] = [
    { id: sectorId('public'), code: 'public', kind: 'sector' as const, parent_id: null, position: 1, approved: false },
    { id: sectorId('prive'), code: 'prive', kind: 'sector' as const, parent_id: null, position: 2, approved: false },
    { id: sectorId('non-gouvernemental'), code: 'non-gouvernemental', kind: 'sector' as const, parent_id: null, position: 3, approved: false },
  ].map((item) => ({
    ...item,
    status: 'published' as ContentStatus,
    revision: 1,
    published_langs: ['fr', 'en'],
    translations: translations(
      { title: item.code === 'public' ? 'Public' : item.code === 'prive' ? 'Privé' : 'Non-gouvernemental', intro: null },
      { title: item.code === 'public' ? 'Public' : item.code === 'prive' ? 'Private' : 'Non-Governmental', intro: null },
    ),
  }));

  return {
    partners: [
      {
        id: 'partner-alpha',
        code: 'partner-1',
        logo_media_id: null,
        website_url: null,
        position: 1,
        is_active: true,
        status: 'published',
        revision: 1,
        published_langs: ['fr', 'en'],
        translations: translations(
          { name: 'Partenaire Alpha', description: 'Exemple de partenariat.' },
          { name: 'Partner Alpha', description: 'Sample partnership.' },
        ),
      },
    ],
    sectors,
    interventions: [
      {
        id: 'intervention-recurrentes',
        code: 'recurrentes',
        sort_order: 1,
        status: 'published',
        revision: 1,
        published_langs: ['fr', 'en'],
        translations: translations(
          { title: 'Récurrentes', intro: 'Interventions récurrentes.', signature: null },
          { title: 'Recurring', intro: 'Recurring engagements.', signature: null },
        ),
      },
      {
        id: 'intervention-ponctuelles',
        code: 'ponctuelles',
        sort_order: 2,
        status: 'published',
        revision: 1,
        published_langs: ['fr', 'en'],
        translations: translations(
          { title: 'Ponctuelles', intro: 'Interventions ponctuelles.', signature: null },
          { title: 'One-off', intro: 'One-off engagements.', signature: null },
        ),
      },
    ],
    team: [
      {
        id: 'team-fondateur',
        code: 'fondateur',
        position: 1,
        is_founder: true,
        is_active: true,
        email: null,
        linkedin_url: null,
        translations: translations(
          { full_name: 'Assane KANE', role: 'Fondateur', bio: null },
          { full_name: 'Assane KANE', role: 'Founder', bio: null },
        ),
      },
    ],
  };
}

let store: Store = seeded();

/** Remet le mock à son état initial (tests et rechargement). */
export function resetEditorialMock(): void {
  store = seeded();
}

function createId(prefix: string): string {
  return `${prefix}-${Math.random().toString(36).slice(2, 10)}`;
}

function publishTranslations<T>(entity: { translations: Partial<Record<ContentLang, T>> }) {
  return LANGS.filter((lang) => entity.translations[lang]);
}

/** Routeur mock des quatre référentiels ; `null` si la route n'est pas couverte. */
export function handleEditorial(
  request: MockRequest,
  helpers: EditorialHelpers,
): MockResponse | null {
  const { problem, requirePages, requireSessionAndCsrf } = helpers;
  const body = (request.body ?? {}) as Record<string, unknown>;
  const path = request.path;

  const workflow = path.match(
    /^\/admin\/(partners|sectors|intervention-types)\/([^/]+)\/(submit-review|approve|reject|publish)$/,
  );
  if (workflow && request.method === 'POST') {
    const [, kind, id, action] = workflow;
    const guard = requirePages('pages', action === 'publish' ? 'publish' : action === 'submit-review' ? 'edit' : 'review');
    if ('status' in guard) return guard;
    const failure = requireSessionAndCsrf(request);
    if (failure) return failure;
    const collection: { id: string; status: ContentStatus; revision: number }[] | undefined =
      kind === 'partners' ? store.partners : kind === 'sectors' ? store.sectors : store.interventions;
    const entity = collection?.find((item) => item.id === id);
    if (!entity) return problem(404, 'CONTENT_NOT_FOUND', 'Contenu introuvable.');
    if (typeof body.revision !== 'number' || body.revision !== entity.revision) {
      return problem(409, 'CONFLICT', 'Révision périmée.');
    }
    const transitions: Record<string, { from: ContentStatus; to: ContentStatus }> = {
      'submit-review': { from: 'draft', to: 'in_review' },
      approve: { from: 'in_review', to: 'approved' },
      reject: { from: 'in_review', to: 'draft' },
      publish: { from: 'approved', to: 'published' },
    };
    const target = transitions[action];
    if (entity.status !== target.from) {
      return problem(409, 'INVALID_TRANSITION', `Transition impossible depuis ${entity.status}.`);
    }
    if (action !== 'publish') entity.status = target.to;
    if (action === 'publish') {
      entity.status = 'published';
      const full = entity as unknown as {
        translations: Partial<Record<ContentLang, unknown>>;
        published_langs: string[];
      };
      full.published_langs = publishTranslations(full);
    }
    entity.revision += 1;
    return { status: 200, body: entity };
  }

  // ── Partenaires ──
  if (path === '/admin/partners' && request.method === 'GET') {
    const guard = requirePages('pages', 'view');
    if ('status' in guard) return guard;
    return { status: 200, body: { items: store.partners } };
  }
  if (path === '/admin/partners' && request.method === 'POST') {
    const guard = requirePages('pages', 'edit');
    if ('status' in guard) return guard;
    const failure = requireSessionAndCsrf(request);
    if (failure) return failure;
    const input = body as unknown as Omit<AdminPartner, 'id' | 'published_langs'>;
    if (!(input.translations?.fr as { name?: string } | undefined)?.name) {
      return problem(422, 'VALIDATION_ERROR', 'Nom FR requis.');
    }
    const partner: AdminPartner = {
      ...input,
      id: createId('partner'),
      status: 'draft',
      revision: 0,
      published_langs: [],
    };
    store.partners.push(partner);
    return { status: 201, body: partner };
  }
  const partnerMatch = path.match(/^\/admin\/partners\/([^/]+)$/);
  if (partnerMatch) {
    const guard = requirePages('pages', request.method === 'DELETE' ? 'delete' : 'edit');
    if ('status' in guard) return guard;
    const failure = requireSessionAndCsrf(request);
    if (failure) return failure;
    const partner = store.partners.find((item) => item.id === partnerMatch[1]);
    if (!partner) return problem(404, 'CONTENT_NOT_FOUND', 'Partenaire introuvable.');
    if (request.method === 'DELETE') {
      store.partners = store.partners.filter((item) => item.id !== partner.id);
      return { status: 204 };
    }
    Object.assign(partner, body, { status: 'draft', revision: partner.revision + 1 });
    return { status: 200, body: partner };
  }

  // ── Secteurs ──
  if (path === '/admin/sectors' && request.method === 'GET') {
    const guard = requirePages('pages', 'view');
    if ('status' in guard) return guard;
    return { status: 200, body: store.sectors };
  }
  if (path === '/admin/sectors' && request.method === 'POST') {
    const guard = requirePages('pages', 'create');
    if ('status' in guard) return guard;
    const failure = requireSessionAndCsrf(request);
    if (failure) return failure;
    const input = body as unknown as Omit<AdminSector, 'id' | 'published_langs'>;
    if (input.approved) {
      const publishGuard = requirePages('pages', 'publish');
      if ('status' in publishGuard) return publishGuard;
    }
    const sector: AdminSector = {
      ...input,
      id: createId('sector'),
      status: 'draft',
      revision: 0,
      published_langs: [],
    };
    store.sectors.push(sector);
    return { status: 201, body: sector };
  }
  const sectorMatch = path.match(/^\/admin\/sectors\/([^/]+)$/);
  if (sectorMatch) {
    const guard = requirePages('pages', request.method === 'DELETE' ? 'delete' : 'edit');
    if ('status' in guard) return guard;
    const failure = requireSessionAndCsrf(request);
    if (failure) return failure;
    const sector = store.sectors.find((item) => item.id === sectorMatch[1]);
    if (!sector) return problem(404, 'CONTENT_NOT_FOUND', 'Secteur introuvable.');
    if (request.method === 'DELETE') {
      if (store.sectors.some((item) => item.parent_id === sector.id)) {
        return problem(409, 'CONFLICT', 'Supprimez d’abord les sous-catégories.');
      }
      store.sectors = store.sectors.filter((item) => item.id !== sector.id);
      return { status: 204 };
    }
    const input = body as unknown as Partial<AdminSector>;
    if (input.kind && input.kind !== sector.kind) {
      return problem(422, 'VALIDATION_ERROR', 'Type figé après création.');
    }
    if (input.approved && !sector.approved) {
      const publishGuard = requirePages('pages', 'publish');
      if ('status' in publishGuard) return publishGuard;
    }
    Object.assign(sector, input, { status: 'draft', revision: sector.revision + 1 });
    return { status: 200, body: sector };
  }

  // ── Types d'intervention ──
  if (path === '/admin/intervention-types' && request.method === 'GET') {
    const guard = requirePages('pages', 'view');
    if ('status' in guard) return guard;
    return { status: 200, body: store.interventions };
  }
  const interventionMatch = path.match(/^\/admin\/intervention-types\/([^/]+)$/);
  if (interventionMatch && request.method === 'PATCH') {
    const guard = requirePages('pages', 'edit');
    if ('status' in guard) return guard;
    const failure = requireSessionAndCsrf(request);
    if (failure) return failure;
    const item = store.interventions.find((entry) => entry.id === interventionMatch[1]);
    if (!item) return problem(404, 'CONTENT_NOT_FOUND', 'Type d’intervention introuvable.');
    const input = body as unknown as Partial<AdminIntervention>;
    Object.assign(item, input, { status: 'draft', revision: item.revision + 1 });
    return { status: 200, body: item };
  }

  // ── Équipe (publication immédiate) ──
  if (path === '/admin/team' && request.method === 'GET') {
    const guard = requirePages('team', 'view');
    if ('status' in guard) return guard;
    return { status: 200, body: store.team };
  }
  if (path === '/admin/team' && request.method === 'POST') {
    const guard = requirePages('team', 'create');
    if ('status' in guard) return guard;
    const failure = requireSessionAndCsrf(request);
    if (failure) return failure;
    const input = body as unknown as Omit<AdminTeamMember, 'id'>;
    const member: AdminTeamMember = { ...input, id: createId('team') };
    if (member.is_founder) store.team.forEach((item) => (item.is_founder = false));
    store.team.push(member);
    return { status: 201, body: member };
  }
  const teamMatch = path.match(/^\/admin\/team\/([^/]+)$/);
  if (teamMatch) {
    const guard = requirePages('team', request.method === 'DELETE' ? 'delete' : 'edit');
    if ('status' in guard) return guard;
    const failure = requireSessionAndCsrf(request);
    if (failure) return failure;
    const member = store.team.find((item) => item.id === teamMatch[1]);
    if (!member) return problem(404, 'CONTENT_NOT_FOUND', 'Membre introuvable.');
    if (request.method === 'DELETE') {
      if (member.is_founder) {
        return problem(409, 'FOUNDER_PROTECTED', 'Le fondateur ne peut pas être supprimé.');
      }
      store.team = store.team.filter((item) => item.id !== member.id);
      return { status: 204 };
    }
    const input = body as unknown as Partial<AdminTeamMember>;
    if (input.is_founder) store.team.forEach((item) => (item.is_founder = false));
    Object.assign(member, input);
    return { status: 200, body: member };
  }

  return null;
}

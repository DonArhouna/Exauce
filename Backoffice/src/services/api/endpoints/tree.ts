import { apiRequest } from '../client';
import type {
  AdminTreeNode,
  AdminTreePayload,
  ContentLang,
  NodeMoveWrite,
  NodePatchWrite,
  NodeTranslation,
  NodeTranslationWrite,
  NodeUpsert,
  TreeNodeType,
} from '../types';

/** Clé de descendance du contrat pour chaque niveau (uniformisée en `children`). */
const CHILD_KEY: Partial<Record<TreeNodeType, 'domains' | 'groups' | 'services'>> = {
  family: 'domains',
  domain: 'groups',
  group: 'services',
};

type RawNode = Omit<AdminTreeNode, 'children'> & {
  children?: RawNode[];
  domains?: RawNode[];
  groups?: RawNode[];
  services?: RawNode[];
};

/** Normalise un nœud : enfants sous `children`, traductions complètes FR/EN. */
function normalize(node: RawNode): AdminTreeNode {
  const key = CHILD_KEY[node.node_type];
  // L'API nomme les enfants par niveau ; le mock renvoie déjà `children`.
  const children = key ? (node[key] ?? (node.children as RawNode[] | undefined) ?? []) : [];
  const translations = { fr: { title: '', slug: '' }, en: { title: '', slug: '' } } as Record<
    ContentLang,
    NodeTranslation
  >;
  for (const lang of ['fr', 'en'] as ContentLang[]) {
    const row = node.translations?.[lang];
    translations[lang] = {
      title: row?.title ?? '',
      slug: row?.slug ?? '',
      status: row?.status,
      has_published: row?.has_published,
    };
  }
  return { ...node, translations, children: children.map(normalize) };
}

/**
 * `GET /admin/content/tree` — arbre complet, brouillons compris ;
 * `includeArchived` ajoute les nœuds en suppression logique (restaurables).
 */
export async function listTree(
  lang: ContentLang = 'fr',
  options: { includeArchived?: boolean } = {},
): Promise<AdminTreePayload> {
  const payload = await apiRequest<AdminTreePayload & { families: RawNode[] }>(
    '/admin/content/tree',
    { query: options.includeArchived ? { lang, include_archived: 'true' } : { lang } },
  );
  return { ...payload, families: payload.families.map(normalize) };
}

/** `POST /admin/content/tree` — création d'un brouillon (`tree:create`). */
export async function createTreeNode(input: NodeUpsert): Promise<AdminTreeNode> {
  return apiRequest<AdminTreeNode>('/admin/content/tree', { method: 'POST', body: input });
}

/** `PATCH /admin/tree/{id}` — activation immédiate et rang (`tree:move`). */
export async function patchTreeNode(id: string, input: NodePatchWrite): Promise<AdminTreeNode> {
  return apiRequest<AdminTreeNode>(`/admin/tree/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: input,
  });
}

/** `POST /admin/tree/{id}/move` — déplacement ou réordonnancement (`tree:move`). */
export async function moveTreeNode(id: string, input: NodeMoveWrite): Promise<AdminTreeNode> {
  return apiRequest<AdminTreeNode>(`/admin/tree/${encodeURIComponent(id)}/move`, {
    method: 'POST',
    body: input,
  });
}

/** `PUT /admin/content/node/{id}/translation/{lang}` — renommage (`tree:edit`). */
export async function putNodeTranslation(
  id: string,
  lang: ContentLang,
  input: NodeTranslationWrite,
): Promise<AdminTreeNode> {
  return apiRequest<AdminTreeNode>(
    `/admin/content/node/${encodeURIComponent(id)}/translation/${lang}`,
    { method: 'PUT', body: { data: input } },
  );
}

/** `DELETE /admin/tree/{id}` — suppression logique (`tree:delete`). */
export async function deleteTreeNode(id: string, cascade = false): Promise<void> {
  await apiRequest<void>(`/admin/tree/${encodeURIComponent(id)}`, {
    method: 'DELETE',
    query: cascade ? { cascade: 'true' } : undefined,
  });
}

/** `POST /admin/tree/{id}/restore` — sort un nœud archivé (`tree:delete`). */
export async function restoreTreeNode(id: string): Promise<AdminTreeNode> {
  return apiRequest<AdminTreeNode>(`/admin/tree/${encodeURIComponent(id)}/restore`, {
    method: 'POST',
  });
}

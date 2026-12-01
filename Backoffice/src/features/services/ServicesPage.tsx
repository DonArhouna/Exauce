import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';import { ChevronDown, ChevronUp, Eye, EyeOff, Network, Pencil, Plus, RotateCcw, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import {
  Alert,
  Badge,
  Button,
  EmptyState,
  Field,
  Input,
  Modal,
  Skeleton,
} from '@/components/ui';
import { useToast } from '@/components/ui/useToast';
import {
  createTreeNode,
  deleteTreeNode,
  listTree,
  moveTreeNode,
  patchTreeNode,
  putNodeTranslation,
  restoreTreeNode,
} from '@/services/api/endpoints/tree';
import { ApiError } from '@/services/api/problem';
import type {
  AdminTreeNode,
  ContentLang,
  NodeTranslationWrite,
  TreeNodeType,
} from '@/services/api/types';
import { hasAnyPermission } from '@/services/auth/permissions';
import { useAuth } from '@/services/auth/useAuth';
import { useEditionLanguage } from '@/services/edition/useEditionLanguage';

/** Type d'enfant attendu sous chaque niveau de nœud. */
const CHILD_TYPE: Partial<Record<TreeNodeType, TreeNodeType>> = {
  family: 'domain',
  domain: 'group',
  group: 'service',
};

interface NodeFormState {
  title: Record<ContentLang, string>;
  slug: Record<ContentLang, string>;
}

const EMPTY_FORM: NodeFormState = { title: { fr: '', en: '' }, slug: { fr: '', en: '' } };

/** Aplatit l'arbre affiché : recherche du nœud glissé à la souris. */
function flattenTree(nodes: AdminTreeNode[]): AdminTreeNode[] {
  return nodes.flatMap((node) => [node, ...flattenTree(node.children)]);
}

function toForm(node: AdminTreeNode): NodeFormState {
  return {
    title: {
      fr: node.translations?.fr?.title ?? '',
      en: node.translations?.en?.title ?? '',
    },
    slug: {
      fr: node.translations?.fr?.slug ?? '',
      en: node.translations?.en?.slug ?? '',
    },
  };
}

/** Titre affiché dans la langue d'édition, repli FR sinon (badge is_fallback). */
function displayTitle(node: AdminTreeNode, lang: ContentLang): { title: string; fallback: boolean } {
  const localized = node.translations?.[lang]?.title;
  if (localized) return { title: localized, fallback: false };
  return { title: node.translations?.fr?.title || node.title, fallback: lang !== 'fr' };
}

/**
 * Arbre des services (`/services`) : familles → domaines → groupes →
 * prestations. Pas de suppression (absente du contrat EF-508) ; le
 * renommage passe par les traductions par langue.
 */
export default function ServicesPage() {
  const { t } = useTranslation();
  const { user, permissions } = useAuth();
  const { lang: editionLang } = useEditionLanguage();
  const toast = useToast();
  const queryClient = useQueryClient();

  const canCreate = hasAnyPermission(permissions, 'tree', 'create');
  const canEdit = hasAnyPermission(permissions, 'tree', 'edit');
  const canMove = hasAnyPermission(permissions, 'tree', 'move');
  const canDelete = hasAnyPermission(permissions, 'tree', 'delete');
  const isAdmin = (user?.roles ?? []).some((role) => role === 'admin' || role === 'super_admin');
  // La restauration est réservée aux administrateurs (familles et domaines
  // redeviennent publics d'un coup).
  const canRestore = canDelete && isAdmin;

  const [renaming, setRenaming] = useState<AdminTreeNode | null>(null);
  const [creating, setCreating] = useState<{ parent: AdminTreeNode | null; type: TreeNodeType } | null>(null);
  const [form, setForm] = useState<NodeFormState>(EMPTY_FORM);
  const [formError, setFormError] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<AdminTreeNode | null>(null);
  const [cascade, setCascade] = useState(false);
  const [showArchived, setShowArchived] = useState(false);

  const list = useQuery({
    queryKey: ['services-tree', showArchived],
    queryFn: () => listTree('fr', { includeArchived: showArchived }),
  });
  const families = list.data?.families ?? [];

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['services-tree'] });
  const close = () => {
    setRenaming(null);
    setCreating(null);
    setForm(EMPTY_FORM);
    setFormError(null);
  };

  const reportError = (error: unknown) => {
    if (error instanceof ApiError) {
      setFormError(error.problem.detail ?? t('tree.toasts.error'));
      return;
    }
    setFormError(t('tree.toasts.error'));
  };

  const toggle = useMutation({
    mutationFn: (node: AdminTreeNode) =>
      patchTreeNode(node.id, { is_active: !node.is_active }),
    onSuccess: () => {
      void invalidate();
      toast.push({ tone: 'success', title: t('tree.toasts.updated') });
    },
    onError: () => toast.push({ tone: 'error', title: t('tree.toasts.error') }),
  });

  const move = useMutation({
    mutationFn: ({ node, position }: { node: AdminTreeNode; position: number }) =>
      moveTreeNode(node.id, { new_parent_id: node.parent_id, position }),
    onSuccess: () => {
      void invalidate();
      toast.push({ tone: 'success', title: t('tree.toasts.moved') });
    },
    onError: () => toast.push({ tone: 'error', title: t('tree.toasts.error') }),
  });

  const rename = useMutation({
    mutationFn: async (node: AdminTreeNode) => {
      const fr: NodeTranslationWrite = { title: form.title.fr.trim(), slug: form.slug.fr.trim() || undefined };
      await putNodeTranslation(node.id, 'fr', fr);
      await putNodeTranslation(node.id, 'en', {
        title: form.title.en.trim() || form.title.fr.trim(),
        slug: form.slug.en.trim() || undefined,
      });
    },
    onSuccess: () => {
      close();
      void invalidate();
      toast.push({ tone: 'success', title: t('tree.toasts.updated') });
    },
    onError: reportError,
  });

  const create = useMutation({
    mutationFn: () =>
      createTreeNode({
        node_type: creating!.type,
        parent_id: creating!.parent?.id ?? null,
        translations: {
          fr: { title: form.title.fr.trim() },
          en: { title: form.title.en.trim() || form.title.fr.trim() },
        },
      }),
    onSuccess: () => {
      close();
      void invalidate();
      toast.push({ tone: 'success', title: t('tree.toasts.created') });
    },
    onError: reportError,
  });

  const remove = useMutation({
    mutationFn: ({ node, cascade: withChildren }: { node: AdminTreeNode; cascade: boolean }) =>
      deleteTreeNode(node.id, withChildren),
    onSuccess: () => {
      setPendingDelete(null);
      setCascade(false);
      void invalidate();
      toast.push({ tone: 'success', title: t('tree.toasts.deleted') });
    },
    onError: (error) => {
      setPendingDelete(null);
      toast.push({
        tone: 'error',
        title:
          error instanceof ApiError
            ? (error.problem.detail ?? t('tree.toasts.error'))
            : t('tree.toasts.error'),
      });
    },
  });

  const restore = useMutation({
    mutationFn: (node: AdminTreeNode) => restoreTreeNode(node.id),
    onSuccess: () => {
      void invalidate();
      toast.push({ tone: 'success', title: t('tree.toasts.restored') });
    },
    onError: (error) =>
      toast.push({
        tone: 'error',
        title:
          error instanceof ApiError
            ? (error.problem.detail ?? t('tree.toasts.error'))
            : t('tree.toasts.error'),
      }),
  });

  const busy = rename.isPending || create.isPending;

  const renderRow = (node: AdminTreeNode, siblings: AdminTreeNode[], depth: number) => {
    const { title, fallback } = displayTitle(node, editionLang);
    const index = siblings.indexOf(node);
    const childType = CHILD_TYPE[node.node_type];
    const archived = node.status === 'archived';
    const indent = ['pl-0', 'pl-6', 'pl-12', 'pl-[4.5rem]'][depth];
    return (
      <li key={node.id} className={`list-none ${indent}`}>
        <div
          draggable={canMove && !archived}
          onDragStart={(event) => {
            event.dataTransfer.setData('text/plain', node.id);
            event.dataTransfer.effectAllowed = 'move';
          }}
          onDragOver={(event) => {
            if (!canMove) return;
            event.preventDefault();
            event.dataTransfer.dropEffect = 'move';
          }}
          onDrop={(event) => {
            event.preventDefault();
            const draggedId = event.dataTransfer.getData('text/plain');
            if (!draggedId || draggedId === node.id) return;
            // Déposer sur un nœud place le nœud glissé à sa position, sous le
            // même parent : la souris et les boutons produisent le même appel.
            const dragged = flattenTree(families).find((entry) => entry.id === draggedId);
            if (dragged) move.mutate({ node: dragged, position: node.position });
          }}
          className={`flex flex-wrap items-center justify-between gap-2 rounded-card border border-line px-3 py-2 ${
            canMove ? 'cursor-grab' : ''
          } ${node.is_active ? '' : 'opacity-60'}`}
        >
          <div className="flex min-w-0 items-center gap-2">
            <Badge tone="neutral">{t(`tree.levels.${node.node_type}`)}</Badge>
            <span className="truncate text-sm font-medium text-ink">{title}</span>
            {fallback ? <Badge tone="warning">{t('tree.fallback')}</Badge> : null}
            {archived ? <Badge tone="neutral">{t('tree.archived')}</Badge> : null}
            {!node.is_active && !archived ? (
              <Badge tone="neutral">{t('tree.inactive')}</Badge>
            ) : null}
            {node.source_key ? (
              <span className="font-mono text-xs text-muted">{node.source_key}</span>
            ) : null}
          </div>
          <div className="flex flex-wrap items-center gap-1">
            {archived && canRestore ? (
              <Button
                variant="ghost"
                size="sm"
                aria-label={t('tree.restore', { name: title })}
                disabled={restore.isPending}
                onClick={() => restore.mutate(node)}
              >
                <RotateCcw className="h-4 w-4" aria-hidden="true" />
              </Button>
            ) : null}
            {canMove && !archived ? (
              <>
                <Button
                  variant="ghost"
                  size="sm"
                  aria-label={t('tree.moveUp', { name: title })}
                  disabled={index === 0 || move.isPending}
                  onClick={() =>
                    move.mutate({ node, position: siblings[index - 1].position })
                  }
                >
                  <ChevronUp className="h-4 w-4" aria-hidden="true" />
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  aria-label={t('tree.moveDown', { name: title })}
                  disabled={index === siblings.length - 1 || move.isPending}
                  onClick={() =>
                    move.mutate({ node, position: siblings[index + 1].position })
                  }
                >
                  <ChevronDown className="h-4 w-4" aria-hidden="true" />
                </Button>
              </>
            ) : null}
            {canEdit && !archived ? (
              <>
                <Button
                  variant="ghost"
                  size="sm"
                  aria-label={
                    node.is_active ? t('tree.deactivate', { name: title }) : t('tree.activate', { name: title })
                  }
                  disabled={toggle.isPending}
                  onClick={() => toggle.mutate(node)}
                >
                  {node.is_active ? (
                    <EyeOff className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <Eye className="h-4 w-4" aria-hidden="true" />
                  )}
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  aria-label={t('tree.rename', { name: title })}
                  onClick={() => {
                    setRenaming(node);
                    setForm(toForm(node));
                    setFormError(null);
                  }}
                >
                  <Pencil className="h-4 w-4" aria-hidden="true" />
                </Button>
              </>
            ) : null}
            {canDelete && !archived ? (
              <Button
                variant="ghost"
                size="sm"
                aria-label={t('tree.delete.open', { name: title })}
                onClick={() => {
                  setPendingDelete(node);
                  setCascade(false);
                }}
              >
                <Trash2 className="h-4 w-4" aria-hidden="true" />
              </Button>
            ) : null}
            {canCreate && childType && !archived ? (
              <Button
                variant="ghost"
                size="sm"
                aria-label={t('tree.addOne', { name: title })}
                onClick={() => {
                  setCreating({ parent: node, type: childType });
                  setForm(EMPTY_FORM);
                  setFormError(null);
                }}
              >
                <Plus className="h-4 w-4" aria-hidden="true" />
              </Button>
            ) : null}
          </div>
        </div>
        {node.children.length > 0 ? (
          <ul className="mt-2 space-y-2">
            {node.children.map((child) => renderRow(child, node.children, depth + 1))}
          </ul>
        ) : null}
      </li>
    );
  };

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-ink">{t('tree.title')}</h1>
          <p className="mt-1 max-w-2xl text-sm text-ink-muted">{t('tree.subtitle')}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {canCreate ? (
            <Button
              onClick={() => {
                setCreating({ parent: null, type: 'family' });
                setForm(EMPTY_FORM);
                setFormError(null);
              }}
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              {t('tree.createFamily')}
            </Button>
          ) : null}
          {canRestore ? (
            <Button
              variant="secondary"
              aria-pressed={showArchived}
              onClick={() => setShowArchived((value) => !value)}
            >
              {showArchived ? t('tree.hideArchived') : t('tree.showArchived')}
            </Button>
          ) : null}
        </div>
      </header>

      {list.isError ? (
        <Alert tone="danger" title={t('tree.loadError')}>
          {t('common.retryHint')}
        </Alert>
      ) : null}

      {list.isLoading ? (
        <Skeleton className="h-64 w-full" />
      ) : families.length === 0 ? (
        <EmptyState
          icon={Network}
          title={t('tree.empty.title')}
          description={t('tree.empty.description')}
        />
      ) : (
        <div className="space-y-6">
          {families.map((family) => (
            <section
              key={family.id}
              aria-label={displayTitle(family, editionLang).title}
              className="space-y-2 rounded-card border border-line p-3"
            >
              <ul className="space-y-2">{renderRow(family, families, 0)}</ul>
            </section>
          ))}
        </div>
      )}

      <Modal
        open={renaming !== null || creating !== null}
        onClose={close}
        title={
          renaming
            ? t('tree.renameTitle')
            : creating
              ? creating.parent
                ? t('tree.addOne', { name: displayTitle(creating.parent, editionLang).title })
                : t('tree.createTitle', { type: t(`tree.levels.${creating.type}`) })
              : ''
        }
        description={t('tree.fields.slugHint')}
        footer={
          <>
            <Button variant="secondary" onClick={close}>
              {t('common.cancel')}
            </Button>
            <Button
              isLoading={busy}
              disabled={!form.title.fr.trim()}
              onClick={() => (renaming ? rename.mutate(renaming) : create.mutate())}
            >
              {t('common.save')}
            </Button>
          </>
        }
      >
        <form className="space-y-3" onSubmit={(event) => event.preventDefault()}>
          {(['fr', 'en'] as ContentLang[]).map((lang) => (
            <fieldset key={lang} className="space-y-2 rounded-card border border-line p-3">
              <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-muted">
                {t(`language.${lang}`)}
              </legend>
              <Field
                id={`tree-title-${lang}`}
                label={t('tree.fields.title', { lang: t(`language.${lang}`) })}
                required={lang === 'fr'}
              >
                <Input
                  id={`tree-title-${lang}`}
                  value={form.title[lang]}
                  onChange={(event) =>
                    setForm({ ...form, title: { ...form.title, [lang]: event.target.value } })
                  }
                />
              </Field>
              <Field id={`tree-slug-${lang}`} label={t('tree.fields.slug', { lang: t(`language.${lang}`) })}>
                <Input
                  id={`tree-slug-${lang}`}
                  value={form.slug[lang]}
                  disabled={
                    Boolean(renaming) &&
                    (renaming?.node_type === 'family' || renaming?.node_type === 'domain') &&
                    !isAdmin
                  }
                  onChange={(event) =>
                    setForm({ ...form, slug: { ...form.slug, [lang]: event.target.value } })
                  }
                />
                {renaming &&
                (renaming.node_type === 'family' || renaming.node_type === 'domain') &&
                !isAdmin ? (
                  <p className="text-xs text-ink-muted">{t('tree.fields.slugAdminOnly')}</p>
                ) : null}
              </Field>
            </fieldset>
          ))}
          {formError ? (
            <p role="alert" className="text-sm font-medium text-status-danger">
              {formError}
            </p>
          ) : null}
        </form>
      </Modal>

      <Modal
        open={pendingDelete !== null}
        onClose={() => setPendingDelete(null)}
        title={t('tree.delete.title')}
        description={t('tree.delete.description', {
          name: pendingDelete ? displayTitle(pendingDelete, editionLang).title : '',
        })}
        footer={
          <>
            <Button variant="secondary" onClick={() => setPendingDelete(null)}>
              {t('common.cancel')}
            </Button>
            <Button
              variant="danger"
              isLoading={remove.isPending}
              onClick={() => pendingDelete && remove.mutate({ node: pendingDelete, cascade })}
            >
              {t('common.delete')}
            </Button>
          </>
        }
      >
        <div className="space-y-3 text-sm text-ink">
          <p className="text-ink-muted">{t('tree.delete.hint')}</p>
          {pendingDelete && pendingDelete.children.length > 0 ? (
            <label className="flex items-start gap-2">
              <input
                type="checkbox"
                checked={cascade}
                disabled={!isAdmin}
                onChange={(event) => setCascade(event.target.checked)}
              />
              <span>{t('tree.delete.cascade')}</span>
            </label>
          ) : null}
        </div>
      </Modal>
    </div>
  );
}

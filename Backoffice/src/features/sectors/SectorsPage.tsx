import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Building2, Pencil, Plus, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import {
  Alert,
  Badge,
  Button,
  ConfirmDialog,
  EmptyState,
  Field,
  Input,
  Modal,
  Select,
  Skeleton,
  Textarea,
} from '@/components/ui';
import { useToast } from '@/components/ui/useToast';
import { ContentStatusPill, ContentWorkflowActions } from '@/components/shared/ContentWorkflow';
import {
  createSector,
  deleteSector,
  listSectors,
  updateSector,
} from '@/services/api/endpoints/sectors';
import { ApiError } from '@/services/api/problem';
import type { AdminSector, ContentLang, SectorKind, SectorWrite } from '@/services/api/types';
import { hasPermission } from '@/services/auth/permissions';
import { useAuth } from '@/services/auth/useAuth';

const LANGS: ContentLang[] = ['fr', 'en'];
const BASE = '/admin/sectors';

interface FormState {
  code: string;
  kind: SectorKind;
  parent_id: string;
  position: string;
  approved: boolean;
  translations: Record<ContentLang, { title: string; intro: string }>;
}

const EMPTY_FORM: FormState = {
  code: '',
  kind: 'sector',
  parent_id: '',
  position: '',
  approved: false,
  translations: {
    fr: { title: '', intro: '' },
    en: { title: '', intro: '' },
  },
};

function toForm(sector?: AdminSector, parentId?: string): FormState {
  return {
    code: sector?.code ?? '',
    kind: sector?.kind ?? (parentId ? 'subcategory' : 'sector'),
    parent_id: sector?.parent_id ?? parentId ?? '',
    position: sector ? String(sector.position) : '',
    approved: sector?.approved ?? false,
    translations: {
      fr: {
        title: sector?.translations.fr?.title ?? '',
        intro: sector?.translations.fr?.intro ?? '',
      },
      en: {
        title: sector?.translations.en?.title ?? '',
        intro: sector?.translations.en?.intro ?? '',
      },
    },
  };
}

function toWrite(form: FormState): SectorWrite {
  const payload: SectorWrite = {
    code: form.code.trim(),
    kind: form.kind,
    parent_id: form.kind === 'subcategory' ? form.parent_id || null : null,
    approved: form.approved,
    translations: {},
  };
  const position = Number.parseInt(form.position, 10);
  if (Number.isInteger(position) && position >= 0) payload.position = position;
  for (const lang of LANGS) {
    payload.translations[lang] = {
      title: form.translations[lang].title.trim(),
      intro: form.translations[lang].intro.trim() || null,
    };
  }
  return payload;
}

/** Secteurs (`/secteurs`) : arbre secteur ⤵ sous-catégories, `approved` visible. */
export default function SectorsPage() {
  const { t } = useTranslation();
  const { permissions } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();

  const canCreate = hasPermission(permissions, 'pages', 'create');
  const canEdit = hasPermission(permissions, 'pages', 'edit');
  const canDelete = hasPermission(permissions, 'pages', 'delete');
  const canPublish = hasPermission(permissions, 'pages', 'publish');

  const [editing, setEditing] = useState<AdminSector | 'new' | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [formError, setFormError] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<AdminSector | null>(null);

  const list = useQuery({ queryKey: ['sectors'], queryFn: listSectors });
  const sectors = useMemo(() => list.data ?? [], [list.data]);
  const roots = useMemo(() => sectors.filter((item) => item.kind === 'sector'), [sectors]);
  const childrenOf = (id: string) => sectors.filter((item) => item.parent_id === id);
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['sectors'] });

  const save = useMutation({
    mutationFn: () =>
      editing && editing !== 'new'
        ? updateSector(editing.id, toWrite(form))
        : createSector(toWrite(form)),
    onSuccess: () => {
      toast.push({
        tone: 'success',
        title: editing && editing !== 'new' ? t('sectors.updated') : t('sectors.saved'),
      });
      setEditing(null);
      setFormError(null);
      void invalidate();
    },
    onError: (error) => {
      setFormError(
        error instanceof ApiError ? (error.problem.detail ?? t('sectors.error')) : t('sectors.error'),
      );
    },
  });

  const remove = useMutation({
    mutationFn: (id: string) => deleteSector(id),
    onSuccess: () => {
      setPendingDelete(null);
      toast.push({ tone: 'success', title: t('sectors.delete.done') });
      void invalidate();
    },
    onError: () => {
      setPendingDelete(null);
      toast.push({ tone: 'error', title: t('sectors.delete.error') });
    },
  });

  const open = (sector: AdminSector | 'new', parentId?: string) => {
    setEditing(sector);
    setForm(toForm(sector === 'new' ? undefined : sector, parentId));
    setFormError(null);
  };

  const setLang = (lang: ContentLang, key: 'title' | 'intro', value: string) =>
    setForm((current) => ({
      ...current,
      translations: { ...current.translations, [lang]: { ...current.translations[lang], [key]: value } },
    }));

  const row = (sector: AdminSector, isChild: boolean) => (
    <div
      key={sector.id}
      className={
        isChild
          ? 'flex flex-wrap items-start justify-between gap-3 rounded-xl border border-line bg-surface px-4 py-3'
          : 'flex flex-wrap items-start justify-between gap-3'
      }
    >
      <div className="min-w-0">
        <span className={isChild ? 'text-sm font-medium text-ink' : 'text-base font-semibold text-ink'}>
          {sector.translations.fr?.title}
        </span>
        <span className="block text-xs text-ink-muted">
          {sector.code} · {sector.kind === 'sector' ? t('sectors.kindSector') : t('sectors.kindSubcategory')}
        </span>
        <div className="mt-2 flex flex-wrap items-center gap-1">
          <ContentStatusPill status={sector.status} />
          <Badge tone={sector.approved ? 'success' : 'warning'}>
            {sector.approved ? t('sectors.approved') : t('sectors.draft')}
          </Badge>
          {LANGS.map((lang) => (
            <Badge key={lang} tone={sector.published_langs.includes(lang) ? 'success' : 'neutral'}>
              {lang.toUpperCase()}
            </Badge>
          ))}
        </div>
        {canEdit ? (
          <div className="mt-2">
            <ContentWorkflowActions basePath={BASE} entity={sector} onUpdated={() => void invalidate()} />
          </div>
        ) : null}
      </div>
      <div className="flex flex-wrap items-center gap-1">
        {canCreate && sector.kind === 'sector' ? (
          <Button variant="secondary" size="sm" onClick={() => open('new', sector.id)}>
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            {t('sectors.addSubcategory')}
          </Button>
        ) : null}
        {canEdit ? (
          <Button
            variant="ghost"
            size="sm"
            aria-label={t('sectors.editOpen', { name: sector.translations.fr?.title })}
            onClick={() => open(sector)}
          >
            <Pencil className="h-4 w-4" aria-hidden="true" />
          </Button>
        ) : null}
        {canDelete ? (
          <Button
            variant="ghost"
            size="sm"
            aria-label={t('sectors.delete.open', { name: sector.translations.fr?.title })}
            onClick={() => setPendingDelete(sector)}
          >
            <Trash2 className="h-4 w-4" aria-hidden="true" />
          </Button>
        ) : null}
      </div>
    </div>
  );

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-ink">{t('sectors.title')}</h1>
          <p className="mt-1 max-w-2xl text-sm text-ink-muted">{t('sectors.subtitle')}</p>
        </div>
        {canCreate ? (
          <Button onClick={() => open('new')}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            {t('sectors.create')}
          </Button>
        ) : null}
      </header>

      {list.isError ? (
        <Alert tone="danger" title={t('sectors.loadError')}>
          {t('common.retryHint')}
        </Alert>
      ) : null}

      {list.isLoading ? (
        <Skeleton className="h-64 w-full" />
      ) : roots.length === 0 ? (
        <EmptyState icon={Building2} title={t('sectors.empty.title')} description={t('sectors.empty.description')} />
      ) : (
        <div className="grid gap-4">
          {roots.map((sector) => {
            const children = childrenOf(sector.id);
            return (
              <section
                key={sector.id}
                aria-label={sector.translations.fr?.title}
                className="space-y-3 rounded-card border border-line bg-surface p-4"
              >
                <div className="flex items-center gap-2">
                  <Building2 className="h-4 w-4 text-turquoise" aria-hidden="true" />
                  {row(sector, false)}
                </div>
                {children.length > 0 ? (
                  <div className="grid gap-2 pl-6">{children.map((child) => row(child, true))}</div>
                ) : null}
              </section>
            );
          })}
        </div>
      )}

      <Modal
        open={editing !== null}
        onClose={() => setEditing(null)}
        title={editing === 'new' ? t('sectors.createTitle') : t('sectors.editTitle')}
        description={t('sectors.formHint')}
        size="lg"
        footer={
          <>
            <Button variant="secondary" onClick={() => setEditing(null)}>
              {t('common.cancel')}
            </Button>
            <Button isLoading={save.isPending} onClick={() => save.mutate()}>
              {t('common.save')}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          {formError ? <Alert tone="danger" title={formError} /> : null}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field id="sector-code" label={t('sectors.fields.code')} required>
              <Input
                id="sector-code"
                value={form.code}
                onChange={(event) => setForm({ ...form, code: event.target.value })}
              />
            </Field>
            <Field id="sector-position" label={t('sectors.fields.position')}>
              <Input
                id="sector-position"
                type="number"
                min={0}
                value={form.position}
                onChange={(event) => setForm({ ...form, position: event.target.value })}
              />
            </Field>
            <Field id="sector-kind" label={t('sectors.fields.kind')}>
              <Select
                id="sector-kind"
                value={form.kind}
                disabled={editing !== null && editing !== 'new'}
                onChange={(event) =>
                  setForm({
                    ...form,
                    kind: event.target.value as SectorKind,
                    parent_id: event.target.value === 'sector' ? '' : form.parent_id,
                  })
                }
              >
                <option value="sector">{t('sectors.kindSector')}</option>
                <option value="subcategory">{t('sectors.kindSubcategory')}</option>
              </Select>
            </Field>
            {form.kind === 'subcategory' ? (
              <Field id="sector-parent" label={t('sectors.fields.parent')} required>
                <Select
                  id="sector-parent"
                  value={form.parent_id}
                  onChange={(event) => setForm({ ...form, parent_id: event.target.value })}
                >
                  <option value="">—</option>
                  {roots.map((root) => (
                    <option key={root.id} value={root.id}>
                      {root.translations.fr?.title}
                    </option>
                  ))}
                </Select>
              </Field>
            ) : null}
          </div>

          {LANGS.map((lang) => (
            <fieldset key={lang} className="space-y-3 rounded-card border border-line p-3">
              <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-ink-muted">
                {t(`language.${lang}`)}
              </legend>
              <Field id={`sector-title-${lang}`} label={t('sectors.fields.title')} required={lang === 'fr'}>
                <Input
                  id={`sector-title-${lang}`}
                  value={form.translations[lang].title}
                  onChange={(event) => setLang(lang, 'title', event.target.value)}
                />
              </Field>
              <Field id={`sector-intro-${lang}`} label={t('sectors.fields.intro')}>
                <Textarea
                  id={`sector-intro-${lang}`}
                  rows={3}
                  value={form.translations[lang].intro}
                  onChange={(event) => setLang(lang, 'intro', event.target.value)}
                />
              </Field>
            </fieldset>
          ))}

          <label className="flex items-center gap-2 text-sm text-ink">
            <input
              type="checkbox"
              checked={form.approved}
              disabled={!canPublish}
              onChange={(event) => setForm({ ...form, approved: event.target.checked })}
            />
            {t('sectors.fields.approved')}
          </label>
        </div>
      </Modal>

      <ConfirmDialog
        open={pendingDelete !== null}
        title={t('sectors.delete.title')}
        description={t('sectors.delete.description', {
          name: pendingDelete?.translations.fr?.title ?? '',
        })}
        confirmLabel={t('common.delete')}
        tone="danger"
        isLoading={remove.isPending}
        onConfirm={() => pendingDelete && remove.mutate(pendingDelete.id)}
        onClose={() => setPendingDelete(null)}
      />
    </div>
  );
}

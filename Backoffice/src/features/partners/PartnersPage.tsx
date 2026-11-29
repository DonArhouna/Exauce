import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Globe, Pencil, Plus, Trash2 } from 'lucide-react';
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
  Skeleton,
  Table,
  TableContainer,
  TBody,
  TD,
  TH,
  THead,
  TR,
  Textarea,
} from '@/components/ui';
import { useToast } from '@/components/ui/useToast';
import { ContentStatusPill, ContentWorkflowActions } from '@/components/shared/ContentWorkflow';
import {
  createPartner,
  deletePartner,
  listPartners,
  updatePartner,
} from '@/services/api/endpoints/partners';
import { ApiError } from '@/services/api/problem';
import type { AdminPartner, ContentLang, PartnerWrite } from '@/services/api/types';
import { hasPermission } from '@/services/auth/permissions';
import { useAuth } from '@/services/auth/useAuth';

const LANGS: ContentLang[] = ['fr', 'en'];
const BASE = '/admin/partners';

interface FormState {
  code: string;
  website_url: string;
  position: string;
  is_active: boolean;
  translations: Record<ContentLang, { name: string; description: string }>;
}

const EMPTY_FORM: FormState = {
  code: '',
  website_url: '',
  position: '',
  is_active: true,
  translations: {
    fr: { name: '', description: '' },
    en: { name: '', description: '' },
  },
};

function toForm(partner?: AdminPartner): FormState {
  return {
    code: partner?.code ?? '',
    website_url: partner?.website_url ?? '',
    position: partner ? String(partner.position) : '',
    is_active: partner?.is_active ?? true,
    translations: {
      fr: {
        name: partner?.translations.fr?.name ?? '',
        description: partner?.translations.fr?.description ?? '',
      },
      en: {
        name: partner?.translations.en?.name ?? '',
        description: partner?.translations.en?.description ?? '',
      },
    },
  };
}

function toWrite(form: FormState): PartnerWrite {
  const payload: PartnerWrite = {
    code: form.code.trim() || null,
    website_url: form.website_url.trim() || null,
    is_active: form.is_active,
    translations: {},
  };
  const position = Number.parseInt(form.position, 10);
  if (Number.isInteger(position) && position >= 0) payload.position = position;
  for (const lang of LANGS) {
    payload.translations[lang] = {
      name: form.translations[lang].name.trim(),
      description: form.translations[lang].description.trim() || null,
    };
  }
  return payload;
}

/** Partenaires (`/partenaires`) : brouillon → relecture → publication. */
export default function PartnersPage() {
  const { t } = useTranslation();
  const { permissions } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();

  const canEdit = hasPermission(permissions, 'pages', 'edit');
  const canDelete = hasPermission(permissions, 'pages', 'delete');

  const [editing, setEditing] = useState<AdminPartner | 'new' | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [formError, setFormError] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<AdminPartner | null>(null);

  const list = useQuery({ queryKey: ['partners'], queryFn: listPartners });
  const partners = useMemo(() => list.data?.items ?? [], [list.data]);
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['partners'] });

  const save = useMutation({
    mutationFn: () =>
      editing && editing !== 'new'
        ? updatePartner(editing.id, toWrite(form))
        : createPartner(toWrite(form)),
    onSuccess: () => {
      toast.push({
        tone: 'success',
        title: editing && editing !== 'new' ? t('partners.updated') : t('partners.saved'),
      });
      setEditing(null);
      setFormError(null);
      void invalidate();
    },
    onError: (error) => {
      setFormError(
        error instanceof ApiError ? (error.problem.detail ?? t('partners.error')) : t('partners.error'),
      );
    },
  });

  const remove = useMutation({
    mutationFn: (id: string) => deletePartner(id),
    onSuccess: () => {
      setPendingDelete(null);
      toast.push({ tone: 'success', title: t('partners.delete.done') });
      void invalidate();
    },
    onError: () => {
      setPendingDelete(null);
      toast.push({ tone: 'error', title: t('partners.delete.error') });
    },
  });

  const open = (partner: AdminPartner | 'new') => {
    setEditing(partner);
    setForm(toForm(partner === 'new' ? undefined : partner));
    setFormError(null);
  };

  const setLang = (lang: ContentLang, key: 'name' | 'description', value: string) =>
    setForm((current) => ({
      ...current,
      translations: { ...current.translations, [lang]: { ...current.translations[lang], [key]: value } },
    }));

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-ink">{t('partners.title')}</h1>
          <p className="mt-1 max-w-2xl text-sm text-ink-muted">{t('partners.subtitle')}</p>
        </div>
        {canEdit ? (
          <Button onClick={() => open('new')}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            {t('partners.create')}
          </Button>
        ) : null}
      </header>

      {list.isError ? (
        <Alert tone="danger" title={t('partners.loadError')}>
          {t('common.retryHint')}
        </Alert>
      ) : null}

      {list.isLoading ? (
        <Skeleton className="h-64 w-full" />
      ) : partners.length === 0 ? (
        <EmptyState icon={Globe} title={t('partners.empty.title')} description={t('partners.empty.description')} />
      ) : (
        <TableContainer>
          <Table>
            <THead>
              <TR>
                <TH>{t('partners.columns.partner')}</TH>
                <TH>{t('partners.columns.nameEn')}</TH>
                <TH>{t('partners.columns.position')}</TH>
                <TH>{t('partners.columns.status')}</TH>
                {canEdit || canDelete ? <TH className="text-right">{t('common.actions')}</TH> : null}
              </TR>
            </THead>
            <TBody>
              {partners.map((partner) => (
                <TR key={partner.id}>
                  <TD>
                    <span className="font-medium text-ink">{partner.translations.fr?.name}</span>
                    {partner.code ? (
                      <span className="block text-xs text-ink-muted">{partner.code}</span>
                    ) : null}
                  </TD>
                  <TD>{partner.translations.en?.name ?? '—'}</TD>
                  <TD>{partner.position}</TD>
                  <TD>
                    <div className="space-y-2">
                      <div className="flex flex-wrap items-center gap-1">
                        <ContentStatusPill status={partner.status} />
                        {LANGS.map((lang) => (
                          <Badge key={lang} tone={partner.published_langs.includes(lang) ? 'success' : 'neutral'}>
                            {lang.toUpperCase()}
                          </Badge>
                        ))}
                        {!partner.is_active ? <Badge tone="neutral">{t('partners.inactive')}</Badge> : null}
                      </div>
                      <ContentWorkflowActions
                        basePath={BASE}
                        entity={partner}
                        onUpdated={() => void invalidate()}
                      />
                    </div>
                  </TD>
                  {canEdit || canDelete ? (
                    <TD className="text-right">
                      <div className="flex justify-end gap-1">
                        {canEdit ? (
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-label={t('partners.editOpen', { name: partner.translations.fr?.name })}
                            onClick={() => open(partner)}
                          >
                            <Pencil className="h-4 w-4" aria-hidden="true" />
                          </Button>
                        ) : null}
                        {canDelete ? (
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-label={t('partners.delete.open', { name: partner.translations.fr?.name })}
                            onClick={() => setPendingDelete(partner)}
                          >
                            <Trash2 className="h-4 w-4" aria-hidden="true" />
                          </Button>
                        ) : null}
                      </div>
                    </TD>
                  ) : null}
                </TR>
              ))}
            </TBody>
          </Table>
        </TableContainer>
      )}

      <Modal
        open={editing !== null}
        onClose={() => setEditing(null)}
        title={editing === 'new' ? t('partners.createTitle') : t('partners.editTitle')}
        description={t('partners.formHint')}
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
          <div className="grid gap-4 sm:grid-cols-3">
            <Field id="partner-code" label={t('partners.fields.code')}>
              <Input
                id="partner-code"
                value={form.code}
                onChange={(event) => setForm({ ...form, code: event.target.value })}
              />
            </Field>
            <Field id="partner-position" label={t('partners.fields.position')}>
              <Input
                id="partner-position"
                type="number"
                min={0}
                value={form.position}
                onChange={(event) => setForm({ ...form, position: event.target.value })}
              />
            </Field>
            <Field id="partner-website" label={t('partners.fields.website')}>
              <Input
                id="partner-website"
                value={form.website_url}
                onChange={(event) => setForm({ ...form, website_url: event.target.value })}
              />
            </Field>
          </div>

          {LANGS.map((lang) => (
            <fieldset key={lang} className="space-y-3 rounded-card border border-line p-3">
              <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-ink-muted">
                {t(`language.${lang}`)}
              </legend>
              <Field id={`partner-name-${lang}`} label={t('partners.fields.name')} required={lang === 'fr'}>
                <Input
                  id={`partner-name-${lang}`}
                  value={form.translations[lang].name}
                  onChange={(event) => setLang(lang, 'name', event.target.value)}
                />
              </Field>
              <Field
                id={`partner-description-${lang}`}
                label={t('partners.fields.description')}
                hint={t('partners.fields.descriptionHint')}
              >
                <Textarea
                  id={`partner-description-${lang}`}
                  rows={3}
                  value={form.translations[lang].description}
                  onChange={(event) => setLang(lang, 'description', event.target.value)}
                />
              </Field>
            </fieldset>
          ))}

          <label className="flex items-center gap-2 text-sm text-ink">
            <input
              type="checkbox"
              checked={form.is_active}
              onChange={(event) => setForm({ ...form, is_active: event.target.checked })}
            />
            {t('partners.fields.active')}
          </label>
        </div>
      </Modal>

      <ConfirmDialog
        open={pendingDelete !== null}
        title={t('partners.delete.title')}
        description={t('partners.delete.description', {
          name: pendingDelete?.translations.fr?.name ?? '',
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

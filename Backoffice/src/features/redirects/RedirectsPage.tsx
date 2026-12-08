import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus, Route, Trash2 } from 'lucide-react';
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
  Table,
  TableContainer,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from '@/components/ui';
import { useToast } from '@/components/ui/useToast';
import {
  createRedirect,
  deleteRedirect,
  listRedirects,
} from '@/services/api/endpoints/redirects';
import { ApiError } from '@/services/api/problem';
import type { AdminRedirect, RedirectWrite } from '@/services/api/types';
import { hasAnyPermission } from '@/services/auth/permissions';
import { useAuth } from '@/services/auth/useAuth';

interface FormState {
  old_path: string;
  target_path: string;
  status_code: 301 | 302;
}

const EMPTY_FORM: FormState = { old_path: '', target_path: '', status_code: 301 };

function formatDate(value: string, locale: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  try {
    return new Intl.DateTimeFormat(locale === 'en' ? 'en-GB' : 'fr-FR', {
      dateStyle: 'medium',
      timeStyle: 'short',
    }).format(date);
  } catch {
    return value;
  }
}

/**
 * Redirections (`/redirections`) : liste, création vérifiée (boucle, chaîne,
 * doublon) et suppression confirmée. La permission `seo` est aussi contrôlée
 * par l'API ; l'UI ne fait que refléter les boutons autorisés.
 */
export default function RedirectsPage() {
  const { t, i18n } = useTranslation();
  const { permissions } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();

  const canCreate = hasAnyPermission(permissions, 'seo', 'create');
  const canDelete = hasAnyPermission(permissions, 'seo', 'delete');

  const [formOpen, setFormOpen] = useState(false);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [toDelete, setToDelete] = useState<AdminRedirect | null>(null);

  const list = useQuery({ queryKey: ['redirects'], queryFn: listRedirects });
  const redirects = list.data ?? [];
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['redirects'] });

  const save = useMutation({
    mutationFn: (payload: RedirectWrite) => createRedirect(payload),
    onSuccess: () => {
      setFormOpen(false);
      setForm(EMPTY_FORM);
      setFieldError(null);
      void invalidate();
      toast.push({ tone: 'success', title: t('redirects.form.saved') });
    },
    onError: (error) => {
      setFieldError(
        error instanceof ApiError
          ? (error.problem.detail ?? t('redirects.form.error'))
          : t('redirects.form.error'),
      );
    },
  });

  const remove = useMutation({
    mutationFn: (id: string) => deleteRedirect(id),
    onSuccess: () => {
      setToDelete(null);
      void invalidate();
      toast.push({ tone: 'success', title: t('redirects.delete.done') });
    },
    onError: (error) => {
      setToDelete(null);
      const detail =
        error instanceof ApiError && error.problem.detail
          ? error.problem.detail
          : t('redirects.delete.error');
      toast.push({ tone: 'error', title: detail });
    },
  });

  const openCreate = () => {
    setForm(EMPTY_FORM);
    setFieldError(null);
    setFormOpen(true);
  };

  /** Mêmes refus que l'API, pour éviter un aller-retour inutile. */
  const validate = (candidate: FormState): string | null => {
    const oldPath = candidate.old_path.trim();
    const targetPath = candidate.target_path.trim();
    if (!oldPath.startsWith('/')) return t('redirects.validation.oldPath');
    if (!targetPath.startsWith('/')) return t('redirects.validation.targetPath');
    if (oldPath === targetPath) return t('redirects.validation.loop');
    if (redirects.some((row) => row.old_path === targetPath && row.target_path === oldPath)) {
      return t('redirects.validation.reverse');
    }
    if (redirects.some((row) => row.old_path === targetPath)) {
      return t('redirects.validation.chain');
    }
    if (redirects.some((row) => row.old_path === oldPath)) {
      return t('redirects.validation.duplicate');
    }
    return null;
  };

  const submit = () => {
    const error = validate(form);
    if (error) {
      setFieldError(error);
      return;
    }
    save.mutate({
      old_path: form.old_path.trim(),
      target_path: form.target_path.trim(),
      status_code: form.status_code,
    });
  };

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-ink">{t('redirects.title')}</h1>
          <p className="mt-1 max-w-2xl text-sm text-ink-muted">{t('redirects.subtitle')}</p>
        </div>
        {canCreate ? (
          <Button onClick={openCreate}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            {t('redirects.create')}
          </Button>
        ) : null}
      </header>

      {list.isError ? (
        <Alert tone="danger" title={t('redirects.loadError')}>
          {t('common.retryHint')}
        </Alert>
      ) : null}

      {list.isLoading ? (
        <Skeleton className="h-64 w-full" />
      ) : redirects.length === 0 ? (
        <EmptyState
          icon={Route}
          title={t('redirects.empty.title')}
          description={t('redirects.empty.description')}
        />
      ) : (
        <TableContainer>
          <Table>
            <THead>
              <TR>
                <TH>{t('redirects.columns.oldPath')}</TH>
                <TH>{t('redirects.columns.targetPath')}</TH>
                <TH>{t('redirects.columns.status')}</TH>
                <TH>{t('redirects.columns.origin')}</TH>
                <TH>{t('redirects.columns.createdAt')}</TH>
                <TH className="text-right">{t('common.actions')}</TH>
              </TR>
            </THead>
            <TBody>
              {redirects.map((row) => (
                <TR key={row.id}>
                  <TD>
                    <code className="text-xs text-ink">{row.old_path}</code>
                  </TD>
                  <TD>
                    <code className="text-xs text-ink">{row.target_path}</code>
                  </TD>
                  <TD>
                    <Badge tone={row.status_code === 301 ? 'success' : 'info'}>
                      {row.status_code}
                    </Badge>
                  </TD>
                  <TD>
                    <Badge tone={row.auto_generated ? 'neutral' : 'info'}>
                      {row.auto_generated
                        ? t('redirects.origin.auto')
                        : t('redirects.origin.manual')}
                    </Badge>
                  </TD>
                  <TD>
                    <span className="text-xs text-ink-muted">
                      {formatDate(row.created_at, i18n.language)}
                    </span>
                  </TD>
                  <TD>
                    <div className="flex justify-end">
                      <Button
                        variant="ghost"
                        size="sm"
                        disabled={!canDelete}
                        onClick={() => setToDelete(row)}
                        aria-label={t('redirects.delete.open', { path: row.old_path })}
                      >
                        <Trash2 className="h-4 w-4" aria-hidden="true" />
                      </Button>
                    </div>
                  </TD>
                </TR>
              ))}
            </TBody>
          </Table>
        </TableContainer>
      )}

      <Modal
        open={formOpen}
        onClose={() => setFormOpen(false)}
        title={t('redirects.form.createTitle')}
        description={t('redirects.form.description')}
        footer={
          <>
            <Button variant="secondary" onClick={() => setFormOpen(false)}>
              {t('common.cancel')}
            </Button>
            <Button isLoading={save.isPending} onClick={submit}>
              {t('common.save')}
            </Button>
          </>
        }
      >
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            submit();
          }}
        >
          {fieldError ? <Alert tone="danger" title={fieldError} /> : null}

          <Field
            id="redirect-old-path"
            label={t('redirects.fields.oldPath')}
            hint={t('redirects.fields.oldPathHint')}
            required
          >
            <Input
              id="redirect-old-path"
              value={form.old_path}
              maxLength={500}
              required
              placeholder="/fr/ancienne-page"
              onChange={(event) => setForm({ ...form, old_path: event.target.value })}
            />
          </Field>

          <Field
            id="redirect-target-path"
            label={t('redirects.fields.targetPath')}
            hint={t('redirects.fields.targetPathHint')}
            required
          >
            <Input
              id="redirect-target-path"
              value={form.target_path}
              maxLength={500}
              required
              placeholder="/fr/nouvelle-page"
              onChange={(event) => setForm({ ...form, target_path: event.target.value })}
            />
          </Field>

          <Field id="redirect-status" label={t('redirects.fields.status')}>
            <Select
              id="redirect-status"
              value={String(form.status_code)}
              onChange={(event) =>
                setForm({ ...form, status_code: event.target.value === '302' ? 302 : 301 })
              }
            >
              <option value="301">301</option>
              <option value="302">302</option>
            </Select>
          </Field>
        </form>
      </Modal>

      <ConfirmDialog
        open={toDelete !== null}
        title={t('redirects.delete.title')}
        description={t('redirects.delete.description', {
          path: toDelete?.old_path ?? '',
          target: toDelete?.target_path ?? '',
        })}
        confirmLabel={t('common.delete')}
        tone="danger"
        isLoading={remove.isPending}
        onConfirm={() => toDelete && remove.mutate(toDelete.id)}
        onClose={() => setToDelete(null)}
      />
    </div>
  );
}

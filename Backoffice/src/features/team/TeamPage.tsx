import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Pencil, Plus, Trash2, UserRound } from 'lucide-react';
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
  StatusPill,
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
import {
  createTeamMember,
  deleteTeamMember,
  listTeam,
  updateTeamMember,
} from '@/services/api/endpoints/team';
import { ApiError } from '@/services/api/problem';
import type { AdminTeamMember, ContentLang, TeamMemberWrite } from '@/services/api/types';
import { hasPermission } from '@/services/auth/permissions';
import { useAuth } from '@/services/auth/useAuth';

const LANGS: ContentLang[] = ['fr', 'en'];

interface FormState {
  code: string;
  position: string;
  email: string;
  linkedin_url: string;
  is_active: boolean;
  is_founder: boolean;
  translations: Record<ContentLang, { full_name: string; role: string; bio: string }>;
}

const EMPTY_FORM: FormState = {
  code: '',
  position: '',
  email: '',
  linkedin_url: '',
  is_active: true,
  is_founder: false,
  translations: {
    fr: { full_name: '', role: '', bio: '' },
    en: { full_name: '', role: '', bio: '' },
  },
};

function toForm(member?: AdminTeamMember): FormState {
  return {
    code: member?.code ?? '',
    position: member ? String(member.position) : '',
    email: member?.email ?? '',
    linkedin_url: member?.linkedin_url ?? '',
    is_active: member?.is_active ?? true,
    is_founder: member?.is_founder ?? false,
    translations: {
      fr: {
        full_name: member?.translations.fr?.full_name ?? '',
        role: member?.translations.fr?.role ?? '',
        bio: member?.translations.fr?.bio ?? '',
      },
      en: {
        full_name: member?.translations.en?.full_name ?? '',
        role: member?.translations.en?.role ?? '',
        bio: member?.translations.en?.bio ?? '',
      },
    },
  };
}

function toWrite(form: FormState): TeamMemberWrite {
  const payload: TeamMemberWrite = {
    code: form.code.trim(),
    email: form.email.trim() || null,
    linkedin_url: form.linkedin_url.trim() || null,
    is_active: form.is_active,
    is_founder: form.is_founder,
    translations: {},
  };
  const position = Number.parseInt(form.position, 10);
  if (Number.isInteger(position) && position > 0) payload.position = position;
  for (const lang of LANGS) {
    payload.translations[lang] = {
      full_name: form.translations[lang].full_name.trim(),
      role: form.translations[lang].role.trim(),
      bio: form.translations[lang].bio.trim() || null,
    };
  }
  return payload;
}

/** Équipe (`/equipe`) : module `team`, publication immédiate. */
export default function TeamPage() {
  const { t } = useTranslation();
  const { permissions } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();

  const canCreate = hasPermission(permissions, 'team', 'create');
  const canEdit = hasPermission(permissions, 'team', 'edit');
  const canDelete = hasPermission(permissions, 'team', 'delete');

  const [editing, setEditing] = useState<AdminTeamMember | 'new' | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [formError, setFormError] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<AdminTeamMember | null>(null);

  const list = useQuery({ queryKey: ['team'], queryFn: listTeam });
  const members = useMemo(() => list.data ?? [], [list.data]);
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['team'] });

  const save = useMutation({
    mutationFn: () =>
      editing && editing !== 'new'
        ? updateTeamMember(editing.id, toWrite(form))
        : createTeamMember(toWrite(form)),
    onSuccess: () => {
      toast.push({
        tone: 'success',
        title: editing && editing !== 'new' ? t('team.updated') : t('team.saved'),
      });
      setEditing(null);
      setFormError(null);
      void invalidate();
    },
    onError: (error) => {
      setFormError(error instanceof ApiError ? (error.problem.detail ?? t('team.error')) : t('team.error'));
    },
  });

  const remove = useMutation({
    mutationFn: (id: string) => deleteTeamMember(id),
    onSuccess: () => {
      setPendingDelete(null);
      toast.push({ tone: 'success', title: t('team.delete.done') });
      void invalidate();
    },
    onError: (error) => {
      setPendingDelete(null);
      toast.push({
        tone: 'error',
        title:
          error instanceof ApiError && error.problem.code === 'FOUNDER_PROTECTED'
            ? t('team.delete.founder')
            : t('team.delete.error'),
      });
    },
  });

  const open = (member: AdminTeamMember | 'new') => {
    setEditing(member);
    setForm(toForm(member === 'new' ? undefined : member));
    setFormError(null);
  };

  const setLang = (lang: ContentLang, key: 'full_name' | 'role' | 'bio', value: string) =>
    setForm((current) => ({
      ...current,
      translations: { ...current.translations, [lang]: { ...current.translations[lang], [key]: value } },
    }));

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-ink">{t('team.title')}</h1>
          <p className="mt-1 max-w-2xl text-sm text-ink-muted">{t('team.subtitle')}</p>
        </div>
        {canCreate ? (
          <Button onClick={() => open('new')}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            {t('team.create')}
          </Button>
        ) : null}
      </header>

      {list.isError ? (
        <Alert tone="danger" title={t('team.loadError')}>
          {t('common.retryHint')}
        </Alert>
      ) : null}

      {list.isLoading ? (
        <Skeleton className="h-64 w-full" />
      ) : members.length === 0 ? (
        <EmptyState icon={UserRound} title={t('team.empty.title')} description={t('team.empty.description')} />
      ) : (
        <TableContainer>
          <Table>
            <THead>
              <TR>
                <TH>{t('team.columns.member')}</TH>
                <TH>{t('team.columns.role')}</TH>
                <TH>{t('team.columns.position')}</TH>
                <TH>{t('team.columns.status')}</TH>
                {canEdit || canDelete ? <TH className="text-right">{t('common.actions')}</TH> : null}
              </TR>
            </THead>
            <TBody>
              {members.map((member) => (
                <TR key={member.id}>
                  <TD>
                    <span className="flex items-center gap-2 font-medium text-ink">
                      {member.translations.fr?.full_name}
                      {member.is_founder ? <Badge tone="info">{t('team.founder')}</Badge> : null}
                    </span>
                    <span className="text-xs text-ink-muted">
                      {member.code}
                      {member.email ? ` · ${member.email}` : ''}
                    </span>
                  </TD>
                  <TD>{member.translations.fr?.role}</TD>
                  <TD>{member.position}</TD>
                  <TD>
                    <StatusPill tone={member.is_active ? 'success' : 'neutral'}>
                      {member.is_active ? t('team.active') : t('team.inactive')}
                    </StatusPill>
                  </TD>
                  {canEdit || canDelete ? (
                    <TD className="text-right">
                      <div className="flex justify-end gap-1">
                        {canEdit ? (
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-label={t('team.editOpen', { name: member.translations.fr?.full_name })}
                            onClick={() => open(member)}
                          >
                            <Pencil className="h-4 w-4" aria-hidden="true" />
                          </Button>
                        ) : null}
                        {canDelete ? (
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-label={t('team.delete.open', { name: member.translations.fr?.full_name })}
                            onClick={() => setPendingDelete(member)}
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
        title={editing === 'new' ? t('team.createTitle') : t('team.editTitle')}
        description={t('team.formHint')}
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
            <Field id="team-code" label={t('team.fields.code')} required>
              <Input
                id="team-code"
                value={form.code}
                onChange={(event) => setForm({ ...form, code: event.target.value })}
              />
            </Field>
            <Field id="team-position" label={t('team.fields.position')}>
              <Input
                id="team-position"
                type="number"
                min={1}
                value={form.position}
                onChange={(event) => setForm({ ...form, position: event.target.value })}
              />
            </Field>
            <Field id="team-email" label={t('team.fields.email')}>
              <Input
                id="team-email"
                type="email"
                value={form.email}
                onChange={(event) => setForm({ ...form, email: event.target.value })}
              />
            </Field>
            <Field id="team-linkedin" label={t('team.fields.linkedin')}>
              <Input
                id="team-linkedin"
                value={form.linkedin_url}
                onChange={(event) => setForm({ ...form, linkedin_url: event.target.value })}
              />
            </Field>
          </div>

          {LANGS.map((lang) => (
            <fieldset key={lang} className="space-y-3 rounded-card border border-line p-3">
              <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-ink-muted">
                {t(`language.${lang}`)}
              </legend>
              <Field id={`team-name-${lang}`} label={t('team.fields.name')} required={lang === 'fr'}>
                <Input
                  id={`team-name-${lang}`}
                  value={form.translations[lang].full_name}
                  onChange={(event) => setLang(lang, 'full_name', event.target.value)}
                />
              </Field>
              <Field id={`team-role-${lang}`} label={t('team.fields.role')} required={lang === 'fr'}>
                <Input
                  id={`team-role-${lang}`}
                  value={form.translations[lang].role}
                  onChange={(event) => setLang(lang, 'role', event.target.value)}
                />
              </Field>
              <Field id={`team-bio-${lang}`} label={t('team.fields.bio')} hint={t('team.fields.bioHint')}>
                <Textarea
                  id={`team-bio-${lang}`}
                  rows={3}
                  value={form.translations[lang].bio}
                  onChange={(event) => setLang(lang, 'bio', event.target.value)}
                />
              </Field>
            </fieldset>
          ))}

          <div className="flex flex-wrap gap-6">
            <label className="flex items-center gap-2 text-sm text-ink">
              <input
                type="checkbox"
                checked={form.is_active}
                onChange={(event) => setForm({ ...form, is_active: event.target.checked })}
              />
              {t('team.fields.active')}
            </label>
            <label className="flex items-center gap-2 text-sm text-ink">
              <input
                type="checkbox"
                checked={form.is_founder}
                onChange={(event) => setForm({ ...form, is_founder: event.target.checked })}
              />
              {t('team.fields.founder')}
            </label>
          </div>
        </div>
      </Modal>

      <ConfirmDialog
        open={pendingDelete !== null}
        title={t('team.delete.title')}
        description={t('team.delete.description', {
          name: pendingDelete?.translations.fr?.full_name ?? '',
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

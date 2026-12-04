import { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Save, Settings2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Alert, Button, Field, Input, Skeleton, Textarea } from '@/components/ui';
import { useToast } from '@/components/ui/useToast';
import {
  listSettings,
  updateSettingsGroup,
  type SiteSettingGroup,
} from '@/services/api/endpoints/settings';
import { ApiError } from '@/services/api/problem';
import { hasAnyPermission } from '@/services/auth/permissions';
import { useAuth } from '@/services/auth/useAuth';

const GROUP_ORDER = [
  'identity',
  'contact',
  'ui_copy',
  'cookies',
  'seo',
  'partners',
  'features',
  'retention',
];

/** Un texte multiligne est plus lisible pour ces clés. */
const LONG_FIELDS = new Set(['custom_text', 'legal_name']);

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === 'string');
}

function asText(value: unknown): string {
  if (value === null || value === undefined) return '';
  if (typeof value === 'string') return value;
  if (typeof value === 'object') {
    return JSON.stringify(value, null, 2);
  }
  return String(value);
}

function sortedGroups(groups: SiteSettingGroup[]): SiteSettingGroup[] {
  return [...groups].sort((a, b) => {
    const left = GROUP_ORDER.indexOf(a.group_key);
    const right = GROUP_ORDER.indexOf(b.group_key);
    if (left === -1 && right === -1) return a.group_key.localeCompare(b.group_key);
    if (left === -1) return 1;
    if (right === -1) return -1;
    return left - right;
  });
}

/** Paramètres du site (`/parametres`) : identité, contact, libellés, cookies. */
export default function SettingsPage() {
  const { t } = useTranslation();
  const { permissions } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const canEdit = hasAnyPermission(permissions, 'settings', 'edit');

  const query = useQuery({ queryKey: ['settings'], queryFn: listSettings });
  const groups = useMemo(() => sortedGroups(query.data ?? []), [query.data]);

  const [activeKey, setActiveKey] = useState<string | null>(null);
  const activeGroup = groups.find((group) => group.group_key === activeKey) ?? groups[0];
  // `null` : aucune modification locale, on affiche la valeur du serveur.
  const [draft, setDraft] = useState<Record<string, unknown> | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [jsonError, setJsonError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeKey && groups.length > 0) setActiveKey(groups[0].group_key);
  }, [activeKey, groups]);

  const values = draft ?? activeGroup?.settings ?? {};

  const selectGroup = (group: SiteSettingGroup) => {
    setActiveKey(group.group_key);
    setDraft(group.settings);
    setFormError(null);
    setJsonError(null);
  };

  const save = useMutation({
    mutationFn: (input: { groupKey: string; values: Record<string, unknown> }) =>
      updateSettingsGroup(input.groupKey, input.values),
    onSuccess: (updated) => {
      setDraft(updated.settings);
      queryClient.setQueryData<SiteSettingGroup[]>(['settings'], (current) =>
        (current ?? []).map((group) =>
          group.group_key === updated.group_key ? updated : group,
        ),
      );
      toast.push({ tone: 'success', title: t('settings.saved') });
    },
    onError: (error) => {
      setFormError(
        error instanceof ApiError && error.problem.detail
          ? error.problem.detail
          : t('settings.saveError'),
      );
    },
  });

  const setValue = (key: string, value: unknown) => {
    setDraft((current) => ({ ...(current ?? activeGroup?.settings ?? {}), [key]: value }));
  };

  const showJsonError = (message: string) => {
    setJsonError(message);
  };

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-ink">
            <Settings2 className="h-5 w-5 text-turquoise-800" aria-hidden="true" />
            {t('settings.title')}
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-ink-muted">{t('settings.subtitle')}</p>
        </div>
        {activeGroup && canEdit ? (
          <Button
            isLoading={save.isPending}
            onClick={() =>
              activeGroup &&
              save.mutate({ groupKey: activeGroup.group_key, values })
            }
          >
            <Save className="h-4 w-4" aria-hidden="true" />
            {t('common.save')}
          </Button>
        ) : null}
      </header>

      {query.isError ? (
        <div className="space-y-2">
          <Alert tone="danger" title={t('settings.loadError')}>
            {t('common.retryHint')}
          </Alert>
          <Button variant="secondary" size="sm" onClick={() => void query.refetch()}>
            {t('common.retry')}
          </Button>
        </div>
      ) : null}

      {query.isLoading ? (
        <Skeleton className="h-64 w-full" />
      ) : groups.length === 0 ? (
        <Alert tone="info" title={t('settings.empty')} />
      ) : (
        <>
          <nav
            aria-label={t('settings.groupsLabel')}
            className="flex flex-wrap gap-1 border-b border-line"
            role="tablist"
          >
            {groups.map((group) => {
              const selected = group.group_key === activeGroup?.group_key;
              return (
                <button
                  key={group.group_key}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  onClick={() => selectGroup(group)}
                  className={
                    selected
                      ? '-mb-px border-b-2 border-turquoise-700 px-3 py-2 text-sm font-medium text-turquoise-900'
                      : '-mb-px border-b-2 border-transparent px-3 py-2 text-sm text-slate-600 hover:text-ink'
                  }
                >
                  {t(`settings.groups.${group.group_key}`, {
                    defaultValue: group.group_key.replaceAll('_', ' '),
                  })}
                </button>
              );
            })}
          </nav>

          {activeGroup ? (
            <section
              role="tabpanel"
              aria-label={t(`settings.groups.${activeGroup.group_key}`, {
                defaultValue: activeGroup.group_key,
              })}
              className="max-w-3xl space-y-5 rounded-card border border-line bg-surface p-5"
            >
              {formError ? <Alert tone="danger" title={formError} /> : null}
              {jsonError ? <Alert tone="danger" title={jsonError} /> : null}

              {Object.keys(values).length === 0 ? (
                <p className="text-sm text-muted">{t('settings.groupEmpty')}</p>
              ) : (
                Object.entries(values).map(([key, value]) => {
                  const id = `setting-${activeGroup.group_key}-${key}`;
                  const label = t(`settings.fields.${key}`, {
                    defaultValue: key.replaceAll('_', ' '),
                  });
                  const hint =
                    key === 'lead_alert_recipients'
                      ? t('settings.recipientsHint')
                      : key === 'custom_text'
                        ? t('settings.cookiesHint')
                        : key === 'categories'
                          ? t('settings.partnerCategoriesHint')
                          : undefined;

                  if (isStringArray(value)) {
                    return (
                      <Field key={key} id={id} label={label} hint={hint}>
                        <Textarea
                          id={id}
                          rows={3}
                          value={value.join('\n')}
                          onChange={(event) =>
                            setValue(
                              key,
                              event.target.value
                                .split('\n')
                                .map((line) => line.trim())
                                .filter(Boolean),
                            )
                          }
                        />
                      </Field>
                    );
                  }

                  if (typeof value === 'string') {
                    if (LONG_FIELDS.has(key) || value.length > 90) {
                      return (
                        <Field key={key} id={id} label={label} hint={hint}>
                          <Textarea
                            id={id}
                            rows={key === 'custom_text' ? 4 : 2}
                            value={value}
                            onChange={(event) => setValue(key, event.target.value)}
                          />
                        </Field>
                      );
                    }
                    return (
                      <Field key={key} id={id} label={label} hint={hint}>
                        <Input
                          id={id}
                          value={value}
                          onChange={(event) => setValue(key, event.target.value)}
                        />
                      </Field>
                    );
                  }

                  if (typeof value === 'number' || typeof value === 'boolean') {
                    return (
                      <Field key={key} id={id} label={label} hint={hint}>
                        <Input
                          id={id}
                          type={typeof value === 'number' ? 'number' : 'text'}
                          value={String(value)}
                          onChange={(event) => {
                            if (typeof value === 'number') {
                              setValue(key, Number(event.target.value));
                            } else {
                              setValue(key, event.target.value === 'true');
                            }
                          }}
                        />
                      </Field>
                    );
                  }

                  return (
                    <Field key={key} id={id} label={label} hint={hint}>
                      <Textarea
                        id={id}
                        rows={4}
                        defaultValue={asText(value)}
                        onChange={(event) => {
                          try {
                            setValue(key, JSON.parse(event.target.value));
                            setJsonError(null);
                          } catch {
                            showJsonError(t('settings.invalidJson', { key }));
                          }
                        }}
                      />
                    </Field>
                  );
                })
              )}

              {!canEdit ? (
                <p className="text-xs text-muted">{t('settings.readOnly')}</p>
              ) : null}
            </section>
          ) : null}
        </>
      )}
    </div>
  );
}

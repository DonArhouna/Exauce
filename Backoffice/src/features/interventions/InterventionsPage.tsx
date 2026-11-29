import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import {
  Alert,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Field,
  Input,
  Skeleton,
  Textarea,
} from '@/components/ui';
import { useToast } from '@/components/ui/useToast';
import { ContentStatusPill, ContentWorkflowActions } from '@/components/shared/ContentWorkflow';
import { listInterventions, updateIntervention } from '@/services/api/endpoints/sectors';
import { ApiError } from '@/services/api/problem';
import type { AdminIntervention, ContentLang, InterventionWrite } from '@/services/api/types';
import { hasPermission } from '@/services/auth/permissions';
import { useAuth } from '@/services/auth/useAuth';

const LANGS: ContentLang[] = ['fr', 'en'];
const BASE = '/admin/intervention-types';

function InterventionCard({ item, canEdit }: { item: AdminIntervention; canEdit: boolean }) {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();

  const [form, setForm] = useState({
    sort_order: String(item.sort_order),
    fr: {
      title: item.translations.fr?.title ?? '',
      intro: item.translations.fr?.intro ?? '',
      signature: item.translations.fr?.signature ?? '',
    },
    en: {
      title: item.translations.en?.title ?? '',
      intro: item.translations.en?.intro ?? '',
      signature: item.translations.en?.signature ?? '',
    },
  });
  const [error, setError] = useState<string | null>(null);

  const save = useMutation({
    mutationFn: () => {
      const payload: InterventionWrite = {
        translations: {},
      };
      const order = Number.parseInt(form.sort_order, 10);
      if (Number.isInteger(order) && order >= 0) payload.sort_order = order;
      for (const lang of LANGS) {
        payload.translations[lang] = {
          title: form[lang].title.trim(),
          intro: form[lang].intro.trim() || null,
          signature: form[lang].signature.trim() || null,
        };
      }
      return updateIntervention(item.id, payload);
    },
    onSuccess: () => {
      setError(null);
      void queryClient.invalidateQueries({ queryKey: ['interventions'] });
      toast.push({ tone: 'success', title: t('interventions.saved') });
    },
    onError: (err) => {
      setError(
        err instanceof ApiError && err.problem.detail ? err.problem.detail : t('interventions.error'),
      );
    },
  });

  const setField = (lang: ContentLang, key: 'title' | 'intro' | 'signature', value: string) =>
    setForm((current) => ({ ...current, [lang]: { ...current[lang], [key]: value } }));

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          {item.translations.fr?.title}
          <span className="font-normal text-ink-muted">· {item.translations.en?.title}</span>
        </CardTitle>
        <CardDescription className="flex flex-wrap items-center gap-2">
          <code className="font-mono text-xs">{item.code}</code>
          <ContentStatusPill status={item.status} />
          <span className="text-xs">
            {item.published_langs.map((lang) => lang.toUpperCase()).join(' · ') || '—'}
          </span>
        </CardDescription>
      </CardHeader>
      <CardContent>
        {error ? <Alert tone="danger" title={error} /> : null}
        <div className="space-y-4">
          {LANGS.map((lang) => (
            <fieldset key={lang} className="space-y-2 rounded-card border border-line p-3">
              <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-ink-muted">
                {t(`language.${lang}`)}
              </legend>
              <Field
                id={`intervention-title-${item.id}-${lang}`}
                label={`${t('interventions.fields.title')} (${t(`language.${lang}`)})`}
                required={lang === 'fr'}
              >
                <Input
                  id={`intervention-title-${item.id}-${lang}`}
                  value={form[lang].title}
                  disabled={!canEdit || save.isPending}
                  onChange={(event) => setField(lang, 'title', event.target.value)}
                />
              </Field>
              <Field
                id={`intervention-intro-${item.id}-${lang}`}
                label={`${t('interventions.fields.intro')} (${t(`language.${lang}`)})`}
                hint={t('interventions.fields.introHint')}
              >
                <Textarea
                  id={`intervention-intro-${item.id}-${lang}`}
                  rows={4}
                  value={form[lang].intro}
                  disabled={!canEdit || save.isPending}
                  onChange={(event) => setField(lang, 'intro', event.target.value)}
                />
              </Field>
              <Field
                id={`intervention-signature-${item.id}-${lang}`}
                label={`${t('interventions.fields.signature')} (${t(`language.${lang}`)})`}
              >
                <Input
                  id={`intervention-signature-${item.id}-${lang}`}
                  value={form[lang].signature}
                  disabled={!canEdit || save.isPending}
                  onChange={(event) => setField(lang, 'signature', event.target.value)}
                />
              </Field>
            </fieldset>
          ))}

          <div className="flex flex-wrap items-end justify-between gap-3">
            <Field id={`intervention-order-${item.id}`} label={t('interventions.fields.order')}>
              <Input
                id={`intervention-order-${item.id}`}
                type="number"
                min={0}
                className="w-24"
                value={form.sort_order}
                disabled={!canEdit || save.isPending}
                onChange={(event) => setForm({ ...form, sort_order: event.target.value })}
              />
            </Field>
            {canEdit ? (
              <Button isLoading={save.isPending} onClick={() => save.mutate()}>
                {t('common.save')}
              </Button>
            ) : (
              <Alert tone="info" title={t('interventions.readOnly')} />
            )}
          </div>

          {canEdit ? (
            <ContentWorkflowActions
              basePath={BASE}
              entity={item}
              onUpdated={() => void queryClient.invalidateQueries({ queryKey: ['interventions'] })}
            />
          ) : null}
        </div>
      </CardContent>
    </Card>
  );
}

/** Types d'intervention (`/interventions`) : liste fermée, ordre et textes. */
export default function InterventionsPage() {
  const { t } = useTranslation();
  const { permissions } = useAuth();
  const canEdit = hasPermission(permissions, 'pages', 'edit');

  const list = useQuery({ queryKey: ['interventions'], queryFn: listInterventions });
  const items = list.data ?? [];

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-ink">{t('interventions.title')}</h1>
        <p className="mt-1 max-w-2xl text-sm text-ink-muted">{t('interventions.subtitle')}</p>
      </header>

      {list.isError ? (
        <Alert tone="danger" title={t('interventions.loadError')}>
          {t('common.retryHint')}
        </Alert>
      ) : null}

      {list.isLoading ? (
        <Skeleton className="h-64 w-full" />
      ) : items.length === 0 ? (
        <Alert tone="info" title={t('interventions.empty')} />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {items.map((item) => (
            <InterventionCard key={`${item.id}-${item.revision}-${item.status}`} item={item} canEdit={canEdit} />
          ))}
        </div>
      )}
    </div>
  );
}

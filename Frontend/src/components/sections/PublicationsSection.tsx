import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useParams } from 'react-router-dom';
import { AlertTriangle, ArrowRight, Loader2, RotateCcw } from 'lucide-react';
import { Section, SectionHeading } from '@/components/ui/Section';
import { Reveal } from '@/components/ui/Reveal';
import { fetchPublications } from '@/services/api/api';
import { readText, type SectionContent } from '@/services/api/pageSections';
import { Lang, Publication } from '@/types/content';
import { Badge } from '@/components/ui/Card';
import { PublicationCover } from '@/components/ui/PublicationCover';

/**
 * Section 9 — aperçu des publications. Les trois publications publiées les
 * plus récentes viennent de `GET /publications` (mêmes champs que la page
 * Publications) : aucune démonstration n'est affichée. Aucune publication →
 * texte d'attente du site ; API en échec → état d'erreur avec « Réessayer ».
 */
export function PublicationsSection({ content }: { content?: SectionContent }) {
  const { t, i18n } = useTranslation();
  const { lang = 'fr' } = useParams();
  const l = lang as Lang;
  const locale = i18n.language === 'en' ? 'en-GB' : 'fr-FR';
  const kicker = readText(content, 'kicker') ?? t('home.publicationsKicker');
  const title = readText(content, 'title') ?? t('home.publicationsTitle');
  const ctaLabel = readText(content, 'cta_label') ?? t('home.publicationsAll');
  const emptyText = readText(content, 'empty_text') ?? t('home.publicationsPlaceholder');

  const [items, setItems] = useState<Publication[]>([]);
  const [status, setStatus] = useState<'loading' | 'ready' | 'failed'>('loading');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setStatus('loading');
    fetchPublications({ lang: l, limit: 3 }).then((data) => {
      if (cancelled) return;
      // `null` = API en échec (réseau, HTTP, réponse invalide) : erreur visible,
      // jamais de fausses publications. Liste vide = aucune publication publiée.
      if (data === null) {
        setItems([]);
        setStatus('failed');
        return;
      }
      setItems(data.slice(0, 3));
      setStatus('ready');
    });
    return () => {
      cancelled = true;
    };
  }, [l, attempt]);

  return (
    <Section tone="light" className="bg-white">
      <div className="flex flex-wrap items-end justify-between gap-6">
        <Reveal>
          <SectionHeading kicker={kicker} title={title} />
        </Reveal>
        <Reveal delay={0.1}>
          <a
            href={`/${l}/publications`}
            className="group inline-flex items-center gap-2 text-sm font-medium text-turquoise-800 hover:text-turquoise-900"
          >
            {ctaLabel}
            <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" aria-hidden="true" />
          </a>
        </Reveal>
      </div>
      {status === 'loading' && (
        <p className="mt-12 flex items-center gap-2 text-sm text-slate-500" role="status">
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          {t('publications.loading')}
        </p>
      )}
      {status === 'failed' && (
        <div
          className="mt-12 rounded-card border border-dashed border-red-300 bg-white p-8 text-center shadow-card"
          role="alert"
        >
          <AlertTriangle className="mx-auto h-7 w-7 text-red-600" aria-hidden="true" />
          <p className="mt-4 text-sm text-slate-700">{t('publications.error')}</p>
          <button
            type="button"
            onClick={() => setAttempt((value) => value + 1)}
            className="mt-5 inline-flex items-center gap-2 rounded-full border border-ink/15 px-4 py-2 text-sm text-ink transition-colors hover:border-turquoise-500 hover:text-turquoise-700"
          >
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
            {t('publications.retry')}
          </button>
        </div>
      )}
      {status === 'ready' && items.length === 0 && (
        <p className="mt-12 rounded-card border border-dashed border-turquoise-500/40 bg-ivory p-8 text-sm text-slate-600">
          {emptyText}
        </p>
      )}
      {status === 'ready' && items.length > 0 && (
        <div className="mt-12 grid gap-6 md:grid-cols-3">
          {items.map((pub, i) => (
            <Reveal key={pub.id} delay={i * 0.08}>
              <article className="group flex h-full flex-col overflow-hidden rounded-card border border-ink/8 bg-ivory shadow-card transition-all hover:-translate-y-1 hover:border-turquoise-400/60 hover:shadow-cardHover">
                <PublicationCover pub={pub} lang={l} className="aspect-[16/7] w-full" />
                <div className="flex flex-1 flex-col p-7">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge className="w-fit">
                      {pub.category ? t(`pubCat.${pub.category}`) : t('pubCat.unknown')}
                    </Badge>
                  </div>
                  <h3 className="mt-4 font-display text-xl leading-snug">{pub.title[l]}</h3>
                  <p className="mt-3 flex-1 text-sm leading-relaxed text-slate-600">
                    {pub.excerpt[l]}
                  </p>
                  <p className="mt-5 text-xs text-slate-500">
                    <time dateTime={pub.date}>
                      {new Date(pub.date).toLocaleDateString(locale, { dateStyle: 'long' })}
                    </time>
                  </p>
                </div>
              </article>
            </Reveal>
          ))}
        </div>
      )}
    </Section>
  );
}

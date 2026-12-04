import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useParams } from 'react-router-dom';
import { AlertTriangle, ChevronLeft, ChevronRight, Globe, Loader2, RotateCcw } from 'lucide-react';
import { Page } from '@/components/layout/Page';
import { PageHero } from '@/components/layout/PageHero';
import { Reveal } from '@/components/ui/Reveal';
import { Section } from '@/components/ui/Section';
import { Button } from '@/components/ui/Button';
import { Badge } from '@/components/ui/Card';
import { LogoMarquee } from '@/components/ui/LogoMarquee';
import { fetchPartners } from '@/services/api/api';
import { loadDemoPartners } from '@/data/partners';
import { pagePath } from '@/lib/routes';
import { representedCategories } from '@/lib/partners';
import type { Lang, Partner, PartnerCategory } from '@/types/content';

/** Cartes par page (décision design 2026-12-04). */
const PAGE_SIZE = 6;

type Status = 'loading' | 'ready' | 'empty' | 'failed';

/**
 * Page Partenaires — `GET /partners` quand l'API est joignable, repli sur la
 * démo de développement (`data/partners.demo.ts`, absente du bundle livré).
 *
 * Grille de 6 cartes par page, filtre par catégorie (liste fermée) et
 * pagination « Précédent / Suivant · page x sur y ». La notice de démonstration
 * reste visible tant que les partenaires sont fictifs.
 */
export default function PartnersPage() {
  const { t } = useTranslation();
  const { lang = 'fr' } = useParams();
  const l = lang as Lang;

  const [partners, setPartners] = useState<Partner[]>([]);
  const [status, setStatus] = useState<Status>('loading');
  const [attempt, setAttempt] = useState(0);
  const [category, setCategory] = useState<PartnerCategory | 'all'>('all');
  const [page, setPage] = useState(1);

  useEffect(() => {
    let cancelled = false;
    setStatus('loading');
    (async () => {
      const data = await fetchPartners(l);
      // Démo chargée uniquement derrière `import.meta.env.DEV`.
      const demo = data && data.length > 0 ? [] : await loadDemoPartners();
      if (cancelled) return;
      const items = data && data.length > 0 ? data : demo;
      setPartners(items);
      setStatus(items.length > 0 ? 'ready' : data === null ? 'failed' : 'empty');
    })();
    return () => {
      cancelled = true;
    };
  }, [l, attempt]);

  const categories = useMemo(() => representedCategories(partners), [partners]);
  const filtered = useMemo(
    () => (category === 'all' ? partners : partners.filter((item) => item.category === category)),
    [partners, category],
  );

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const currentPage = Math.min(page, totalPages);
  const displayed = filtered.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE);

  const chooseCategory = (next: PartnerCategory | 'all') => {
    setCategory(next);
    setPage(1);
  };

  return (
    <Page pageKey="partners" title={t('partners.pageTitle')} description={t('partners.seoDescription')}>
      <PageHero
        title={t('partners.heroTitle')}
        intro={t('partners.introText')}
        crumbs={[{ label: t('partners.heroTitle') }]}
      />

      {/* Section marquee - Ceux qui nous font confiance */}
      {status === 'ready' && partners.length > 0 && (
        <Section tone="light" className="overflow-hidden bg-white">
          <Reveal>
            <h2 className="text-xs font-semibold uppercase tracking-[0.25em] text-turquoise-700">
              {t('partners.trustedTitle')}
            </h2>
            <p className="mt-4 max-w-2xl text-slate-600">{t('partners.trustedIntro')}</p>
          </Reveal>
          <Reveal delay={0.08}>
            <div className="relative left-1/2 mt-10 w-screen -translate-x-1/2">
              <LogoMarquee partners={partners} lang={l} />
            </div>
          </Reveal>
        </Section>
      )}

      {/* Section grille de cartes partenaires */}
      <Section tone="turquoise">
        <Reveal>
          <h2 className="text-xs font-semibold uppercase tracking-[0.25em] text-turquoise-800">
            {t('partners.partnersTitle')}
          </h2>
          <p className="mt-4 max-w-2xl text-slate-700">{t('partners.partnersIntro')}</p>
        </Reveal>

        {status === 'loading' && (
          <p className="mt-10 flex items-center gap-2 text-sm text-slate-600" role="status">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            {t('partners.loading')}
          </p>
        )}

        {status === 'failed' && (
          <div
            className="mt-10 rounded-card border border-dashed border-red-300 bg-white p-8 text-center shadow-card"
            role="alert"
          >
            <AlertTriangle className="mx-auto h-7 w-7 text-red-600" aria-hidden="true" />
            <p className="mt-4 text-sm text-slate-700">{t('partners.error')}</p>
            <button
              type="button"
              onClick={() => setAttempt((value) => value + 1)}
              className="mt-5 inline-flex items-center gap-2 rounded-full border border-ink/15 px-4 py-2 text-sm text-ink transition-colors hover:border-turquoise-500 hover:text-turquoise-700"
            >
              <RotateCcw className="h-4 w-4" aria-hidden="true" />
              {t('partners.retry')}
            </button>
          </div>
        )}

        {status === 'empty' && (
          <div className="mt-10 rounded-card border border-dashed border-turquoise-600/40 bg-white/70 p-10 text-center">
            <Globe className="mx-auto h-8 w-8 text-turquoise-600" aria-hidden="true" />
            <p className="mt-4 text-sm text-slate-600">{t('partners.empty')}</p>
          </div>
        )}

        {status === 'ready' && (
          <>
            {categories.length > 0 && (
              <div
                className="mt-10 flex flex-wrap gap-2"
                role="group"
                aria-label={t('partners.categoryFilter')}
              >
                <CategoryChip
                  active={category === 'all'}
                  label={t('partners.filterAll')}
                  onClick={() => chooseCategory('all')}
                />
                {categories.map((item) => (
                  <CategoryChip
                    key={item}
                    active={category === item}
                    label={t(`partners.categories.${item}`)}
                    onClick={() => chooseCategory(item)}
                  />
                ))}
              </div>
            )}

            <div className="mt-8 grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
              {displayed.map((partner, i) => (
                <Reveal key={partner.id} delay={(i % 3) * 0.05}>
                  <article className="flex h-full flex-col rounded-card border border-turquoise-600/20 bg-white/70 p-6 backdrop-blur-sm">
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex h-14 w-28 items-center justify-center rounded-md bg-white p-3">
                        {partner.logo ? (
                          <img
                            src={partner.logo}
                            alt={partner.alt[l]}
                            width={120}
                            height={60}
                            loading="lazy"
                            className="h-10 w-auto object-contain"
                          />
                        ) : (
                          <div className="flex h-10 w-10 items-center justify-center rounded-full bg-turquoise-100 font-display text-lg text-turquoise-800">
                            {partner.name[0] ?? '?'}
                          </div>
                        )}
                      </div>
                      {partner.category && (
                        <Badge>{t(`partners.categories.${partner.category}`)}</Badge>
                      )}
                    </div>
                    <h3 className="mt-4 font-display text-lg text-ink">{partner.name}</h3>
                    <p className="mt-2 flex-1 text-sm leading-relaxed text-slate-600">
                      {partner.description[l]}
                    </p>
                    {partner.url && (
                      <a
                        href={partner.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mt-4 inline-flex items-center gap-1.5 text-sm font-medium text-turquoise-700 hover:text-turquoise-900"
                      >
                        {t('partners.visitSite')}
                      </a>
                    )}
                  </article>
                </Reveal>
              ))}
            </div>

            {totalPages > 1 && (
              <nav
                className="mt-10 flex flex-wrap items-center justify-center gap-4"
                aria-label={t('partners.pagination')}
              >
                <button
                  type="button"
                  onClick={() => setPage(currentPage - 1)}
                  disabled={currentPage <= 1}
                  className="inline-flex items-center gap-1 rounded-full border border-ink/15 bg-white px-4 py-2 text-sm text-ink transition-colors hover:border-turquoise-500 hover:text-turquoise-700 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <ChevronLeft className="h-4 w-4" aria-hidden="true" />
                  {t('partners.paginationPrev')}
                </button>
                <p className="text-sm text-slate-600" aria-live="polite">
                  {t('partners.pageOf', { current: currentPage, total: totalPages })}
                </p>
                <button
                  type="button"
                  onClick={() => setPage(currentPage + 1)}
                  disabled={currentPage >= totalPages}
                  className="inline-flex items-center gap-1 rounded-full border border-ink/15 bg-white px-4 py-2 text-sm text-ink transition-colors hover:border-turquoise-500 hover:text-turquoise-700 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  {t('partners.paginationNext')}
                  <ChevronRight className="h-4 w-4" aria-hidden="true" />
                </button>
              </nav>
            )}

            {filtered.length === 0 && (
              <p className="mt-8 rounded-card border border-dashed border-turquoise-600/40 bg-white/70 p-8 text-center text-sm text-slate-600">
                {t('partners.emptyCategory')}
              </p>
            )}
          </>
        )}

        {/* Notice exemples fictifs — reste visible tant que les partenaires sont fictifs */}
        <Reveal delay={0.1}>
          <p className="mt-10 rounded-card border border-turquoise-600/30 bg-white/60 p-5 text-sm text-slate-600">
            {t('partners.notice')}
          </p>
        </Reveal>
      </Section>

      {/* CTA vers Contact */}
      <Section tone="light" className="bg-white">
        <Reveal>
          <div className="mx-auto max-w-2xl text-center">
            <h2 className="font-display text-display-lg text-ink">{t('partners.ctaTitle')}</h2>
            <p className="mt-5 leading-relaxed text-slate-600">{t('partners.ctaText')}</p>
            <Button href={pagePath(l, 'contact')} size="lg" className="mt-8">
              {t('partners.ctaButton')}
            </Button>
          </div>
        </Reveal>
      </Section>
    </Page>
  );
}

function CategoryChip({
  active,
  label,
  onClick,
}: {
  active: boolean;
  label: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={`rounded-full border px-4 py-2 text-sm font-medium transition-colors ${
        active
          ? 'border-turquoise-600 bg-turquoise-600 text-white'
          : 'border-ink/10 bg-white text-slate-600 hover:bg-turquoise-500/10 hover:text-turquoise-800'
      }`}
    >
      {label}
    </button>
  );
}

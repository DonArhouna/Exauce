import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useParams } from 'react-router-dom';
import { Page } from '@/components/layout/Page';
import { PageHero } from '@/components/layout/PageHero';
import { Reveal } from '@/components/ui/Reveal';
import { Section } from '@/components/ui/Section';
import { Button } from '@/components/ui/Button';
import { LogoMarquee } from '@/components/ui/LogoMarquee';
import { PARTNERS_MOCK } from '@/data/content.data';
import { fetchPartners } from '@/services/api/api';
import { pagePath } from '@/lib/routes';
import type { Lang, Partner } from '@/types/content';

/**
 * Page Partenaires - données depuis l'API (`GET /partners`) quand elle est
 * joignable, repli sur `PARTNERS_MOCK` (content.data.ts) sinon. Les textes,
 * l'ordre et les numéros sont identiques dans les deux cas (parité de rendu).
 */
export default function PartnersPage() {
  const { t } = useTranslation();
  const { lang = 'fr' } = useParams();
  const l = lang as Lang;
  const [partners, setPartners] = useState<Partner[]>(PARTNERS_MOCK);
  const [apiReady, setApiReady] = useState(false);

  useEffect(() => {
    let cancelled = false;
    fetchPartners(l).then((data) => {
      if (!cancelled) {
        setPartners(data ?? PARTNERS_MOCK);
        setApiReady(data !== null);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [l]);

  return (
    <Page
      title={t('partners.pageTitle')}
      description={t('partners.seoDescription')}
    >
      <PageHero
        title={t('partners.heroTitle')}
        intro={t('partners.introText')}
        crumbs={[{ label: t('partners.heroTitle') }]}
      />

      {/* Section marquee - Ceux qui nous font confiance */}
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

      {/* Section grille de cartes partenaires */}
      <Section tone="turquoise">
        <Reveal>
          <h2 className="text-xs font-semibold uppercase tracking-[0.25em] text-turquoise-800">
            {t('partners.partnersTitle')}
          </h2>
          <p className="mt-4 max-w-2xl text-slate-700">{t('partners.partnersIntro')}</p>
        </Reveal>

        <div className="mt-10 grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          {partners.map((partner, i) => (
            <Reveal key={partner.id} delay={i * 0.05}>
              <article className="flex h-full flex-col rounded-card border border-turquoise-600/20 bg-white/70 p-6 backdrop-blur-sm">
                <div className="flex items-center justify-center rounded-md bg-slate-50 p-4">
                  {partner.logo ? (
                    <img
                      src={partner.logo}
                      alt={partner.alt[l]}
                      width={120}
                      height={60}
                      loading="lazy"
                      className="h-12 w-auto object-contain"
                    />
                  ) : (
                    <div className="h-12 w-12 rounded-full bg-turquoise-100 flex items-center justify-center">
                      {partner.name[0] ?? '?'}
                    </div>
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

        {/* Notice exemples fictifs */}
        <Reveal delay={0.1}>
          <div className="mt-10 flex items-start gap-3 rounded-card border border-turquoise-600/30 bg-white/60 p-5 text-sm text-slate-600">
            {apiReady ? null : (
              <>
                <p>{t('partners.notice')}</p>
              </>
            )}
          </div>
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

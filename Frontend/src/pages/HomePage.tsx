import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useParams } from 'react-router-dom';
import { Page } from '@/components/layout/Page';
import { OrganizationJsonLd } from '@/lib/seo';
import { ORGANIZATION } from '@/data/content.data';
// Sections réutilisables (src/components/sections)
import { HeroSection } from '@/components/sections/HeroSection';
import { TrustBar } from '@/components/sections/TrustBar';
import { AboutPreviewSection } from '@/components/sections/AboutPreviewSection';
import { DomainCardsSection } from '@/components/sections/DomainsSection';
import { InterventionsSection } from '@/components/sections/InterventionsSection';
import { SectorsSection } from '@/components/sections/SectorsSection';
import { StatsSection } from '@/components/sections/StatsSection';
import { PublicationsSection } from '@/components/sections/PublicationsSection';
import { ContactCtaSection } from '@/components/sections/ContactCtaSection';
import { fetchPage, type PageDetail } from '@/services/api/api';
import { pageSections } from '@/services/api/pageSections';
import type { Lang } from '@/types/content';

/**
 * Accueil - vitrine du style. Alternance ivoire / abysse, motif signature.
 *
 * Les sections (hero, trust_bar, about_preview, grilles, stats, cta) et le
 * titre proviennent de l'API (`GET /pages/home`) quand elle est joignable.
 * Chaque bloc retombe champ par champ sur les locales (i18n +
 * content.data.ts) : sans API, ou pour un champ non traduit, le rendu reste
 * celui d'avant la liaison.
 */
export default function HomePage() {
  const { t, i18n } = useTranslation();
  const { lang = 'fr' } = useParams();
  const l = (lang === 'fr' || lang === 'en' ? lang : i18n.language) as Lang;
  const [page, setPage] = useState<PageDetail | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchPage('home', l).then((data) => {
      if (!cancelled) setPage(data);
    });
    return () => {
      cancelled = true;
    };
  }, [l]);

  // Titre éditorial de l'API (titre de page, sinon SEO), avec repli locales.
  // Le seed ne renseigne pas `pages.title` : sans ce chaînon, le titre du
  // document deviendrait vide dès que l'API répond.
  const apiTitle =
    firstNonEmpty(page?.titles?.[l], page?.title?.value, page?.seo_title?.[l]) ??
    t('meta.homeTitle');
  const sections = pageSections(page, l);

  return (
    <Page title={apiTitle}>
      <OrganizationJsonLd
        name={ORGANIZATION.name}
        email={ORGANIZATION.email}
        phoneFixed={ORGANIZATION.phoneFixed}
        phoneMobile={ORGANIZATION.phoneMobile}
        city={ORGANIZATION.city}
      />

      {page && (
        <ApiProvenance revision={page.revision} status={page.status} />
      )}

      {/* 1 — Hero plein écran (sombre) */}
      <HeroSection content={sections.hero} />

      {/* 2 — Bandeau de confiance (clair) */}
      <TrustBar content={sections.trust_bar} />

      {/* 3 — Cabinet + fondateur (clair) */}
      <AboutPreviewSection content={sections.about_preview} />

      {/* 4+5 — 7 domaines d'accompagnement + Audit externe mis en avant (blanc) */}
      <DomainCardsSection domains={sections.domains_grid} audit={sections.audit_grid} />

      {/* 6 — Interventions récurrentes / ponctuelles (turquoise clair) */}
      <InterventionsSection content={sections.interventions_grid} />

      {/* 7 — Secteurs (ivoire) */}
      <SectorsSection content={sections.sectors_grid} />

      {/* 8 — Chiffres structurels réels (encre sombre) */}
      <StatsSection content={sections.stats} />

      {/* 9 — Aperçu publications (blanc) */}
      <PublicationsSection content={sections.publications_grid} />

      {/* 10 — CTA final (sombre) */}
      <ContactCtaSection content={sections.cta} />
    </Page>
  );
}

function firstNonEmpty(...values: (string | undefined)[]): string | undefined {
  return values.find((value): value is string => typeof value === 'string' && value.trim() !== '');
}

function ApiProvenance({
  revision,
  status,
}: {
  revision: number;
  status: string;
}) {
  return (
    <div className="fixed bottom-2 right-2 z-50 rounded-card border border-turquoise-600/30 bg-white/80 backdrop-blur p-2 text-xs text-turquoise-900">
      <span className="font-semibold">Contenu éditorial depuis l'API</span>
      <br />
      révision {revision} · {status}
    </div>
  );
}

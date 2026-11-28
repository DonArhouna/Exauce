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
import type { Lang } from '@/types/content';

/**
 * Accueil - vitrine du style. Alternance ivoire / abysse, motif signature.
 *
 * Le titre de page et la révision éditoriale proviennent de l'API
 * (`GET /pages/home`) quand elle est joignable ; sinon la page bascule en
 * silence sur les locales (i18n + content.data.ts), qui restent la source de
 * vérité de repli.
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

  // Titre éditorial de l'API, avec repli sur les locales.
  const apiTitle = page?.titles?.[l] ?? page?.title?.value ?? t('meta.homeTitle');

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

      {/* 1 � Hero plein écran (sombre) */}
      <HeroSection />

      {/* 2 � Bandeau de confiance (clair) */}
      <TrustBar />

      {/* 3 � Cabinet + fondateur (clair) */}
      <AboutPreviewSection />

      {/* 4+5 � 7 domaines d'accompagnement + Audit externe mis en avant (blanc) */}
      <DomainCardsSection />

      {/* 6 � Interventions récurrentes / ponctuelles (turquoise clair) */}
      <InterventionsSection />

      {/* 7 � Secteurs (ivoire) */}
      <SectorsSection />

      {/* 8 � Chiffres structurels réels (encre sombre) */}
      <StatsSection />

      {/* 9 � Aperçu publications (blanc) */}
      <PublicationsSection />

      {/* 10 � CTA final (sombre) */}
      <ContactCtaSection />
    </Page>
  );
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

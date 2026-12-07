import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useParams } from 'react-router-dom';
import { Building2, MapPin, Phone, Mail, ExternalLink } from 'lucide-react';
import { Page } from '@/components/layout/Page';
import { PageHero } from '@/components/layout/PageHero';
import { Reveal } from '@/components/ui/Reveal';
import { Section } from '@/components/ui/Section';
import { Button } from '@/components/ui/Button';
import { Badge } from '@/components/ui/Card';
import { fetchOffices } from '@/services/api/api';
import { OFFICES } from '@/data/content.data';
import { pagePath } from '@/lib/routes';
import type { Lang, Location } from '@/types/content';

/**
 * Page Bureaux — `GET /offices` quand l'API est joignable, repli sur
 * `OFFICES` (data/content.data.ts) sinon. Les adresses, téléphones et
 * e-mails proviennent du document source (à confirmer par le cabinet).
 *
 * Rendu identique entre l'API et le repli : mêmes textes, même ordre,
 * mêmes champs affichés.
 */
export default function OfficesPage() {
  const { t } = useTranslation();
  const { lang = 'fr' } = useParams();
  const l = lang as Lang;

  const [offices, setOffices] = useState<Location[]>(OFFICES);

  useEffect(() => {
    let cancelled = false;
    fetchOffices().then((data) => {
      if (!cancelled && data) setOffices(data);
    });
    return () => {
      cancelled = true;
    };
  }, [l]);

  return (
    <Page
      pageKey="offices"
      title={`${t('nav.offices')} — EXAUCE Audit & Conseils`}
      description={t('offices.seoDescription')}
    >
      <PageHero
        title={t('offices.pageTitle')}
        intro={t('offices.introText')}
        crumbs={[{ label: t('nav.offices') }]}
      />

      {offices.length === 0 ? (
        <Section tone="light" className="bg-white">
          <Reveal>
            <div className="mx-auto max-w-2xl text-center py-16">
              <p className="text-slate-600">{t('offices.noOffice')}</p>
            </div>
          </Reveal>
        </Section>
      ) : (
        <Section tone="light" className="bg-white">
          <Reveal>
            <div className="mx-auto max-w-6xl space-y-10 px-5 sm:px-8">
              {offices.map((office) => (
                <article
                  key={office.id}
                  className="rounded-card border border-ink/10 bg-white shadow-card p-8 md:p-12"
                >
                  <div className="flex flex-col md:flex-row gap-8 items-start">
                    <div className="flex-shrink-0">
                      <Building2
                        className="h-8 w-8 text-turquoise-600"
                        aria-hidden="true"
                      />
                    </div>
                    <div className="flex-1 space-y-2">
                      <div className="flex items-center gap-2">
                        <h3 className="font-display text-lg text-ink">
                          {office.name ? office.name[l] : t('offices.unnamed')}
                        </h3>
                        {office.isHeadquarters && (
                          <Badge tone="light">
                            {t('offices.headquarters')}
                          </Badge>
                        )}
                      </div>
                      {office.addressLines && office.addressLines.length > 0 && (
                        <p className="text-sm text-slate-600">
                          <MapPin className="mr-2 h-4 w-4 text-turquoise-600" aria-hidden="true" />
                          {office.addressLines.join(', ')}
                        </p>
                      )}
                      {office.city && (
                        <p className="text-sm text-slate-600">
                          <MapPin className="mr-2 h-4 w-4 text-turquoise-600" aria-hidden="true" />
                          {office.city[l]}
                        </p>
                      )}
                    </div>
                    <div className="text-right md:text-left space-y-1">
                      {office.phoneFixed && (
                        <p className="text-sm text-slate-600">
                          <Phone className="mr-2 h-4 w-4 text-turquoise-600" aria-hidden="true" />
                          {office.phoneFixed}
                        </p>
                      )}
                      {office.phoneMobile && (
                        <p className="text-sm text-slate-600">
                          <Phone className="mr-2 h-4 w-4 text-turquoise-600" aria-hidden="true" />
                          {office.phoneMobile}
                        </p>
                      )}
                      {office.email && (
                        <p className="text-sm text-slate-600">
                          <Mail className="mr-2 h-4 w-4 text-turquoise-600" aria-hidden="true" />
                          <a
                            href={`mailto:${office.email}`}
                            className="text-turquoise-600 hover:underline"
                          >
                            {office.email}
                          </a>
                        </p>
                      )}
                      {office.mapUrl && (
                        <a
                          href={office.mapUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-sm text-turquoise-600 hover:underline inline-flex items-center gap-1.5"
                        >
                          <ExternalLink className="h-4 w-4" aria-hidden="true" />
                          {t('offices.viewMap')}
                        </a>
                      )}
                    </div>
                  </div>
                </article>
              ))}
            </div>
          </Reveal>
        </Section>
      )}

      {/* CTA vers Contact */}
      <Section tone="light" className="bg-white">
        <Reveal>
          <div className="mx-auto max-w-2xl text-center">
            <h2 className="font-display text-display-lg text-ink">
              {t('offices.ctaTitle')}
            </h2>
            <p className="mt-5 leading-relaxed text-slate-600">
              {t('offices.ctaText')}
            </p>
            <Button href={pagePath(l, 'contact')} size="lg" className="mt-8">
              {t('common.contactUs')}
            </Button>
          </div>
        </Reveal>
      </Section>
    </Page>
  );
}

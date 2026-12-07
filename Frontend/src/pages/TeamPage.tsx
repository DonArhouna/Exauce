import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useParams } from 'react-router-dom';
import { Mail, Linkedin } from 'lucide-react';
import { Page } from '@/components/layout/Page';
import { PageHero } from '@/components/layout/PageHero';
import { Reveal } from '@/components/ui/Reveal';
import { Section } from '@/components/ui/Section';
import { Button } from '@/components/ui/Button';
import { fetchTeam } from '@/services/api/api';
import { TEAM_MOCK } from '@/data/content.data';
import { pagePath } from '@/lib/routes';
import type { Lang, TeamMember } from '@/types/content';

/**
 * Page Équipe — `GET /team` quand l'API est joignable, repli sur
 * `TEAM_MOCK` (data/content.data.ts) sinon. Le fondateur et les membres
 * de l'équipe sont affichés avec leur rôle, bio et contacts.
 *
 * Rendu identique entre l'API et le repli : mêmes textes, même ordre,
 * mêmes champs affichés.
 */
export default function TeamPage() {
  const { t } = useTranslation();
  const { lang = 'fr' } = useParams();
  const l = lang as Lang;

  const [team, setTeam] = useState<TeamMember[]>(TEAM_MOCK);

  useEffect(() => {
    let cancelled = false;
    fetchTeam().then((data) => {
      if (!cancelled && data) setTeam(data);
    });
    return () => {
      cancelled = true;
    };
  }, [l]);

  const founders = team.filter((member) => member.isFounder);
  const members = team.filter((member) => !member.isFounder);

  return (
    <Page
      pageKey="team"
      title={`${t('nav.team')} — EXAUCE Audit & Conseils`}
      description={t('team.seoDescription')}
    >
      <PageHero
        title={t('team.pageTitle')}
        intro={t('team.introText')}
        crumbs={[{ label: t('nav.team') }]}
      />

      {/* Fondateur */}
      {founders.length > 0 && (
        <Section tone="light" className="bg-white">
          <Reveal>
            <div className="mx-auto max-w-6xl px-5 sm:px-8">
              <h2 className="text-xs font-semibold uppercase tracking-[0.25em] text-turquoise-700">
                {t('team.founderTitle')}
              </h2>
              <div className="mt-8 grid gap-12 md:grid-cols-2 lg:grid-cols-3">
                {founders.map((member) => (
                  <article
                    key={member.id}
                    className="rounded-card border border-ink/10 bg-white shadow-card p-6"
                  >
                    <div className="flex items-start gap-4">
                      {member.photoUrl ? (
                        <img
                          src={member.photoUrl}
                          alt={member.fullName[l]}
                          className="w-20 h-20 rounded-full object-cover"
                          loading="lazy"
                        />
                      ) : (
                        <div className="w-20 h-20 rounded-full bg-turquoise-100 flex items-center justify-center text-turquoise-700 font-medium">
                          {member.fullName[l][0] ?? '?'}
                        </div>
                      )}
                      <div>
                        <h3 className="font-display text-lg text-ink">
                          {member.fullName[l]}
                        </h3>
                        <p className="mt-1 text-sm text-turquoise-600 font-medium">
                          {member.role[l]}
                        </p>
                        {member.bio && (
                          <p className="mt-4 text-sm leading-relaxed text-slate-600">
                            {member.bio[l]}
                          </p>
                        )}
                        {member.email && (
                          <p className="mt-4 text-sm text-slate-600 flex items-center gap-2">
                            <Mail className="h-4 w-4 text-turquoise-600" aria-hidden="true" />
                            <a
                              href={`mailto:${member.email}`}
                              className="text-turquoise-600 hover:underline"
                            >
                              {member.email}
                            </a>
                          </p>
                        )}
                        {member.linkedinUrl && (
                          <a
                            href={member.linkedinUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="mt-2 inline-flex items-center gap-1.5 text-sm text-turquoise-600 hover:underline"
                          >
                            <Linkedin className="h-4 w-4" aria-hidden="true" />
                            {t('team.viewLinkedIn')}
                          </a>
                        )}
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            </div>
          </Reveal>
        </Section>
      )}

      {/* Équipe */}
      {members.length > 0 && (
        <Section tone="turquoise" className="bg-white">
          <Reveal>
            <div className="mx-auto max-w-6xl px-5 sm:px-8">
              <h2 className="text-xs font-semibold uppercase tracking-[0.25em] text-turquoise-800">
                {t('team.membersTitle')}
              </h2>
              <div className="mt-10 grid gap-8 md:grid-cols-2 lg:grid-cols-3">
                {members.map((member) => (
                  <article
                    key={member.id}
                    className="rounded-card border border-ink/10 bg-white shadow-card p-6"
                  >
                    <div className="flex items-start gap-4">
                      {member.photoUrl ? (
                        <img
                          src={member.photoUrl}
                          alt={member.fullName[l]}
                          className="w-16 h-16 rounded-full object-cover"
                          loading="lazy"
                        />
                      ) : (
                        <div className="w-16 h-16 rounded-full bg-ivory flex items-center justify-center text-ink font-medium">
                          {member.fullName[l][0] ?? '?'}
                        </div>
                      )}
                      <div>
                        <h3 className="font-display text-base text-ink">
                          {member.fullName[l]}
                        </h3>
                        <p className="mt-1 text-sm text-turquoise-600 font-medium">
                          {member.role[l]}
                        </p>
                        {member.bio && (
                          <p className="mt-3 text-sm leading-relaxed text-slate-600">
                            {member.bio[l]}
                          </p>
                        )}
                        {member.email && (
                          <p className="mt-4 text-sm text-slate-600 flex items-center gap-2">
                            <Mail className="h-4 w-4 text-turquoise-600" aria-hidden="true" />
                            <a
                              href={`mailto:${member.email}`}
                              className="text-turquoise-600 hover:underline"
                            >
                              {member.email}
                            </a>
                          </p>
                        )}
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            </div>
          </Reveal>
        </Section>
      )}

      {team.length === 0 && (
        <Section tone="light" className="bg-white">
          <Reveal>
            <div className="mx-auto max-w-2xl text-center py-16">
              <p className="text-slate-600">{t('team.noMember')}</p>
            </div>
          </Reveal>
        </Section>
      )}

      {/* CTA vers Contact */}
      <Section tone="light" className="bg-white">
        <Reveal>
          <div className="mx-auto max-w-2xl text-center">
            <h2 className="font-display text-display-lg text-ink">
              {t('team.ctaTitle')}
            </h2>
            <p className="mt-5 leading-relaxed text-slate-600">
              {t('team.ctaText')}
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

import type { Partner } from '@/types/content';

/**
 * Partenaires de démonstration — **développement uniquement**.
 *
 * Le module n'est importé que derrière `import.meta.env.DEV` (voir
 * `data/partners.ts`) : Vite l'écarte du bundle de production et
 * `scripts/check-bundle.mjs` échoue si un nom fictif s'y retrouve. En
 * production, une API muette laisse la page sur son état d'erreur — jamais de
 * faux partenaires.
 *
 * Les noms, logos et descriptions sont fictifs et la notice de la page le dit.
 * `category` relève de la liste fermée `PARTNER_CATEGORIES` (lib/partners.ts) :
 * le contrat ne la sert pas encore, elle reste un attribut d'affichage local.
 */
export const PARTNERS_MOCK: Partner[] = [
  {
    id: 'partner-1',
    code: 'partner-1',
    name: 'Partenaire Alpha',
    category: 'institution',
    logo: '/partners/partner-1.svg',
    alt: { fr: 'Logo Partenaire Alpha', en: 'Partner Alpha logo' },
    description: {
      fr: "Exemple de partenariat — organisme fictif de financement et d'appui aux entreprises.",
      en: 'Sample partnership — fictional business support and financing organisation.',
    },
    url: undefined,
  },
  {
    id: 'partner-2',
    code: 'partner-2',
    name: 'Partenaire Beta',
    category: 'institution',
    logo: '/partners/partner-2.svg',
    alt: { fr: 'Logo Partenaire Beta', en: 'Partner Beta logo' },
    description: {
      fr: "Exemple de partenariat — institution fictive d'accompagnement et de développement des PME.",
      en: 'Sample partnership — fictional institution for SME development and support.',
    },
    url: undefined,
  },
  {
    id: 'partner-3',
    code: 'partner-3',
    name: 'Partenaire Gamma',
    category: 'audit',
    logo: '/partners/partner-3.svg',
    alt: { fr: 'Logo Partenaire Gamma', en: 'Partner Gamma logo' },
    description: {
      fr: 'Exemple de partenariat — organisme fictif de certification et de conformité réglementaire.',
      en: 'Sample partnership — fictional certification and regulatory compliance body.',
    },
    url: undefined,
  },
  {
    id: 'partner-4',
    code: 'partner-4',
    name: 'Partenaire Delta',
    category: 'advisory',
    logo: '/partners/partner-4.svg',
    alt: { fr: 'Logo Partenaire Delta', en: 'Partner Delta logo' },
    description: {
      fr: "Exemple de partenariat — réseau fictif d'experts-comptables et de cabinets de conseil.",
      en: 'Sample partnership — fictional network of chartered accountants and advisory firms.',
    },
    url: undefined,
  },
  {
    id: 'partner-5',
    code: 'partner-5',
    name: 'Partenaire Epsilon',
    category: 'institution',
    logo: '/partners/partner-5.svg',
    alt: { fr: 'Logo Partenaire Epsilon', en: 'Partner Epsilon logo' },
    description: {
      fr: 'Exemple de partenariat — fonds fictif de garantie et de soutien à la création entreprise.',
      en: 'Sample partnership — fictional guarantee fund and business creation support.',
    },
    url: undefined,
  },
  {
    id: 'partner-6',
    code: 'partner-6',
    name: 'Partenaire Zeta',
    category: 'institution',
    logo: '/partners/partner-6.svg',
    alt: { fr: 'Logo Partenaire Zeta', en: 'Partner Zeta logo' },
    description: {
      fr: "Exemple de partenariat — chambre fictive de commerce et d'industrie sous-régionale.",
      en: 'Sample partnership — fictional sub-regional chamber of commerce and industry.',
    },
    url: undefined,
  },
  {
    id: 'partner-7',
    code: 'partner-7',
    name: 'Partenaire Eta',
    category: 'training',
    logo: '/partners/partner-7.svg',
    alt: { fr: 'Logo Partenaire Eta', en: 'Partner Eta logo' },
    description: {
      fr: "Exemple de partenariat — organisme fictif de formation professionnelle et d'insertion.",
      en: 'Sample partnership — fictional vocational training and employment organisation.',
    },
    url: undefined,
  },
  {
    id: 'partner-8',
    code: 'partner-8',
    name: 'Partenaire Theta',
    category: 'advisory',
    logo: '/partners/partner-8.svg',
    alt: { fr: 'Logo Partenaire Theta', en: 'Partner Theta logo' },
    description: {
      fr: "Exemple de partenariat — association fictive d'entrepreneurs et de dirigeants d'entreprise.",
      en: 'Sample partnership — fictional association of entrepreneurs and business leaders.',
    },
    url: undefined,
  },
];

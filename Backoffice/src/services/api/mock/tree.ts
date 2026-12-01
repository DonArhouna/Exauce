/**
 * Arbre des services (mock), EF-508.
 *
 * `GET/POST /admin/content/tree`, `PATCH /admin/tree/{id}`,
 * `POST /admin/tree/{id}/move`, `POST /admin/tree/{id}/restore`,
 * `PUT /admin/content/node/{id}/translation/{lang}`.
 *
 * Écarts consignés (docs/mock-divergences.md §12) :
 * - la suppression est logique (`status = 'archived'`) : le nœud reste dans
 *   l'arbre, masqué sauf avec `include_archived`, et se restaure ;
 * - `GET /admin/content/tree` porte un paramètre `all_langs` : le mock renvoie
 *   toujours les deux langues (équivalent `all_langs=true`) ;
 * - le contrat nomme les enfants différemment selon le niveau (`domains`,
 *   `groups`, `services`) : le mock renvoie un champ uniforme `children` ;
 * - le renommage d'un nœud passe par la route translation par langue ;
 *   `source_key` (ancre publique du seed) n'est jamais modifiable ;
 * - les positions sont renormalisées (1..n) après chaque mutation : pas de
 *   409 `POSITION_CONFLICT` côté mock.
 *
 * Seed : structure exacte des données publiques (`Frontend/src/data/content.data.ts`,
 * `SERVICES`), bilingue FR/EN.
 */
import type {
  AdminTreeNode,
  AdminTreePayload,
  ContentLang,
  NodeMoveWrite,
  NodePatchWrite,
  NodeTranslation,
  NodeTranslationWrite,
  NodeUpsert,
  TreeNodeType,
} from '../types';

export type TreeMutation =
  | { ok: true; value: AdminTreeNode }
  | {
      ok: false;
      code: 'not_found' | 'invalid' | 'not_allowed' | 'conflict' | 'last_node';
      field?: string;
    };

const LANGS: ContentLang[] = ['fr', 'en'];

/** Parent attendu pour chaque type de nœud (`null` = racine). */
const PARENT_TYPE: Record<TreeNodeType, TreeNodeType | null> = {
  family: null,
  domain: 'family',
  group: 'domain',
  service: 'group',
};

/** Type de nœud par profondeur : famille → domaine → groupe → prestation. */
const TYPE_BY_DEPTH: TreeNodeType[] = ['family', 'domain', 'group', 'service'];

interface SeedNode {
  /** Clé publique stable du seed (absente pour les prestations). */
  key?: string;
  /** Slugs FR/EN (absents pour les prestations : dérivés du titre). */
  s?: [string, string];
  t: [string, string];
  i?: [string, string];
  g?: [string, string];
  c?: SeedNode[];
}

/** Données seed : reprises fidèlement de `content.data.ts` (SERVICES). */
const SEED: SeedNode[] = [
  {
    key: 'accompagnement',
    s: ['accompagnement', 'support'],
    t: ['Accompagnement', 'Support'],
    g: ['(Assistance, Conseil, Formation)', '(Assistance, Advice, Training)'],
    i: [
      "Nos services d'accompagnement consistent en un cheminement pas à pas, sous forme d'assistance, de conseil et de formation, dans tous les aspects liés à la vie d'une entité, à but lucratif ou non.",
      'Our support services consist of a step-by-step path, in the form of assistance, advice and training, in all aspects linked to the life of an entity, for-profit or not.',
    ],
    c: [
      {
        key: 'gouvernance',
        s: ['gouvernance', 'governance'],
        t: ['Gouvernance', 'Governance'],
        i: [
          'EXAUCE accompagne aussi bien les associés que les administrateurs à jouer pleinement leurs rôles dans la gouvernance de leurs organisations.',
          'EXAUCE supports both shareholders and administrators in fully playing their roles in the governance of their organizations.',
        ],
        c: [
          {
            key: 'niveau-associes',
            s: ['niveau-associes', 'shareholders-level'],
            t: ['Niveau Associés', 'Shareholders Level'],
            i: [
              "EXAUCE accompagne les propriétaires dans la mise en œuvre de l'intégralité des actions de gouvernance de leurs entités, par le biais de la structuration, l'organisation et le fonctionnement des diverses instances qui leur sont dévolues.",
              'EXAUCE supports owners in the implementation of all the governance actions of their entities, through the structuring, organization and operation of the various bodies assigned to them.',
            ],
            c: [
              { t: ['Structuration des assemblées des associés', "Structuring of shareholders' meetings"] },
              { t: ['Organisation des assemblées des associés', "Organization of shareholders' meetings"] },
              { t: ['Fonctionnement des assemblées des associés', "Operation of shareholders' meetings"] },
              { t: ['Formation des associés', 'Shareholder training'] },
            ],
          },
          {
            key: 'niveau-administrateurs',
            s: ['niveau-administrateurs', 'administrators-level'],
            t: ['Niveau Administrateurs', 'Administrators Level'],
            i: [
              "EXAUCE accompagne également les administrateurs dans l'exercice de leur rôle délégué par les propriétaires, par le biais de la structuration, l'organisation et le fonctionnement des diverses instances qui leur sont dévolues.",
              'EXAUCE also supports administrators in exercising their role delegated by the owners, through the structuring, organization and operation of the various bodies assigned to them.',
            ],
            c: [
              { t: ["Structuration des organes d'administration", 'Structuring of administrative bodies'] },
              { t: ["Organisation des organes d'administration", 'Organization of administrative bodies'] },
              { t: ["Fonctionnement des organes d'administration", 'Operation of administrative bodies'] },
              { t: ['Formation des administrateurs', 'Board members training'] },
            ],
          },
        ],
      },
      {
        key: 'organisation-strategie',
        s: ['organisation-strategie', 'organization-strategy'],
        t: ['Organisation & Stratégie', 'Organization & Strategy'],
        i: [
          "EXAUCE accompagne toutes les organisations dans la réflexion, la planification et la mise en œuvre en matière d'organisation et de stratégie.",
          'EXAUCE supports all organizations in reflection, planning and implementation in terms of organization and strategy.',
        ],
        c: [
          {
            key: 'strategie-inter-entreprise',
            s: ['strategie-inter-entreprise', 'inter-company-strategy'],
            t: ['Stratégie inter-entreprise', 'Inter-company Strategy'],
            i: [
              'EXAUCE accompagne les organisations dans tous leurs processus de stratégie concurrentielle.',
              'EXAUCE supports organizations in all their competitive strategy processes.',
            ],
            c: [
              { t: ['Réflexion et analyse stratégiques', 'Strategic thinking and analysis'] },
              { t: ['Planification et organisation stratégiques', 'Strategic planning and organization'] },
              { t: ['Identification et mise en œuvre des actions stratégiques', 'Identification and implementation of strategic actions'] },
              { t: ['Formation des dirigeants', 'Training of managers'] },
            ],
          },
          {
            key: 'strategie-intra-entreprise',
            s: ['strategie-intra-entreprise', 'intra-company-strategy'],
            t: ['Stratégie intra-entreprise', 'Intra-company Strategy'],
            i: [
              'EXAUCE accompagne également les organisations dans tous leurs processus de stratégie de croissance et développement ou de dégagement.',
              'EXAUCE also supports organizations in all their growth, development or divestment strategy processes.',
            ],
            c: [
              { t: ["Acquisition d'entité", 'Entity acquisition'] },
              { t: ['Fusion avec d’autres entités', 'Merger with other entities'] },
              { t: ["Apport partiel d'actif", 'Partial asset contribution'] },
              { t: ['Scission en plusieurs entités', 'Split into several entities'] },
              { t: ["Cession d'entité ou d'activité", 'Transfer of entity or activity'] },
              { t: ['Augmentation et réduction de capital', 'Capital increase and reduction'] },
              { t: ['Plan d’affaires et recherche de financement', 'Business plan and search for financing'] },
              { t: ['Formation des administrateurs et dirigeants', 'Training of board members and managers'] },
            ],
          },
          {
            key: 'organisation-structurelle-fonctionnelle',
            s: ['organisation-structurelle-fonctionnelle', 'structural-functional-organization'],
            t: ['Organisation structurelle et fonctionnelle', 'Structural and Functional Organization'],
            i: [
              'EXAUCE accompagne les organisations dans la mise en place de leurs organisations structurelle et fonctionnelle, en adéquation avec leurs objectifs visés et leurs ressources mobilisables.',
              'EXAUCE supports organizations in setting up their structural and functional organizations, in line with their targeted objectives and their available resources.',
            ],
            c: [
              { t: ["Structuration et organisation de groupes d'entités", 'Structuring and organization of groups of entities'] },
              { t: ["Structuration et formalisation d'organigramme", 'Structuring and formalizing an organization chart'] },
              { t: ['Répartition des tâches et activités', 'Distribution of tasks and activities'] },
              { t: ["Calibrage d'effectifs et plans sociaux", 'Workforce calibration and social plans'] },
              { t: ['Fiche de poste du personnel', 'Staff job descriptions'] },
              { t: ['Formalisation de workflows structurels et fonctionnels', 'Formalization of structural and functional workflows'] },
              { t: ['Formation des administrateurs et dirigeants', 'Training of board members and managers'] },
            ],
          },
        ],
      },
      {
        key: 'audit-controle-interne',
        s: ['audit-controle-interne', 'audit-internal-control'],
        t: ['Audit & Contrôle Interne', 'Audit & Internal Control'],
        i: [
          "EXAUCE accompagne tout type d'organisation dans la maîtrise de sa fonction d'audit interne et de son dispositif de contrôle interne.",
          'EXAUCE supports all kinds of organizations in mastering their internal audit function and their internal control system.',
        ],
        c: [
          {
            key: 'fonction-audit-interne',
            s: ['fonction-audit-interne', 'internal-audit-function'],
            t: ["Fonction d'Audit Interne", 'Internal Audit Function'],
            i: [
              "EXAUCE accompagne les organisations dans la maîtrise de leurs fonctions d'audit interne, dans l'optique de leur assurer une gestion optimale de l'intégralité de leurs risques.",
              'EXAUCE supports organizations in mastering their internal audit functions, with a view to ensuring optimal management of all their risks.',
            ],
            c: [
              { t: ["Constitution et mise en place de comités d'audit au sein des organes d'administration", 'Establishment of audit committees within administrative bodies'] },
              { t: ["Constitution et mise en place de la fonction d'audit interne", 'Establishment and implementation of the internal audit function'] },
              { t: ["Externalisation intégrale de la fonction d'audit interne", 'Full outsourcing of the internal audit function'] },
              { t: ["Externalisation de tâches relevant de la fonction d'audit interne", 'Outsourcing of tasks relating to the internal audit function'] },
              { t: ['Élaboration, refonte ou mise à jour de cartographies des risques', 'Development, redesign or update of risk mappings'] },
              { t: ["Élaboration, refonte ou mise à jour du manuel d'audit interne", 'Development, redesign or updating of internal audit guidelines'] },
              { t: ['Formation des administrateurs, dirigeants et employés', 'Training of board members, managers and employees'] },
            ],
          },
          {
            key: 'systeme-controle-interne',
            s: ['systeme-controle-interne', 'internal-control-system'],
            t: ['Système de Contrôle Interne', 'Internal Control System'],
            i: [
              "EXAUCE accompagne également les organisations dans la mise sur pied d'un dispositif performant de contrôle interne, dans la perspective de leur assurer une maîtrise permanente de l'intégralité de leurs risques et à tous les niveaux.",
              'EXAUCE also supports organizations in setting up an efficient internal control system, with a view to ensuring permanent control of all their risks and at all levels.',
            ],
            c: [
              { t: ['Élaboration, refonte ou mise à jour de manuels des normes et procédures', 'Development, redesign or updating of standards and procedures manuals'] },
              { t: ['Formalisation de workflows de contrôle', 'Formalization of control workflows'] },
              { t: ['Élaboration d’un document de formalisation des incompatibilités de tâches', 'Development of a document formalizing task incompatibilities'] },
              { t: ['Formation des administrateurs, dirigeants et employés', 'Training of board members, managers and employees'] },
            ],
          },
        ],
      },
      {
        key: 'systeme-information',
        s: ['systeme-information', 'information-system'],
        t: ["Système d'Information", 'Information System'],
        i: [
          "EXAUCE accompagne les organisations de toute sorte dans la possession d'un système d'information le plus performant possible.",
          'EXAUCE supports all kinds of organizations in having the most efficient information system possible.',
        ],
        c: [
          {
            key: 'application-logicielle',
            s: ['application-logicielle', 'software-application'],
            t: ['Application Logicielle', 'Software Application'],
            i: [
              "EXAUCE accompagne les organisations dans la satisfaction de leurs besoins de disponibilité d'applications logicielles leur facilitant les traitements afférents à une fonction donnée.",
              'EXAUCE supports organizations in meeting their software application availability needs to facilitate processing relating to a given function.',
            ],
            c: [
              { t: ['Implémentation de logiciels comptables et financiers', 'Implementation of accounting and financial software'] },
              { t: ['Implémentation de logiciels de gestion de trésorerie', 'Implementation of cash management software'] },
              { t: ['Implémentation de logiciels de gestion commerciale (achats, ventes, stocks, production)', 'Implementation of commercial management software (purchasing, sales, inventory, production)'] },
              { t: ["Implémentation de logiciels de compilation d'information financière", 'Implementation of financial information compilation software'] },
              { t: ['Implémentation de logiciels de gestion des ressources humaines et de traitement de la paye', 'Implementation of human resources management and payroll processing software'] },
              { t: ['Mise à disposition de logiciels comptables et financiers', 'Provision of accounting and financial software'] },
              { t: ['Mise à disposition de logiciels de gestion de trésorerie', 'Provision of cash management software'] },
              { t: ['Mise à disposition de logiciels de gestion commerciale (achats, ventes, stocks, production)', 'Provision of commercial management software (purchasing, sales, inventory, production)'] },
              { t: ["Mise à disposition de logiciels de compilation d'information financière", 'Provision of financial information compilation software'] },
              { t: ['Mise à disposition de logiciels de gestion des ressources humaines et de traitement de la paye', 'Provision of human resources management and payroll processing software'] },
              { t: ['Formation des dirigeants et employés', 'Training of managers and employees'] },
            ],
          },
          {
            key: 'progiciel-gestion-integre',
            s: ['progiciel-gestion-integre', 'enterprise-resource-planning'],
            t: ['Progiciel de Gestion Intégré (ERP)', 'Enterprise Resource Planning'],
            i: [
              'EXAUCE accompagne aussi les organisations dans la satisfaction de leurs besoins de disponibilité de progiciels intégrés de gestion.',
              'EXAUCE also supports organizations in meeting their needs for availability of Enterprise Resource Planning (ERP).',
            ],
            c: [
              { t: ['Implémentation de progiciels intégrés de gestion', 'Implementation of Enterprise Resource Planning'] },
              { t: ['Mise à disposition de progiciels intégrés de gestion', 'Provision of Enterprise Resource Planning'] },
              { t: ['Formation des dirigeants et employés', 'Training of managers and employees'] },
            ],
          },
          {
            key: 'dematerialisation-numerisation',
            s: ['dematerialisation-numerisation', 'dematerialization-digitization'],
            t: ['Dématérialisation et numérisation', 'Dematerialization and Digitization'],
            i: [
              "EXAUCE accompagne également les organisations dans leur projet de numérisation et de dématérialisation intégrale de leurs activités, impliquant la gestion électronique de documents.",
              'EXAUCE also supports organizations in their digitization and complete dematerialization projects, involving electronic document management.',
            ],
            c: [
              { t: ["Implémentation d'applications de dématérialisation", 'Implementation of dematerialization applications'] },
              { t: ["Mise à disposition d'applications de dématérialisation", 'Provision of dematerialization applications'] },
              { t: ['Formation des dirigeants et employés', 'Training of managers and employees'] },
            ],
          },
        ],
      },
      {
        key: 'gestion-financiere',
        s: ['gestion-financiere', 'financial-management'],
        t: ['Gestion Financière', 'Financial Management'],
        i: [
          'EXAUCE accompagne les organisations dans la maîtrise de tous les aspects liés à leur gestion financière.',
          'EXAUCE supports organizations in mastering all aspects related to their financial management.',
        ],
        c: [
          {
            key: 'comptabilite',
            s: ['comptabilite', 'accounting'],
            t: ['Comptabilité (générale, analytique, budgétaire)', 'Accounting (General, Analytical, Budgetary)'],
            i: [
              "EXAUCE accompagne les organisations dans la satisfaction de leurs besoins de disponibilité d'un dispositif performant de gestion comptable et financière.",
              'EXAUCE supports organizations in meeting their needs for the availability of an efficient accounting and financial management system.',
            ],
            c: [
              { t: ['Mise en place de systèmes comptables et financiers', 'Implementation of accounting and financial systems'] },
              { t: ['Révision de systèmes comptables et financiers', 'Review of accounting and financial systems'] },
              { t: ['Externalisation intégrale de la fonction comptable et financière', 'Full outsourcing of the accounting and financial function'] },
              { t: ['Externalisation de tâches relevant de la fonction comptable et financière', 'Outsourcing of tasks relating to the accounting and financial function'] },
              { t: ['Formation des dirigeants et employés', 'Training of managers and employees'] },
            ],
          },
          {
            key: 'gestion-operationnelle',
            s: ['gestion-operationnelle', 'operational-management'],
            t: ['Opérationnelle (achat, vente, stock, production, trésorerie)', 'Operational (Purchase, Sale, Inventory, Production, Treasury)'],
            i: [
              "EXAUCE accompagne également les organisations dans la satisfaction de leurs besoins de disponibilité d'un dispositif performant de gestion opérationnelle.",
              'EXAUCE also supports organizations in meeting their availability needs for an efficient operational management system.',
            ],
            c: [
              { t: ['Mise en place de systèmes de gestion opérationnelle', 'Implementation of operational management systems'] },
              { t: ['Révision de systèmes de gestion opérationnelle', 'Review of operational management systems'] },
              { t: ['Externalisation de tâches relevant des fonctions opérationnelles', 'Outsourcing of tasks relating to operational functions'] },
              { t: ['Formation des dirigeants et employés', 'Training of managers and employees'] },
            ],
          },
          {
            key: 'compilation-information-financiere',
            s: ['compilation-information-financiere', 'financial-information-compilation'],
            t: ["Compilation d'Information Financière", 'Compilation of Financial Information'],
            i: [
              "EXAUCE accompagne les organisations dans la satisfaction de leurs besoins de disponibilité d'informations financières.",
              'EXAUCE supports organizations in meeting their needs for availability of financial information.',
            ],
            c: [
              { t: ["Compilation d'informations financières décisionnelles", 'Compilation of decision-making financial information'] },
              { t: ["Élaboration d'états financiers sociaux", 'Preparation of stand-alone financial statements'] },
              { t: ["Élaboration d'états financiers combinés ou consolidés", 'Preparation of combined or consolidated financial statements'] },
              { t: ["Compilation d'informations financières prévisionnelles", 'Compilation of forecast financial information'] },
              { t: ['Formation des dirigeants et employés', 'Training of managers and employees'] },
            ],
          },
          {
            key: 'reporting-financier',
            s: ['reporting-financier', 'financial-reporting'],
            t: ['Reporting Financier', 'Financial Reporting'],
            i: [
              'EXAUCE accompagne également les organisations dans la satisfaction de leurs besoins de reporting financier.',
              'EXAUCE also supports organizations in meeting their financial reporting needs.',
            ],
            c: [
              { t: ['Mise en place de systèmes de reporting financier', 'Implementation of financial reporting systems'] },
              { t: ['Révision de systèmes de reporting financier', 'Review of financial reporting systems'] },
              { t: ['Externalisation intégrale de la fonction de reporting financier', 'Full outsourcing of the financial reporting function'] },
              { t: ['Externalisation de tâches relevant de la fonction de reporting financier', 'Outsourcing of tasks relating to the financial reporting function'] },
              { t: ['Formation des dirigeants et employés', 'Training of managers and employees'] },
            ],
          },
        ],
      },
      {
        key: 'juridique-fiscale',
        s: ['juridique-fiscale', 'legal-tax'],
        t: ['Juridique et Fiscale', 'Legal and Tax'],
        i: [
          "EXAUCE accompagne toute organisation opérant dans l'espace UEMOA dans sa quête de conformité et d'optimisation en matière légale et réglementaire.",
          'EXAUCE supports any organization operating in the WAEMU area in its quest for compliance and optimization in legal and regulatory matters.',
        ],
        c: [
          {
            key: 'secretariat-juridique',
            s: ['secretariat-juridique', 'legal-secretariat'],
            t: ['Secrétariat Juridique', 'Legal Secretariat'],
            i: [
              'EXAUCE accompagne les organisations dans la satisfaction de leurs besoins de conformité légale et réglementaire.',
              'EXAUCE supports organizations in meeting their legal and regulatory compliance needs.',
            ],
            c: [
              { t: ['Externalisation intégrale de la fonction juridique', 'Full outsourcing of the legal function'] },
              { t: ['Externalisation de tâches relevant de la fonction juridique', 'Outsourcing of tasks relating to the legal function'] },
              { t: ["Examen de l'état de conformité aux actes uniformes de l'OHADA", 'Examination of the compliance level with OHADA uniform acts'] },
              { t: ["Mise en conformité avec les dispositions de l'OHADA", 'Bringing into compliance with OHADA provisions'] },
              { t: ['Formation des dirigeants et employés', 'Training of managers and employees'] },
            ],
          },
          {
            key: 'conformite-fiscale',
            s: ['conformite-fiscale', 'tax-compliance'],
            t: ['Conformité Fiscale', 'Tax Compliance'],
            i: [
              'EXAUCE accompagne aussi les organisations dans la satisfaction de leurs besoins de conformité fiscale.',
              'EXAUCE also supports organizations in meeting their tax compliance needs.',
            ],
            c: [
              { t: ['Externalisation intégrale de la fonction fiscale', 'Full outsourcing of the tax function'] },
              { t: ['Externalisation de tâches relevant de la fonction fiscale', 'Outsourcing of tasks relating to the tax function'] },
              { t: ['Formation des dirigeants et employés', 'Training of managers and employees'] },
            ],
          },
          {
            key: 'optimisation-fiscale',
            s: ['optimisation-fiscale', 'tax-optimization'],
            t: ['Optimisation Fiscale', 'Tax Optimization'],
            i: [
              "EXAUCE accompagne également les organisations dans la satisfaction de leurs objectifs d'optimisation fiscale.",
              'EXAUCE also supports organizations in meeting their tax optimization objectives.',
            ],
            c: [
              { t: ["Examen de l'état d'optimisation fiscale", 'Examination of the tax optimization level'] },
              { t: ["Identification et exploitation des niches d'optimisation fiscale", 'Identification and exploitation of tax optimization niches'] },
              { t: ['Formation des dirigeants et employés', 'Training of managers and employees'] },
            ],
          },
        ],
      },
      {
        key: 'gestion-rh',
        s: ['gestion-ressources-humaines', 'human-resources-management'],
        t: ['Gestion des Ressources Humaines', 'Human Resources Management'],
        i: [
          "EXAUCE accompagne tout type d'organisation implantée dans l'espace UEMOA à la maîtrise de sa fonction clé de gestion des ressources humaines.",
          'EXAUCE supports all kinds of organizations established in the UEMOA area in mastering their key function of human resources management.',
        ],
        c: [
          {
            key: 'secretariat-social',
            s: ['secretariat-social', 'social-secretariat'],
            t: ['Secrétariat Social', 'Social Secretariat'],
            i: [
              'EXAUCE accompagne les organisations dans la satisfaction de leurs besoins de conformité aux réglementations sociales en vigueur.',
              'EXAUCE supports organizations in meeting their compliance needs with current social regulations.',
            ],
            c: [
              { t: ['Interface avec les organismes sociaux', 'Interface with social organizations'] },
              { t: ["Examen de l'état de conformité à la réglementation sociale", 'Examination of the compliance level with social regulations'] },
              { t: ['Mise en conformité avec la réglementation sociale', 'Bringing into compliance with social regulations'] },
              { t: ['Formation des dirigeants et employés', 'Training of managers and employees'] },
            ],
          },
          {
            key: 'grh',
            s: ['grh', 'hr-management'],
            t: ['Gestion des Ressources Humaines', 'Human Resources Management'],
            i: [
              'EXAUCE accompagne aussi les organisations dans la maîtrise de leur fonction de gestion des ressources humaines.',
              'EXAUCE also supports organizations in mastering their human resources management function.',
            ],
            c: [
              { t: ['Externalisation de tâches relevant de la fonction de gestion des ressources humaines', 'Outsourcing of tasks relating to the human resources management function'] },
              { t: ['Formation des dirigeants et employés', 'Training of managers and employees'] },
            ],
          },
          {
            key: 'traitement-paye',
            s: ['traitement-de-la-paye', 'payroll-processing'],
            t: ['Traitement de la Paye', 'Payroll Processing'],
            i: [
              'EXAUCE accompagne également les organisations dans leur obligation de traitement de la paye, en conformité avec la réglementation en la matière.',
              'EXAUCE also supports organizations in their obligation to process payroll, in compliance with the regulations in this area.',
            ],
            c: [
              { t: ['Externalisation intégrale de la fonction de gestionnaire de paye', 'Full outsourcing of the payroll manager function'] },
              { t: ['Externalisation de tâches relevant de la fonction de traitement de la paye', 'Outsourcing of tasks relating to the payroll processing function'] },
              { t: ['Formation des dirigeants et employés', 'Training of managers and employees'] },
            ],
          },
        ],
      },
    ],
  },
  {
    key: 'audit-externe',
    s: ['audit-externe', 'external-audit'],
    t: ['Audit externe', 'External Audit'],
    i: [
      "Nos services d'audit externe consistent en la prise en main des besoins de certitude des clients, aboutissant à l'émission d'une opinion motivée, positive ou négative, sur un aspect de sa gestion, selon un périmètre défini par les textes législatifs ou réglementaires ou par le client lui-même.",
      "Our external audit services consist of handling clients' needs for certainty, leading to the issuance of a reasoned opinion, positive or negative, on an aspect of their management, according to a scope defined by legal or regulatory standards or by the clients themselves.",
    ],
    c: [
      {
        key: 'audit-legal',
        s: ['audit-legal', 'legal-audit'],
        t: ['Audit Légal', 'Legal Audit'],
        i: [
          'EXAUCE réalise, au sein de tout type d’organisation, des interventions d’audit requises par les textes législatifs ou réglementaires.',
          'EXAUCE carries out, within all kinds of organizations, audit interventions required by legal or regulatory texts.',
        ],
      },
      {
        key: 'audit-contractuel',
        s: ['audit-contractuel', 'contractual-audit'],
        t: ['Audit Contractuel', 'Contractual Audit'],
        i: [
          'EXAUCE réalise, au sein de tout type d’organisation, des interventions d’audit requises par les propriétaires ou dirigeants.',
          'EXAUCE carries out, within all kinds of organizations, audit interventions required by owners or managers.',
        ],
      },
      {
        key: 'examen-limite',
        s: ['examen-limite', 'limited-review'],
        t: ['Examen Limité', 'Limited Review'],
        i: [
          'EXAUCE réalise, au sein de tout type d’organisation, des revues ou examens portant sur des aspects spécifiques de la gestion, requis par les propriétaires ou dirigeants.',
          'EXAUCE carries out, within any kind of organization, reviews or examinations relating to specific aspects of management, required by owners or managers.',
        ],
      },
    ],
  },
];

let sequence = 0;

function nextId(): string {
  sequence += 1;
  return `aeec0000-0000-4000-8000-${String(sequence).padStart(12, '0')}`;
}

function slugify(value: string): string {
  return value
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

function normalize(value: string): string {
  return value.replace(/\s+/g, ' ').trim();
}

function buildSeedNode(seed: SeedNode, depth: number): AdminTreeNode {
  const translations: Record<ContentLang, NodeTranslation> = {
    fr: { title: seed.t[0], slug: seed.s ? seed.s[0] : slugify(seed.t[0]) },
    en: { title: seed.t[1], slug: seed.s ? seed.s[1] : slugify(seed.t[1]) },
  };
  return {
    id: nextId(),
    node_type: TYPE_BY_DEPTH[depth],
    parent_id: null, // recâblé après construction
    position: 0, // renormalisé après construction
    is_active: true,
    is_fallback: false,
    source_key: seed.key ?? null,
    slug: translations.fr.slug,
    title: translations.fr.title,
    tagline: seed.g ? seed.g[0] : null,
    intro: seed.i ? seed.i[0] : null,
    translations,
    children: (seed.c ?? []).map((child) => buildSeedNode(child, depth + 1)),
  };
}

function wire(parent: AdminTreeNode): void {
  parent.children.forEach((child, index) => {
    child.parent_id = parent.id;
    child.position = index + 1;
    wire(child);
  });
}

function initialTree(): AdminTreeNode[] {
  const families = SEED.map((seed) => buildSeedNode(seed, 0));
  families.forEach((family) => wire(family));
  return families;
}

let families: AdminTreeNode[] = initialTree();

function flatten(nodes: AdminTreeNode[]): AdminTreeNode[] {
  return nodes.flatMap((node) => [node, ...flatten(node.children)]);
}

export function listTreeNodes(): AdminTreeNode[] {
  // Nœuds vivants : les archivés ne comptent que sous `include_archived`.
  return flatten(families).filter((node) => node.status !== 'archived');
}

export function findTreeNode(id: string): AdminTreeNode | undefined {
  // Recherche large : la restauration et les gardes voient aussi les archivés.
  return flatten(families).find((node) => node.id === id);
}

/** Liste plate des frères d'un nœud : le tableau réel, dont l'ordre stocké
 * est toujours l'ordre des positions (renormalisé après chaque mutation). */
function siblingsOf(node: AdminTreeNode): AdminTreeNode[] {
  const list = node.parent_id ? findTreeNode(node.parent_id)?.children : families;
  return list ?? [];
}

/** Renormalise les positions d'une fratrie (1..n) après mutation. */
function renumber(siblings: AdminTreeNode[]): void {
  siblings
    .slice()
    .sort((a, b) => a.position - b.position)
    .forEach((node, index) => {
      node.position = index + 1;
    });
}

/** Copie de l'arbre sans les nœuds archivés (vue par défaut). */
function liveTree(nodes: AdminTreeNode[]): AdminTreeNode[] {
  return nodes
    .filter((node) => node.status !== 'archived')
    .map((node) => ({ ...node, children: liveTree(node.children) }));
}

export function treeListPayload(
  lang: ContentLang = 'fr',
  includeArchived = false,
): AdminTreePayload {
  // Le mock renvoie toujours les deux langues (équivalent all_langs=true).
  return { lang, default_lang: 'fr', families: includeArchived ? families : liveTree(families) };
}

function normalizeTranslations(
  input: Partial<Record<ContentLang, NodeTranslationWrite>> | undefined,
): Record<ContentLang, NodeTranslation> | null {
  const result: Record<ContentLang, NodeTranslation> = { fr: { title: '', slug: '' }, en: { title: '', slug: '' } };
  for (const lang of LANGS) {
    const raw = input?.[lang];
    const title = normalize(raw?.title ?? '');
    result[lang] = { title, slug: normalize(raw?.slug ?? '') || slugify(title) };
  }
  // Titre français obligatoire (langue de référence du contenu).
  if (!result.fr.title) return null;
  return result;
}

export function createTreeNode(input: NodeUpsert): TreeMutation {
  const type = input.node_type;
  if (!(type in PARENT_TYPE)) return { ok: false, code: 'invalid', field: 'node_type' };
  const expectedParent = PARENT_TYPE[type];
  if (expectedParent === null) {
    if (input.parent_id) return { ok: false, code: 'invalid', field: 'parent_id' };
  } else {
    const parent = input.parent_id ? findTreeNode(input.parent_id) : undefined;
    if (!parent || parent.node_type !== expectedParent) {
      return { ok: false, code: 'invalid', field: 'parent_id' };
    }
  }
  const translations = normalizeTranslations(input.translations);
  if (!translations) return { ok: false, code: 'invalid', field: 'translations' };

  const siblings = expectedParent === null ? families : (findTreeNode(input.parent_id!)?.children ?? []);
  const position = Math.min(Math.max(input.position ?? siblings.length + 1, 1), siblings.length + 1);

  const node: AdminTreeNode = {
    id: nextId(),
    node_type: type,
    parent_id: input.parent_id ?? null,
    position,
    is_active: input.is_active ?? true,
    is_fallback: false,
    source_key: null,
    slug: translations.fr.slug,
    title: translations.fr.title,
    tagline: null,
    intro: null,
    translations,
    children: [],
  };
  siblings.splice(position - 1, 0, node);
  renumber(siblings);
  return { ok: true, value: node };
}

export function updateTreeNode(id: string, input: NodePatchWrite): TreeMutation {
  const node = findTreeNode(id);
  if (!node) return { ok: false, code: 'not_found' };
  if (input.is_active !== undefined) node.is_active = Boolean(input.is_active);
  if (input.position !== undefined) {
    if (!Number.isInteger(input.position) || input.position < 1) {
      return { ok: false, code: 'invalid', field: 'position' };
    }
    const siblings = siblingsOf(node);
    const from = siblings.findIndex((entry) => entry.id === id);
    const to = Math.min(Math.max(input.position, 1), siblings.length) - 1;
    siblings.splice(from, 1);
    siblings.splice(to, 0, node);
    renumber(siblings);
  }
  return { ok: true, value: node };
}

export function moveTreeNode(id: string, input: NodeMoveWrite): TreeMutation {
  const node = findTreeNode(id);
  if (!node) return { ok: false, code: 'not_found' };

  if (input.new_parent_id === null) {
    // Seules les familles peuvent être à la racine.
    if (node.node_type !== 'family') return { ok: false, code: 'invalid', field: 'new_parent_id' };
  } else {
    const parent = findTreeNode(input.new_parent_id);
    if (!parent || parent.node_type !== PARENT_TYPE[node.node_type]) {
      return { ok: false, code: 'invalid', field: 'new_parent_id' };
    }
    if (flatten([node]).some((entry) => entry.id === parent.id)) {
      return { ok: false, code: 'invalid', field: 'new_parent_id' };
    }
  }

  const oldSiblings = siblingsOf(node);
  oldSiblings.splice(oldSiblings.findIndex((entry) => entry.id === id), 1);
  renumber(oldSiblings);

  const newSiblings = input.new_parent_id
    ? (findTreeNode(input.new_parent_id)?.children ?? [])
    : families;
  const position = Math.min(Math.max(input.position ?? newSiblings.length + 1, 1), newSiblings.length + 1);
  node.parent_id = input.new_parent_id ?? null;
  newSiblings.splice(position - 1, 0, node);
  renumber(newSiblings);
  return { ok: true, value: node };
}

export function putNodeTranslation(
  id: string,
  lang: ContentLang,
  input: NodeTranslationWrite,
): TreeMutation {
  const node = findTreeNode(id);
  if (!node) return { ok: false, code: 'not_found' };
  if (!node.translations) node.translations = { fr: { title: node.title, slug: node.slug }, en: { title: '', slug: '' } };
  const current = node.translations[lang];
  const title = normalize(input.title ?? current.title);
  if (!title) return { ok: false, code: 'invalid', field: 'title' };
  const slug = normalize(input.slug ?? '') || slugify(title);
  node.translations[lang] = { title, slug };
  // Le miroir canonique du nœud suit le français (langue de référence).
  if (lang === 'fr') {
    node.title = title;
    node.slug = slug;
  }
  // Une traduction complète lève le repli sur la langue par défaut.
  node.is_fallback = !node.translations.fr.title || !node.translations.en.title;
  return { ok: true, value: node };
}

export function resetTree(): void {
  sequence = 0;
  families = initialTree();
}

/**
 * Suppression logique (contrat du 2026-12-01) : refusée avec des enfants sans
 * `cascade`, ou si c'est le dernier nœud actif de son niveau. Un brouillon se
 * supprime librement ; une famille ou un domaine publié exige un admin.
 */
export function deleteTreeNode(
  id: string,
  options: { cascade: boolean; admin: boolean },
): TreeMutation {
  const node = findTreeNode(id);
  if (!node) return { ok: false, code: 'not_found' };
  if (node.status === 'archived') return { ok: false, code: 'not_found' };
  if (node.children.length > 0) {
    if (!options.cascade) return { ok: false, code: 'conflict' };
    if (!options.admin) return { ok: false, code: 'not_allowed' };
  }
  if (node.is_active) {
    const sameLevel = listTreeNodes().filter(
      (entry) => entry.id !== id && entry.node_type === node.node_type && entry.is_active,
    );
    if (sameLevel.length === 0) return { ok: false, code: 'last_node' };
    if ((node.node_type === 'family' || node.node_type === 'domain') && !options.admin) {
      return { ok: false, code: 'not_allowed' };
    }
  }
  // Suppression logique : le nœud et sa descendance restent dans l'arbre,
  // masqués par défaut et restaurables dans leur statut d'avant.
  const archive = (item: AdminTreeNode) => {
    item.archived_from_status = item.is_active ? 'published' : 'draft';
    item.status = 'archived';
    item.is_active = false;
    item.children.forEach(archive);
  };
  archive(node);
  return { ok: true, value: node };
}

/**
 * Restauration (`POST /admin/tree/{id}/restore`) : remet le statut d'avant
 * suppression, descendance comprise ; refusée si le parent est encore archivé
 * et, pour une famille ou un domaine, hors administrateur.
 */
export function restoreTreeNode(id: string, options: { admin: boolean }): TreeMutation {
  const node = findTreeNode(id);
  if (!node) return { ok: false, code: 'not_found' };
  if (node.status !== 'archived') return { ok: false, code: 'conflict' };
  if ((node.node_type === 'family' || node.node_type === 'domain') && !options.admin) {
    return { ok: false, code: 'not_allowed' };
  }
  const parent = node.parent_id ? findTreeNode(node.parent_id) : undefined;
  if (parent && parent.status === 'archived') return { ok: false, code: 'conflict' };

  const restore = (item: AdminTreeNode) => {
    if (item.status !== 'archived') return;
    item.status = item.archived_from_status ?? 'draft';
    item.is_active = item.status === 'published';
    item.archived_from_status = null;
    item.children.forEach(restore);
  };
  restore(node);
  return { ok: true, value: node };
}

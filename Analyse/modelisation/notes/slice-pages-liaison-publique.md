# Slice pages : liaison publique avant / après

Date : 2026-11-28. Périmètre : branche `slice/pages`. Aucune donnée modifiée.

## Ce qui est branché

Le Frontend ne consomme encore qu'**un seul** appel de contenu éditorial :
`GET /api/v1/pages/{key}` dans `HomePage.tsx` (fonction `fetchPage`). Il lit le
titre et la révision ; les sections restent rendues depuis les locales.

Toutes les autres pages publiques (services, interventions, secteurs,
publications, à propos, contact, espace client, mentions légales, partenaires)
lisent encore `i18n` et `Frontend/src/data/content.data.ts`. En cas d'échec
réseau ou HTTP, `fetchPage` renvoie `null` et l'accueil bascule en silence sur
les locales : aucun écran d'erreur n'est ajouté.

Le Backend expose déjà les routes correspondantes (`GET /pages/{key}`,
`GET /partners`, `GET /settings/public`) ; c'est le Frontend qui n'est pas
encore branché, hors accueil.

## Tableau par page

| Page (clé API) | Élément | Avant (source publique) | Après (source API) | État |
|---|---|---|---|---|
| `home` | Titre de page | `meta.homeTitle` (i18n) | `PageDetail.titles[lang]` | Branché (repli locales) |
| `home` | 10 blocs (hero, trust_bar, about_preview, domains_grid, audit_grid, interventions_grid, sectors_grid, stats, publications_grid, cta) | `home.*` (i18n) + `content.data.ts` | `PageDetail.sections[].data[lang]` | Non branché |
| `services` | Titre, nav, intro | `nav.services`, `services.indexText` | `title`, `nav_label`, `intro` | Non branché |
| `services` | 4 blocs (page_header non rendu, domains_grid, audit_grid, modes) | `services.*` | `sections[].data[lang]` | Non branché |
| `interventions` | Titre, intro, comparatif | `interventions.introText`, composants | `title`, `intro`, `sections[].data[lang]` | Non branché |
| `sectors` | Titre, intro | `services.indexText` | `title`, `intro` | Non branché |
| `publications` | Titre, intro, grille | `publications.introText` | `title`, `intro`, sections | Non branché |
| `about` | Titre, intro | `home.aboutText` | `title`, `intro` | Non branché |
| `about` | 4 blocs (what_we_do, founder_card, steps, values_grid) | `about.*` | `sections[].data[lang]` | Non branché |
| `contact` | Titre, intro | `contact.introText` | `title`, `intro` | Non branché |
| `contact` | 2 blocs (contact_form, offices_grid) | `contact.*` | `sections[].data[lang]` | Non branché |
| `client_area` | Titre, intro | `clientArea.subtitle` | `title`, `intro` | Non branché |
| `partners` | Titre, bandeau et grille | `partners.*` (route `/fr/partenaires` existe) | `GET /partners` | Non branché (Backend prêt) |
| `legal_notice` | Corps légal | `legal.bodyMentions` | `sections[].data[lang].body` | Non branché |
| `not_found` | Titre, SEO | locales | `title`, `seo_*` | Non branché |
| Toutes | `nav_label` | `nav.*` | `PageDetail.nav_label` | Non branché |
| Toutes | `seo_title`, `seo_description` | `Page.tsx`, composants | `PageDetail.seo_*` | Non branché |

La correspondance champ par champ reste `Backoffice/docs/field-to-site-map.md` ;
ce tableau la résume au niveau page/élément.

## Écarts constatés

1. **Sections non consommées.** L'accueil lit le titre et la révision, pas
   `sections[]`. Modifier un champ de bloc puis publier ne change donc pas
   encore le rendu public ; seul un champ `Page.title` publié est visible.
2. **Partenaires.** `field-to-site-map.md` indique qu'aucune route publique
   n'existe ; `Frontend/src/App.tsx` expose désormais `/fr/partenaires` et
   `/fr/partners` via `PartnersPage`. La page lit toujours les locales.
3. **Nav et SEO.** Aucune page ne lit `nav_label`, `seo_title` ou
   `seo_description` depuis l'API ; la couverture publique de
   `Backoffice/docs/editorial-gaps.md` (0/82) n'est donc plus exacte pour
   `home` (titre branché) mais reste vraie pour les blocs.
4. **Brouillons publics.** `page_detail` renvoie les données de toutes les
   langues, y compris `draft` ; le repli de langue s'appuie sur le statut pour
   le titre, pas pour `sections[].data`. À trancher avant d'exposer le rendu
   des sections au public.

## Tests

- Backend : `test_edit_publish_then_visible_on_public_page` (modifier un champ
  `cta`, soumettre, approuver, publier, relire `GET /pages/{key}`).
- Frontend : `home-page.spec.tsx` couvre l'appel API, le repli sur réseau
  indisponible et sur réponse HTTP en erreur.

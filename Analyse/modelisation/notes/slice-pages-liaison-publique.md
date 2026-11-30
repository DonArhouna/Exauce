# Slice pages : liaison publique avant / après

Date : 2026-11-28. Périmètre : branche `slice/pages`. Aucune donnée poussée ;
la base locale de développement a servi à l'aller-retour décrit plus bas.

## Ce qui est branché

Le Frontend consomme `GET /api/v1/pages/{key}` sur **l'accueil**
(`HomePage.tsx` → `fetchPage`, indexé par `services/api/pageSections.ts`). Le
titre, le SEO et les dix blocs de l'accueil viennent de l'API quand elle répond.

Les cinq référentiels structurés sont également lus sur l'API, avec repli
sur `Frontend/src/data/content.data.ts` : secteurs (`GET /sectors`),
interventions (`GET /intervention-types`), bureaux (`GET /offices`), équipe
(`GET /team`) et partenaires (`GET /partners`). Pour les référentiels localisés,
les deux langues sont demandées en parallèle afin de conserver un objet FR/EN
identique aux mocks.

Les autres textes de ces pages (titres, intros, comparatif, CTA) lisent encore
`i18n`. En cas d'échec réseau ou HTTP, chaque `fetch*` renvoie `null` et le
composant conserve sa valeur de repli : aucun écran d'erreur n'est ajouté.
Champ par champ, chaque composant de section retombe de la même façon sur sa
clé `home.*` dès que la valeur publiée est absente.

Le Backend expose les routes correspondantes (`GET /pages/{key}`,
`GET /sectors`, `GET /intervention-types`, `GET /offices`, `GET /team`,
`GET /partners`, `GET /settings/public`) ; les pages services, publications,
à propos, espace client et mentions légales restent à brancher.

## Tableau par page

| Page (clé API) | Élément | Avant (source publique) | Après (source API) | État |
|---|---|---|---|---|
| `home` | Titre de page | `meta.homeTitle` (i18n) | `PageDetail.titles[lang]`, puis `title`, puis `seo_title[lang]` | Branché (repli locales) |
| `home` | 10 blocs (hero, trust_bar, about_preview, domains_grid, audit_grid, interventions_grid, sectors_grid, stats, publications_grid, cta) | `home.*` (i18n) + `content.data.ts` | `PageDetail.sections[].data[lang]` | Branché (repli locales, champ par champ) |
| `services` | Titre, nav, intro | `nav.services`, `services.indexText` | `title`, `nav_label`, `intro` | Non branché |
| `services` | 4 blocs (page_header non rendu, domains_grid, audit_grid, modes) | `services.*` | `sections[].data[lang]` | Non branché |
| `interventions` | Titre, intro, comparatif | `interventions.introText`, composants | `title`, `intro`, `sections[].data[lang]` | Non branché (hors volets) |
| `interventions` | Volets récurrentes / ponctuelles | `INTERVENTIONS` (`content.data.ts`) | `GET /intervention-types` | Branché (repli `INTERVENTIONS`) |
| `sectors` | Titre, intro | `services.indexText` | `title`, `intro` | Non branché (hors univers) |
| `sectors` | 3 univers + 9 sous-catégories | `SECTORS` (`content.data.ts`) | `GET /sectors` | Branché (repli `SECTORS`) |
| `publications` | Titre, intro, grille | `publications.introText` | `title`, `intro`, sections | Non branché |
| `about` | Titre, intro | `home.aboutText` | `title`, `intro` | Non branché |
| `about` | 4 blocs (what_we_do, founder_card, steps, values_grid) | `about.*` | `sections[].data[lang]` | Non branché |
| `contact` | Titre, intro | `contact.introText` | `title`, `intro` | Non branché |
| `contact` | 2 blocs (contact_form, offices_grid) | `contact.*` | `sections[].data[lang]` | Non branché |
| `client_area` | Titre, intro | `clientArea.subtitle` | `title`, `intro` | Non branché |
| `partners` | Titre, bandeau et grille | `partners.*` (route `/fr/partenaires`) | `GET /partners` | Branché (repli `PARTNERS_MOCK`) |
| `contact` | Implantations | `OFFICES` (`content.data.ts`) | `GET /offices` | Branché (repli `OFFICES`) |
| `about` | Carte fondateur (nom, rôle) | `home.founder`, `home.founderRole` | `GET /team` | Branché (repli `TEAM_MOCK`) |
| `legal_notice` | Corps légal | `legal.bodyMentions` | `sections[].data[lang].body` | Non branché |
| `not_found` | Titre, SEO | locales | `title`, `seo_*` | Non branché |
| Toutes | `nav_label` | `nav.*` | `PageDetail.nav_label` | Non branché |
| Toutes | `seo_title`, `seo_description` | `Page.tsx`, composants | `PageDetail.seo_*` | Branché sur l'accueil pour le titre ; `seo_description` non consommé |

La correspondance champ par champ reste `Backoffice/docs/field-to-site-map.md` ;
ce tableau la résume au niveau page/élément.

## Aller-retour vérifié de bout en bout

Pile réelle : Postgres natif + FastAPI `127.0.0.1:8000` (`EXAUCE_ENV=dev`) +
Vite Frontend `5173` + Vite Backoffice `5174` en mode `http`.

1. `demo-editor` ouvre `/pages/…` (page `home`), bloc `hero`, onglet FR, change
   « Ligne de marque 1 » en `EXAUCE NUMERIQUE`, clique **Enregistrer le bloc** :
   `PUT /admin/sections/{id}/content/fr` → 200, révision 0 → 1, statut du bloc
   FR → `draft`.
2. **Défaut trouvé et corrigé** : la page restait `published`, or la machine à
   états ne part que de `draft` (`draft → in_review → approved → published →
   unpublished`). Un contenu modifié sur une page en ligne ne pouvait donc plus
   jamais être republié et l'écran n'offrait aucune action. `admin_pages.py`
   repasse désormais la page en `draft` à la première modification (bloc, page,
   SEO) ; test : `test_editing_a_published_page_reopens_the_workflow`.
3. Après la correction, le même parcours : révision 2, statut « Brouillon »,
   bouton **Soumettre à relecture** → révision 3, statut « En relecture ».
4. Approbation et publication par le compte fondateur (rôles `pages:review` et
   `pages:publish`, anti-auto-validation) : `approve` révision 3 → 4,
   `publish` révision 4 → 5, statut `published`, traductions de la page et des
   blocs repassées en `published`.
5. `GET /pages/home?lang=fr` renvoie `sections[hero].data.fr.brand_line1 =
   "EXAUCE NUMERIQUE"`, statut `published`, révision 5.
6. `http://localhost:5173/` affiche dans le `h1` « **EXAUCE NUMERIQUE** Audit &
   Conseils » ; le titre du document reste « EXAUCE Audit & Conseils SAS —
   Expertise comptable, audit et conseil à Dakar » (le `seo_title` publié de la
   page, non le titre local).

### Deuxième passage : accueil EN et services EN (API réelle, 2026-11-28)

Même parcours, cette fois en anglais et sur deux pages, contre l'API réelle :
le fondateur édite et publie, `demo-reviewer` approuve (l'auto-approbation est
refusée : `AUTO_APPROVAL_FORBIDDEN`).

| Page | Section / champ | Vérifications |
| --- | --- | --- |
| `home` | `hero.brand_line1` | brouillon invisible au public → publier → `GET /pages/home?lang=en` sert le marqueur → restaurer et republier |
| `services` | `modes.title` | idem sur `GET /pages/services?lang=en` |

Après l'essai, la base de dev a été remise à l'état du seed : hero FR
`EXAUCE`, toutes les pages en révision 1, comptes sans mot de passe, sessions,
tentatives et audit purgés. Le premier passage FR ci-dessus est l'historique de
la mise au point, pas l'état courant.

## Écarts constatés

1. **Fenêtre entre édition et republication — résolue le 2026-11-28.**
   `entity_translations.published_data` fige la dernière version publiée
   (copiée de `data` à la publication). Le public ne lit que cette colonne :
   une édition en brouillon ne change plus le site, et une langue déjà publiée
   n'est jamais remplacée par une autre. Le repli sur la langue par défaut ne
   sert que si la langue demandée n'a **jamais** été publiée. Migration
   `published_data_translations` (reprise des lignes déjà publiées) ; test
   `test_public_serves_last_published_until_republish`.
2. **SEO — branché le 2026-11-28.** `Page` accepte `pageKey` : `seo_title`
   alimente `<title>` et `og:title`, `seo_description` alimente
   `meta[name=description]` et `og:description`, sur les dix pages publiques
   adossées à `GET /pages/{key}` ; les locales restent le repli. **Limite
   assumée** : les balises sont posées côté client, un robot sans JavaScript
   ne les voit pas — le prérendu relève du pipeline de publication.
3. **Partenaires — branchés le 2026-11-29.** `Frontend/src/App.tsx` expose
   `/fr/partenaires` et `/fr/partners` via `PartnersPage` ; la page lit
   `GET /partners`, qui masque les traductions non publiées, et retombe sur
   `PARTNERS_MOCK` si l'API est injoignable.
4. **Nav.** Aucune page ne lit `nav_label` depuis l'API ; la couverture
   publique de `Backoffice/docs/editorial-gaps.md` (0/82) reste à réactualiser.
5. **Forme des listes — résolue le 2026-11-28.** Le seed produit des **listes
   d'objets** (`items: [{key: onecca, text: …}]`), conformes au schéma du
   catalogue ; la migration `section_list_items` a converti les lignes
   existantes (brouillon et version publiée séparément). Le lecteur public
   accepte encore l'ancienne forme objet pour une réponse non migrée. Garde-fou :
   `test_db_section_list_fields_are_lists` (tout champ `array` du schéma).
6. **Badge de provenance — réglé le 2026-11-28.** Le badge « Contenu
   éditorial depuis l'API · révision N · statut » est rendu uniquement si
   `import.meta.env.DEV` : il disparaît du bundle de production.

## Tests

- Backend : `test_edit_publish_then_visible_on_public_page` (modifier un champ
  `cta`, soumettre, approuver, publier, relire `GET /pages/{key}`),
  `test_editing_a_published_page_reopens_the_workflow` (page déjà publiée),
  `test_public_serves_last_published_until_republish` (publier → éditer →
  relire → republier) et
  `test_edited_language_serves_its_last_published_version` (pas de bascule de
  langue).
- Seed : une page semée repart en `revision=1` (le seed est l'état de
  référence) ; `test_rerun_restores_modified_rows` vérifie que la réexécution
  réaligne contenu, position et révision, sans aucun autre changement.
- Frontend : `home-page.spec.tsx` couvre la lecture des sections, le repli sur
  réseau indisponible, le repli sur réponse HTTP en erreur et le titre SEO.
- Frontend : `public-referentials-api.spec.tsx` rejoue les réponses réelles des
  quatre référentiels hors partenaires (fixture `fixtures/public-referentials.json`) et vérifie
  l'égalité avec `content.data.ts` : mêmes textes, même ordre, mêmes
  sous-catégories ; le rendu des secteurs porte les numéros `01`/`02`/`03` et
  `1.1` à `3.4` dans l'ordre.

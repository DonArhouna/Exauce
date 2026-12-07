# Écarts entre le mock et le contrat / le seed

Ce fichier liste les points où le mock du Backoffice s'écarte volontairement de
`Analyse/modelisation/docs/openapi.yaml` ou du seed du Backend. Chaque écart est
soit un manque de contrat à combler, soit une décision du propriétaire que le
Backend n'a pas encore intégrée.

Dernière mise à jour : contenu réel du site chargé dans le mock (étape 2).

## 1. Contrat OpenAPI — manques à combler

| # | Manque | Ce que fait le mock | À ajouter au contrat |
|---|---|---|---|
| 1 | Aucun endpoint de catalogue des types de section | `GET /admin/section-types` renvoie `{ items: SectionTypeDef[] }` (code, libellé i18n, usage, `editable`, champs) | `GET /admin/section-types` exposant `config_schema` et `translation_schema` de `section_types` |
| 2 | Le Backend n'implémente pas encore les écritures de contenu par langue | le client Backoffice utilise `PUT /admin/sections/{id}/content/{lang}` avec `{ revision, data }`, conformément au contrat ; la réponse garde la structure bilingue | implémenter la route contractuelle avant les tests HTTP de bout en bout |
| 3 | Aucun contrôle de concurrence | chaque page porte `revision` ; toute mutation l'envoie et le serveur répond `409 CONFLICT` si elle a changé | `revision` (ou `ETag`/`If-Match`) sur `PageDetail` et les mutations |
| 4 | Workflow éditorial en routes distinctes | ~~`POST /admin/pages/{id}/workflow`~~ : **supprimé**, l'écran appelle `submit-review`, `approve`, `reject` et `publish` avec `{ revision, comment? }` | livré dans `slice/pages` |
| 5 | Statuts de page non énumérés | `draft`, `in_review`, `approved`, `published`, `archived` | enum `status` sur `PageSummary`/`PageDetail` + machine à états documentée |
| 6 | `PageDetail.title` est un `Localized` unique | la page porte `title` **et** `slugs` sous forme `{ fr, en }`, plus `section_count` | variante bilingue (ou paramètre `lang`) pour éditer FR et EN côte à côte |
| 7 | `POST /admin/pages/{id}/sections` ne renvoie que la section | le mock renvoie `{ page, section }` pour garder `revision` et l'ordre à jour | réponse `Section` + `revision` de page, ou relecture explicite |

**État `slice/pages` (2026-11-28)** : les sept points sont couverts par le
contrat — `GET /admin/section-types`, `revision` sur `PageDetail` et toute
mutation, enum `status` + workflow en quatre routes, `titles`/`slugs` par
langue, réponse `SectionMutationResult`. La couche
`src/services/api/endpoints/pages.ts` mappe donc la forme du contrat
(`titles` → `title`, `slugs` → `slug`, `translation_schema` → champs
d'édition, suppression en `204` + relecture) et accepte encore la forme du
mock, qui n'est plus un écart de contrat mais un repli de développement
hors ligne.

## 2. Rôles et permissions — écarts avec le seed

- **`admin`** : décision du propriétaire (doc 03 §1) — `pages`, `tree`,
  `publications`, `users`, `offices`, `team`, `settings`, `seo`, `audit`,
  **plus `media` et `leads`**. Le seed (`Backend/app/seed/payload.py`,
  `ROLE_PERMISSIONS`) ne donne à `admin` que `pages:publish`,
  `publications:publish` et huit modules, **sans `media` ni `leads`**. Le mock
  suit la décision, pas le seed. À transmettre au Backend.
- **`editor` et `media`** : décision du propriétaire (2026-12-07) — **`admin`
  est le seul téléverseur** ; `editor` n'a **aucun écran de téléversement** et
  la route d'envoi contrôle le rôle `admin`. La **matrice n'est pas modifiée**
  (le seed garde `media:view|create|edit` pour `editor`, suppression réservée à
  `admin`) ; le contrôle de rôle prime sur l'appel direct.
- **`viewer`** : le seed ne donne aucune permission. Le compte de démo
  `lecteur@exauceac.com` du mock conserve `pages:view` et `publications:view`
  (nécessaire aux tests du tableau de bord et de l'écran Pages). Écart connu.
- **Comptes de démo ajoutés au mock** : `admin@exauceac.com` (rôle `admin`) et
  `redacteur-fr@exauceac.com` (permissions `pages:view|edit|delete` limitées à
  `fr`, pour vérifier le RBAC par langue). Le seed active ses comptes par
  invitation, sans mot de passe.

## 3. Catalogue de types de section

Le catalogue est **local** (`src/services/api/mock/sectionTypes.ts`) et
**aligné sur le seed** : 23 codes, dont **21 éditables** (les 21 blocs rendus
par le site, `partners_marquee` et `partners_grid` compris — titre,
introduction et note depuis la page Partenaires). Seuls `page_header`
(en-tête porté par la page) et `coming_soon` (bloc non rendu) restent en
lecture seule, avec un message explicite. Dès que le contrat exposera le
catalogue, ce module sera remplacé par l'appel réseau et les formulaires
suivront les schémas serveur sans code par type.

## 4. Alignement sur le seed (conforme)

Source : `Backend/app/seed/payload.py` et `Backend/app/seed/data/section_types.json`.

- 10 pages : `home`, `services`, `interventions`, `sectors`, `publications`,
  `about`, `contact`, `legal_notice`, `client_area`, `not_found`.
- 7 pages en navigation (`nav_position` 0 à 6).
- 29 blocs : accueil 10, services 5, interventions 2, à propos 5, publications 1,
  contact 2, espace client 1, mentions 3 ; `sectors` et `not_found` sans bloc.
- `legal_notice` en `draft` avec `banners_pending: true`.
- 21 types de sections.

## 5. Écran « Demandes de contact »

Le mock couvre les cinq endpoints du contrat (`GET /admin/leads`,
`GET /admin/leads/{id}`, `PATCH .../status`, `POST .../notes`,
`GET /admin/leads/export.csv`) mais avec des écarts à combler :

| # | Écart | Ce que fait le mock | Proposition de contrat |
|---|---|---|---|
| 1 | La liste renvoie `LeadDetail[]` et ne filtre que par `status` | résumés (`AdminLeadSummary`), filtres `search`, `from`, `to`, et compteurs `counts` par statut | schéma `LeadSummary` pour `items`, paramètres de recherche et de période, `counts` |
| 2 | Aucun verrou optimiste sur le statut | `LeadStatusUpdate` porte `revision` ; une valeur périmée renvoie `409 CONFLICT` | `revision` dans `LeadStatusUpdate` (comme les pages) |
| 3 | Corps de la note nommé `note` | le mock attend `body` | aligner le nom (`note` ou `body`) |
| 4 | `200`/`201` sans corps | les deux mutations renvoient la demande mise à jour (`AdminLeadDetail`) | renvoyer la demande, pour éviter un second appel |
| 5 | Aucune règle sur les demandes anonymisées | toute écriture sur un statut `anonymized` renvoie `409 CONFLICT` | documenter le refus (statut terminal) |
| 6 | Export sans paramètres | l'export CSV reprend les filtres de la liste | accepter les mêmes paramètres que `GET /admin/leads` |

Ces écarts n'empêchent pas la démonstration : le mock est l'autorité locale et
l'écran n'appelle que ces cinq routes.

## 6. Écran « Bureaux » — couvert par le Backend (2026-11-29)

Les quatre écarts sont levés et l'écran fonctionne en mode `http` :

- le contrat porte `AdminOffice` (avec `position` et `translations.{fr,en}.{name,city,address_lines}`) et `OfficeUpsert.translations` (FR requis, EN repli sur FR) ;
- `GET /admin/offices` renvoie un **tableau** trié par `position` — le mock et l'écran ne l'enveloppent plus dans `{ items }` ;
- un seul siège : en désigner un le retire des autres ; supprimer le siège renvoie `400 HEADQUARTERS_PROTECTED` ;
- un code déjà pris renvoie `409 CONFLICT`.

Ces contenus n'ont pas de workflow : une écriture est publiée immédiatement (`data` et `published_data`), et le public ne lit que la version publiée. Vérifié en HTTP réel : création, modification et suppression visibles côté public FR/EN (`tmp/e2e_offices.py`).

## 7. Contenu des pages (étape 2)

Le contenu du mock n'est plus inventé : il reprend celui du site public
(`editorial_i18n.json`, `content_data.json`, locales `partners.*`). Il vit dans
`src/services/api/mock/pagesSeed.ts` (11 pages, 27 blocs après migration des cinq `page_header` dans le panneau Page). Le seed Backend conserve encore 32 blocs : les cinq `page_header` y sont toujours présents.

| # | Écart | Ce que fait le mock | Proposition de contrat |
|---|---|---|---|
| 1 | Mutation des champs Page et SEO | contrat étendu en 3a.1 : `PageDetail` expose `nav_label`, `intro`, `seo_title`, `seo_description` par langue ; `PUT /admin/pages/{id}/content/{lang}` et `/seo/{lang}` définissent les droits correspondants | endpoints à implémenter côté Backend avant le mode HTTP |
| 2 | Le seed Backend contient encore cinq `page_header` (32 blocs contre 27 dans le mock) | les textes ont été migrés dans Page ; les 5 blocs et leur type de catalogue sont retirés du mock après le test exact de non-perte. `coming_soon` reste un gabarit des pages techniques, pas un bloc | aligner le seed Backend avant le mode HTTP ; conserver les gabarits |
| 3 | `hero` déclare `primary_cta`/`secondary_cta` | champs retirés : le site lit `common.*` | retirer du type, éditer les CTA dans Paramètres |
| 4 | Les grilles déclarent une introduction | seuls `kicker` + `title` (et `text` pour `audit_grid`) | aligner `section_types.json` |
| 5 | Pas de page Partenaires | 11ᵉ page + 4 blocs + 8 partenaires de démonstration | ajouter page, types et entité `partner` |
| 6 | `stats` expose `value` | `value` est un décompte calculé (7/3/3/2), à passer en lecture seule | marquer `readOnly` au catalogue |
| 7 | Un seul bureau publié | siège de Dakar, adresse en texte d'attente, e-mail et téléphones du site | aucune règle nouvelle |

Les champs manquants au doc 15 et les changements Backend sont listés dans
`docs/editorial-gaps.md`.

## 8. Source de vérité publique

Les routes et sections du Frontend lisent actuellement `Frontend/src/i18n/locales`, `Frontend/src/data/content.data.ts` et des constantes de composants ; elles n'appellent pas les endpoints d'administration. Les mutations de l'API peuvent être testées en mode mock ou HTTP, mais une relecture du Backoffice ne prouve donc pas encore que le site public affiche l'écriture. Le branchement Frontend aux données publiées du Backend est un prérequis de validation bout en bout ; le Frontend et le Backend restent hors du périmètre modifiable de ce worktree.

Le contrat définit `PUT /admin/sections/{id}/content/{lang}` et `PUT /admin/pages/{id}/content/{lang}` ainsi que l'écriture SEO par langue. Le Backend doit livrer ces routes avant que les tests HTTP d'aller-retour puissent réussir.

## 9. Coordonnées du CTA public

Le composant `Frontend/src/components/sections/ContactCtaSection.tsx` lit le
titre, le texte et le libellé secondaire dans les locales `home.*`, puis
l’e-mail et les deux téléphones dans `ORGANIZATION` (`content.data.ts`). Le
catalogue de sections ne déclare pour `cta` que `title`, `text` et
`secondary_label` : il ne déclare aucun champ de coordonnées. Le contrat public
décrit bien `PublicSettings.email`, `phone_fixed` et `phone_mobile`, et
`/admin/settings/contact` accepte un groupe de paramètres générique, mais ne
spécifie pas le schéma de ces clés.

Les coordonnées ne sont donc pas ajoutées au bloc `cta` dans le mock : cela
créerait un second propriétaire à côté de `settings.contact` et du modèle
`PublicSettings`. Point d’arrêt 3b : confirmer que leur propriétaire Backoffice
est le groupe Paramètres `contact` (avec schéma contractuel explicite) ou faire
évoluer le contrat du type `cta`. Le Frontend et le Backend ne sont pas modifiés.

## 10. Référentiels éditoriaux (partenaires, équipe, secteurs, interventions)

**Corrigé le 2026-11-29** : les écrans annoncés ici n'existaient pas. Ils sont
désormais livrés en mode réel (contrat `openapi.yaml` étendu, types
régénérés) et le mock ne sert plus qu'au développement hors ligne
(`src/services/api/mock/editorial.ts`).

Écrans livrés, tous branchés dans `src/app/router.tsx` :

| Écran | Route | Permissions |
|---|---|---|
| Équipe | `/equipe` | `team:view/create/edit/delete` |
| Partenaires | `/partenaires` | `pages:view/create/edit/delete` + workflow (`edit`/`review`/`publish`) |
| Secteurs | `/secteurs` | idem + `approved` réservé à `pages:publish` |
| Types d'intervention | `/interventions` | idem, liste fermée (ni création ni suppression) |

Écarts de contrat antérieurs, maintenant résolus :

| # | Écart | Résolution |
|---|---|---|
| 1 | `TeamMemberUpsert` ne portait pas `full_name`, `role`, `bio` | `TeamMemberWrite.translations.{fr,en}` dans le contrat ; fondateur unique, suppression protégée (`409 FOUNDER_PROTECTED`) |
| 2 | `SectorUpsert`/PATCH ne portaient pas les titres ni l'intro | `SectorWrite.translations.{fr,en}.{title,intro}` |
| 3 | `PATCH /admin/intervention-types/{id}` n'acceptait que `sort_order` | accepte aussi `translations.{fr,en}.{title,intro,signature}` |
| 4 | `Partner.logo_media_id` à lier à la médiathèque | média **gelé** : champ conservé, non éditable (pas de sélecteur en v1) |
| 5 | `kind` d'un secteur figé après création | documenté et appliqué : `kind`/`parent_id` figés à l'édition |
| 6 | Seeds : 8 partenaires, 3 secteurs / 9 sous-catégories, fondateur `Assane KANE`, 2 types d'intervention | alignés entre le seed Backend et `Frontend/src/data/content.data.ts` |

Workflow : partenaires, secteurs et types d'intervention suivent le module
`pages` (editor écrit, reviewer approuve, admin publie) ; seuls les bureaux et
l'équipe, réservés à l'admin, publient immédiatement (cf.
`Analyse/modelisation/notes/modules-sans-workflow.md`).

Le mode mock reproduit ces règles (statuts, refus de publication pour
`editor`, `approved` réservé à `pages:publish`, fondateur protégé) mais reste
une **illustration** : seule l'API réelle fait foi (RBAC, audit, révisions).

## 11. Publications

Écran livré en mode mock (liste + éditeur avec galerie d'images et vidéos
externes, selon `PublicationCreate`/`PublicationMedia` du contrat) :

| # | Écart | Ce que fait le mock | Proposition de contrat |
|---|---|---|---|
| 1 | Le contrat n'a ni `PATCH` ni `DELETE /admin/publications/{id}` | le mock fournit les deux (`publications:edit` / `publications:delete`) pour rendre l'écran complet | ajouter les opérations de mise à jour et de suppression à la PR de contrat |
| 2 | `PublicationCreate` porte une `lang` unique, `title`/`body` mono-langue | le mock expose `translations.{fr,en}.{title,excerpt,body}` + `slug` par langue ; `lang` et `body` simples restent acceptés | bilinguisme des publications (à l'image de `Partner.translations`) |
| 3 | `PublicationSummary`/`Detail` n'exposent pas `status` | les 6 publications de démonstration sont toutes « brouillon » côté site ; le statut n'est pas rendu à l'écran | exposer un enum `status` aligné sur les pages |
| 4 | `PublicationMedia` de la réponse est sans `url` | le mock résout `url`/`mime` depuis la médiathèque pour l'aperçu | documenter `url` (ou l'embed) sur `PublicationMedia` de `GET /admin/publications/{id}/media` |
| 5 | `POSITION_CONFLICT` uniquement documenté | le mock le renvoie réellement sur un doublon de `position` (`409`) ; réordonnement en deux passes | rien à ajouter, à implémenter côté Backend |
| 6 | Seeds : 6 publications de démonstration (1 sans média, 1 image, 5 images, 1 vidéo YT, mixte, 12 médias) | alignés sur `Frontend/src/data/content.data.ts` (`PUBLICATIONS_MOCK`) | reprendre le même jeu dans le seed Backend |
| 7 | `VideoField` saisit une transcription | le champ n'existe pas sur `PublicationMedia` ; non persisté pour l'instant | ajouter `transcription` si le cabinet la souhaite |

Médiathèque (§ suppression) : `DELETE /admin/media/{id}` renvoie `409 CONFLICT`
avec la liste des contenus référencés (contrat conforme). `GET /admin/media/{id}`
expose désormais `usage_count`/`usages` au format contractuel.

## 12. Arbre des services (écran `/services`)

Écran livré en mode mock (arbre 4 niveaux famille → domaine → groupe →
prestation, activation, réordre, renommage bilingue, création d'enfants) :

| # | Écart | Ce que fait le mock | Proposition de contrat |
|---|---|---|---|
| 1 | ~~Pas de `DELETE` dans le contrat~~ — résolu le 2026-12-01 | le mock et l'écran suppriment en logique (`archived`), refusent avec enfants sans cascade admin, et restaurent par `POST /admin/tree/{id}/restore` | rien à ajouter : contrat, backend et écran alignés |
| 2 | Le contrat nomme les enfants différemment selon le niveau (`domains`, `groups`, `services`) | le mock renvoie un champ uniforme `children` sur chaque nœud | uniformiser le nom du champ enfants (ou documenter le mapping) |
| 3 | Le contrat ne renvoie qu'une langue (paramètre `lang`) | le mock renvoie toujours les deux langues (équivalent `all_langs=true`) | exposer `all_langs` ou renvoyer bilingue par défaut |
| 4 | Pas de `source_key`/`position`/`is_active` sur `NodeUpsert` | le mock porte les trois champs ; `source_key` (clé d'ancrage public du seed) n'est jamais modifiable à l'écran | ajouter les trois champs en lecture/écriture sauf `source_key` (lecture seule) |
| 5 | Les positions en conflit ne sont pas spécifiées | le mock **renormalise** les positions 1..n des frères après chaque mutation : jamais de `409` sur l'arbre | adopter la renormalisation (simple pour l'écran) ou documenter le `409` |
| 6 | Permissions de l'arbre non listées dans `x-permission` | le mock applique `tree:view` (GET), `tree:create` (POST), `tree:edit` (PATCH + translation PUT), `tree:move` (move) — actions `tree.create/update/move/translation` au journal | aligner `x-permission` sur cette matrice |
| 7 | Le contrat ne dit pas comment un nœud archivé redevient visible | le mock conserve les nœuds en `archived` et les renvoie sous `include_archived=true`, imbriqués sous leur parent | garder `include_archived` (paramètre documenté) plutôt qu'une liste séparée |
| 7 | `/admin/content/{type}/{id}/publish` non implémenté | le mock ne publie pas par nœud (pas de statut de publication dans l'arbre) | statuer : publication par langue nécessaire dès la v1 ? |
| 8 | Le seed du site (`Frontend/src/data/content.data.ts` `SERVICES`) est la référence | le mock sème exactement cette structure (2 familles, 7+3 domaines, groupes et prestations bilingues) ; le compte `editeur@exauceac.com` (mot de passe `exauce-editeur-2026`) a `tree:view` → écran en lecture seule | reprendre le même seed Backend |

Le renvoi de langue `PUT /admin/content/node/{id}/translation/{lang}` reste
bilingue à l'écran : la modale de renommage porte FR et EN côte à côte et
enregistre les deux langues via deux appels PUT consécutifs.

## 13. Menu utilisateur, comptes, rôles, versions, publication, image OG (lot 7)

Lot « backoffice complet à 99 % » : écrans et écritures ajoutés au mock avant le
branchement backend. Chaque point est une PR de contrat à porter.

| # | Écart / décision | Ce que fait le mock | À ajouter au contrat |
|---|---|---|---|
| 1 | Menu utilisateur du navbar | « Mon profil » (popup lecture seule : e-mail, statut, rôles, langue, MFA), « Paramètres » (nom d'affichage + langue + mot de passe avec confirmation), « Déconnexion » | endpoints repris de l'existant : `GET /admin/auth/session`, `PATCH /admin/users/me`, `POST /admin/auth/password-change` |
| 2 | `PATCH /admin/users/me` en auto-édition | un compte peut modifier son `display_name`/`default_lang` **sans** `users:edit` ; les champs privilégiés (`role_codes`, `is_active`) restent soumis au garde `users:edit` ; audit `user.profile_update` sur l'auto-édition | autoriser l'auto-édition limitée sur `PATCH /admin/users/me` (ou créer la route dédiée) |
| 3 | CRUD utilisateurs | `POST /admin/users`, `PATCH /admin/users/{id}` (e-mail figé, `is_active` éditable sauf sur soi), invitation émise si `password` omis | vérifier `x-permission` et l'interdit d'auto-désactivation |
| 4 | CRUD rôles | registre **mutable** (`roles.ts`) : `POST/PATCH/DELETE /admin/roles(/id)`, code `^[a-z][a-z0-9_]{1,40}$` non modifiable, `super_admin` protégé, `409 ROLE_IN_USE` si attribué ; les comptes reçoivent `permissionsForRoles()` recalculé | ouvrir les rôles en écriture (le seed actuel est en lecture seule) et reprendre la matrice module × action |
| 5 | Versions des pages | `GET /admin/content/pages/{id}/versions` (`pages:view`) + `POST .../versions/{versionId}/restore` (`pages:edit`) ; chaque mutation de page crée une version (kind `initial`/`content`/`seo`/`sections`/`workflow`/`restore`), la restauration exige la `revision` courante (`409 CONFLICT` sinon) et crée une version `restore` | ajouter ces deux routes au contrat et l'historique par page dans le Backend |
| 6 | Écran Publication (`/publication`) | `GET/POST /admin/publication-jobs` + `GET .../current` + flux SSE `publication-status` simulé (queued → building ~2,4 s → success) ; site « à jour » / « modifications en attente » | implémenter les jobs de publication et le flux `GET /admin/publication-status` (event `publication.job`) |
| 7 | `og_image` (paramètres SEO) | champ sélecteur de fichier : médiathèque (`listMedia({kind:'image'})`) → URL stockée en setting string (data-URI de démo ; réel `https://…` en production) | documenter le setting `settings.seo.og_image` et sa consommation sur le site public |
| 8 | Image OG + compteur leads | le nom du champ passe de « Image OG (URL) » à « Image OG » ; la page Demandes gagne un en-tête avec compteurs par statut (même source que les filtres) | rien à ajouter (présentation) |

## 14. Socle back-office — implémentation backend (tranche 1)

Endpoints livrés : `GET/PUT /admin/settings(/group_key)`, `GET/POST /admin/users`,
`GET/PATCH /admin/users/{id}`, `POST /admin/users/{id}/deactivate`,
`POST /admin/users/{id}/mfa/reset`, `GET /admin/roles`, `GET /admin/permissions`,
`GET /admin/audit`, `GET /admin/notifications` + `POST .../{id}/read`,
`GET /admin/search` (stub), `GET /admin/reports/dashboard`.

| # | Écart / décision | Implémentation backend | Suite |
|---|---|---|---|
| 1 | Création des notifications | câblée en tranche 2 : chaque `POST /contact` crée une ligne `lead_new` par compte actif portant `leads:view` | — |
| 2 | Tableau de bord — groupe `publication` | absent : dépend de `publication_jobs` (statut du site, job courant) | tranche jobs de publication + SSE |
| 3 | Tableau de bord — groupe `content` | absent : `unpublished_changes_count` dépend du dernier job `success` | même tranche que le point 2 |
| 4 | Complétude i18n (`i18n.completeness_pct`) | calcul v1 : `published / (entités distinctes × langues actives)` depuis `entity_translations` ; les entités sans aucune ligne de traduction ne sont pas comptées | affiner quand la matrice entité × langue sera complète |
| 5 | `POST /admin/users` — 201 | réponse `AdminUser` + champ **additif** `invitation_sent` (le contrat ne décrit pas le corps 201) | ajouter `invitation_sent` au contrat si le SPA s'en sert |
| 6 | `PUT /admin/settings/{group_key}` | enregistrement **partiel** : les clés absentes du corps sont conservées ; les scalaires sont stockés dans le wrapper JSONB `{"value": X}` (convention `public_settings`) | documenter la sémantique partielle dans le contrat |
| 7 | Groupes de paramètres non semés | `seo`, `retention`, `features` restent dans l'enum du contrat mais absents du seed → `404 CONTENT_NOT_FOUND` ; `contact` n'est semé que pour `lead_alert_recipients` (tranche 2) | compléter le seed (doc 15) pour les autres clés |
| 8 | Auto-désactivation | `POST /admin/users/{id}/deactivate` sur son propre compte → `409 CONFLICT` (cf. §13-3) | repris tel quel au contrat |
| 9 | CRUD rôles | lecture seule en v1 (cf. §13-4) : `GET /admin/roles` + `GET /admin/permissions` | ouvrir l'écriture quand le contrat le fera |
| 10 | Test de contrat Schemathesis | `schemathesis` 4.x a changé l'API des hooks ; le module est ignoré localement en attendant le portage (dérive de dépendance, sans lien avec cette tranche) | porter `tests/test_contract_schemathesis.py` sur l'API 4.x |

## 15. Leads, export et alertes — décisions et écarts de contrat (2026-11-20, complété 2026-11-22)

Décisions du propriétaire pour la tranche 2. Aucune modification silencieuse :
ce qui suit est repris dans la PR de contrat unique.

### 15.1 Décisions actées

| # | Sujet | Décision |
|---|---|---|
| 1 | Notification in-app `lead_new` | tout compte **actif** portant `leads:view` (dérivé du RBAC, jamais des codes de rôle) |
| 2 | E-mail d'alerte | sujet « Nouvelle demande de contact » + lien `ADMIN_BASE_URL`, **aucune donnée personnelle** (nom, message, téléphone exclus) |
| 3 | Destinataires | `contact.lead_alert_recipients` = comptes actifs ayant `leads:view` ; adresse externe refusée (`422`) ; un destinataire invalide est **ignoré à l'envoi** avec un journal, **non retiré de la liste** (l'écran Paramètres l'affiche) ; si aucun n'est valide → repli sur les `admin` actifs ; liste vide → `crm` actifs, repli `admin` actifs |
| 4 | Échec d'envoi | jamais bloquant : ligne `outbox_emails` conservée, `status`/`retry_count`/`last_error` à jour, `POST /contact` répond `202` |
| 5 | Retry | 5 tentatives (1/5/15/60/240 min) puis `abandoned` + alerte aux `admin`/`super_admin` actifs |
| 6 | Dispatcher | idempotent : `FOR UPDATE SKIP LOCKED`, `pending → sent` dans la transaction de l'envoi (aucun double envoi) |
| 7 | Anonymisées | exclues du CSV ; l'interface affiche « N demandes anonymisées non incluses » |
| 8 | `include_message` | jamais actif par défaut ; `true` exige MFA active et laisse une trace d'audit (`lead.export`) |
| 9 | Société / secteur | **aucune colonne `leads.company`/`sector`, aucune migration** : le formulaire réel ne collecte pas ces champs (minimisation). Un besoin cabinet sera un chantier distinct (formulaire, contrat, Backend, Frontend) |
| 10 | Numérotation | tranche 2 **sans migration** ; une seule tête Alembic (garde `tests/test_alembic_heads.py`) ; la future migration média se rebase sur la dernière révision |
| 11 | Médias (hors tranche) | **jamais de fichier en base** : `storage_key` relatif + métadonnées seulement ; garde `tests/test_schema_no_blobs.py` ; leads v1 sans pièce jointe |

### 15.2 Porté au contrat (2026-11-24)

Porté au contrat puis dans les types régénérés : points 1 à 7. Le point 8
reste une décision maintenue (ni société ni secteur au contrat).

| # | Écart | Correction portée |
|---|---|---|
| 1 | `GET /admin/leads/export.csv` n'a **aucun paramètre** | `include_message` (booléen, défaut `false`) |
| 2 | Aucune réponse `MFA_REQUIRED` déclarée | `403` + `Problem` `code=MFA_REQUIRED`, `errors[].code ∈ {MFA_ENROLLMENT_REQUIRED, MFA_VERIFICATION_REQUIRED}` ; vérification = reconnexion (pas de nouvelle route) |
| 3 | Colonnes du CSV non documentées | **en-têtes fixes, non traduits** : `Référence, Créée le, Statut, Nom, E-mail, Téléphone, Sujet, Langue` ; `Message` en 9e colonne **uniquement** si `include_message=true` ; **ni société ni secteur** ; dates au format **ISO 8601 UTC** (`2099-02-01T00:00:01+00:00`) |
| 4 | `Content-Type` | `text/csv; charset=utf-8` (BOM UTF-8) |
| 5 | Comptage des anonymisées | en-tête de réponse `X-Anonymized-Excluded` (ajouté aux en-têtes exposés CORS) |
| 6 | `contact.lead_alert_recipients` | documenter la clé (groupe `contact`) ; elle est semée hors doc 15 par le Backend (`{"value": []}`) |
| 7 | `LeadDetail.assigned_to` est `type: string` pour un UUID | préciser `format: uuid` (nullable) |
| 8 | Société / secteur | **ne pas ajouter** `company`/`sector` au contrat : champs non collectés ; chantier distinct si le cabinet les demande |

### 15.3 Mock Backoffice à aligner

- CSV par défaut : `Référence, Créée le, Statut, Nom, E-mail, Téléphone, Sujet, Langue` ; **retirer « Message »** du défaut (uniquement derrière `include_message=true`) et **retirer « Société » / « Secteur »**.
- Lead : `company`/`sector` ne sont pas collectés par le formulaire réel → les masquer (ou afficher « — ») jusqu'au chantier distinct.
- Paramètres : afficher `contact.lead_alert_recipients` ; les adresses invalides restent visibles (ignorées à l'envoi).

### 15.4 Livraison backend (tranche 2)

Endpoints : `GET /admin/leads`, `GET /admin/leads/{id}`, `PATCH .../status`,
`POST .../notes`, `GET /admin/leads/export.csv`. Sans migration. Audit :
`lead.status_update`, `lead.note_add`, `lead.anonymize`, `lead.export`.
Notifications `lead_new` créées à la soumission ; dispatcher d'outbox in-process
(désactivable par `EXAUCE_OUTBOX_DISPATCH_ENABLED`).

### 15.5 Contrat public — langue inconnue et `/partners` (2026-11-23)

- `422` (`Problem`) déclaré sur les **12 endpoints publics qui acceptent
  `lang`** (`services-tree`, `familles/{slug}`, `domains/{slug}`, `sectors`,
  `intervention-types`, `offices`, `team`, `publications`,
  `publications/{slug}`, `pages/{key}`, `partners`, `search`), **sans énumérer
  les langues** : `UNKNOWN_LANG` reste la réponse d'une langue inconnue ou
  inactive.
- `/partners` : `404` `CONTENT_NOT_FOUND` déclaré (endpoint non câblé côté
  Backend en v1) ; le `200` décrit la cible.
- `tests/test_contract_schemathesis.py` accepte `422` dans le contrôle positif
  parce qu'il est désormais documenté : la génération n'est pas restreinte et
  aucune langue n'est énumérée.

### 15.6 Catalogue de sections - mock en retard sur le seed (2026-11-25)

Le seed Backend décrit désormais les 23 types avec libellés français, champs
limités à ce que le site rend et schémas JSON (`x-widget`, `x-site-key`).

**Mise à jour `slice/pages` (2026-11-28)** : l'écran lit
`GET /admin/section-types` (contrat) et la couche endpoints transforme
`translation_schema` en champs d'édition (`x-widget` → `text`/`textarea`/`list`,
`required`, `maxLength`, `readOnly` conservé pour `stats.value`). Le catalogue
`mock/sectionTypes.ts` ne sert plus que du mode `mock` ; il sera supprimé avec
la couche mock, jamais aligné à la main. Les libellés passent par
`labelKey = pages.sectionTypes.<code>` avec le libellé français du seed en
repli (`label`).






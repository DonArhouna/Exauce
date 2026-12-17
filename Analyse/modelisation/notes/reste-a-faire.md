# Reste réellement à faire pour boucler le projet

Date : 2026-12-07 ; compteurs et état des écrans mis à jour le 2026-12-16
(lot 0).
Périmètre : dépôt `main`, à jour de `origin/main` (`6243d59` au moment du
relevé ; la CI a été relancée après correction du moyen de paiement GitHub, ses
logs sont attendus). Aucune date n'est proposée : les durées dépendent de
décisions et de contenus qui ne sont pas dans le dépôt.

**Comment lire les taux.** Chaque phase a un critère explicite et un rapport
« critères remplis / critères listés ». Ce n'est ni un pourcentage de temps ni
une impression : un critère est rempli quand un test, une route ou un commit le
prouve. Les preuves sont citées entre parenthèses.

**Compteurs.** Les couvertures contrat/implémentation/client et les champs non
lus viennent exclusivement de `node scripts/content-coverage.mjs` ; les rapports
suivants citent ce script plutôt que de recompter à la main.

## a. Par phase

### 1. Contenu et pages — 10 blocs sur 33 servis par l'API (30 %)

- **Fait.** Les 11 pages publiques existent et sont routées en FR/EN
  (`Frontend/src/lib/routes.ts`, `App.tsx`) ; l'accueil lit ses 10 blocs et son
  SEO depuis `GET /pages/home` (`HomePage.tsx` → `fetchPage`) ; les six
  référentiels structurés sont lus sur l'API avec repli local : services
  (`/services-tree`), secteurs, interventions, bureaux, équipe, partenaires
  (`api.ts`, tests `public-referentials-api.spec.tsx`,
  `public-services-tree.spec.tsx`).
- **Reste.** Sur les 33 blocs semés (`app/seed/payload.py`,
  `SECTION_INSTANCES`), seuls les 10 de l'accueil sont consommés (5 blocs
  `page_header` ne sont pas rendus du tout) : services,
  interventions, secteurs, à propos, contact, mentions légales, espace client
  gardent leurs titres, intros et blocs dans `i18n` / `content.data.ts`.
  `nav_label` n'est lu par aucune page (couverture publique de
  `Backoffice/docs/editorial-gaps.md` : 0/82). La recherche du site
  (`SearchOverlay`) cherche dans les données locales, pas dans `GET /search`.
  L'Espace client est une interface seule (`mockLogin` échoue volontairement).
- **Preuve.** `git log` : `293edda` (aperçu accueil), `04f3161` (publications
  par l'API) ; note `slice-pages-liaison-publique.md` (tableau page par page).

### 2. Publications — 8 critères sur 10

- **Fait.** Liste par l'API en une requête (`GET /publications`, slugs par
  langue), détail par slug toutes langues (`GET /publications/{slug}?lang=all`,
  `related`), filtres catégorie et recherche locales, pagination 6 cartes,
  publication à la une (`featured`, repli sur la plus récente), images de
  démonstration simulées, démonstrations exclues en production (filtre
  `pub-` + test `test_demonstration_publiee_jamais_servie_en_production`).
- **Fait (suite).** `featured` et la catégorie de partenaire sont désormais au
  contrat (`M3.3`), servis par le Backend (unicité de la une par réglage
  unique) ; `GET /partner-categories` expose les catégories représentées ; le
  seed porte 7 publications `pub-*` (6 publiées, 1 brouillon), servies par
  l'API en développement seulement.
- **Reste.** Écran Backoffice `/publications` (3c) toujours « bientôt
  disponible » ; pagination par curseur non utilisée (`limit=100`, `next_cursor`
  ignoré) ; images réelles absentes (médias gelés) ; la redirection 301 vers le
  slug canonique est branchée dans `public_content.py`.
- **Preuve.** Commits `aca67f4`, `04f3161`, `3912a81`, `2ef1e0d` ; tests
  `publications-api.spec.tsx`, `publications-featured.spec.tsx`,
  `home-publications.spec.tsx` (parité avec une réponse figée).

### 3. Médias — 2 critères sur 5 (infrastructure seulement)

- **Fait.** Tables `medias`, `media_variants`, `media_refs` et colonnes FK
  média dans le schéma initial (une seule migration, pas de `0002`) ; routes
  d'administration média présentes au contrat et au Backend ; composants de
  médiathèque sur `wip/backoffice-esquisses`.
- **Reste.** Aucun stockage, aucun téléversement, aucun rendu réel ; la table
  de lien `publication_media` n'existe pas encore. Les images de publication
  viennent de `publications.demo` en développement. La note
  `conception-medias-images-videos.md` est **validée le 2026-12-07** (20 médias
  par publication ; images 5 Mo / 6 000 px ; vidéos **500 Mo / 12 min**, 1080p
  et 8 Mb/s en avertissement ; **`admin` seul téléverse**) : la tranche est
  ouverte, migration 0002 et code restent à faire. Le Backoffice ne peut ni
  ajouter ni remplacer un visuel.
- **Preuve.** `Backend/app/models/media.py`, migration initiale (38 tables) ;
  `git show wip/backoffice-esquisses:Backoffice/src/features/mediatheque/MediathequePage.tsx`.

### 4. Publication et SEO — 6 critères sur 9

- **Fait.** `GET /sitemap.xml` dynamique côté Backend ; `robots.txt` avec renvoi
  au sitemap ; métadonnées par page (`pageKey` → `seo_title`,
  `seo_description`, Open Graph, `BreadcrumbJsonLd`) ; `hreflang` FR/EN par
  paires de slugs ; jobs de publication et statut temps réel côté Backend
  (`publication-jobs`, `publication-status`).
- **Reste.** **Prérendu (Q-107, option A) non implémenté** : le HTML servi est
  une coquille Vite, les balises SEO sont posées côté client, un robot sans
  JavaScript ne les voit pas. Écran Backoffice `/publication` « bientôt
  disponible » (`/redirections` est codé). Le `sitemap.xml` statique de
  `Frontend/public` a été supprimé (`c9312be`) : seule la route dynamique
  `GET /sitemap.xml` subsiste.
- **Preuve.** `docs/17-seo-rendu.md` §5 ; `Backend/app/api/public_sitemap.py` ;
  `lib/seo.ts`.

### 5. Déploiement — 2 critères sur 7

- **Fait.** `Backend/Dockerfile` construit (job CI `docker`) ; CI en six jobs
  (lint/tests backend, frontend, backoffice, sécurité, contrat, docker).
- **Reste.** Aucun environnement servi : pas d'hébergement, pas de domaine ni
  TLS, pas de secrets de production, pas de sauvegarde de base, pas de
  supervision, **CI non constatée verte** : le moyen de paiement GitHub a été
  corrigé le 2026-12-07 et le run relancé, ses logs ne sont pas encore
  parvenus.
- **Preuve.** `.github/workflows/ci.yml` ; `Backend/Dockerfile` ; aucun
  `deploy` dans le dépôt.

### 6. Conformité — 2 critères sur 7

- **Fait.** Bandeau cookies (refus possible, aucun traceur actif) ; les trois
  pages légales existent et portent la mention « à compléter par le cabinet ».
- **Reste.** Consentement non enregistré côté serveur (EF-109) ; mentions,
  politique de confidentialité et cookies encore des modèles ; pas de registre
  de traitement ni de contact DPO ; pas de politique de rétention sur les leads.
- **Preuve.** `LegalPage.tsx`, `i18n` `legal.*` ; doc 02 §J (à valider
  juridiquement).

### 7. Qualité — 6 critères sur 10

- **Fait.** Backend : `ruff format --check`, `ruff check`, `mypy` à 0 erreur,
  **313 tests collectés / 313 passés / 0 sauté** (run du 2026-12-17, base sur
  le port 55470 et MailHog démarrés ; 3 graines `pytest-randomly` — 20261201,
  7, 424242 — à 313 passés chacune). Frontend : eslint, `tsc -b`,
  **125 tests** (23 fichiers), **3 tests Playwright** (`npm run test:e2e`),
  build Vite et garde de bundle. Backoffice : **104 tests** (104/104), aucun
  fichier modifié. Pip-audit vert après retrait de `time-machine`.
- **Reste.** CI non constatée verte ; pas de seuil de couverture appliqué ;
  avertissements Spectral non bloquants ; pas d'audit d'accessibilité
  (RGAA/WCAG) ; vérification visuelle partielle (voir §e).
- **Preuve.** Commits `b3c12d4`, `098bb6e`, `6c63c29`, `c9abaf8` ; logs
  `Backend/test-runs/backend-pytest-last.log` et `history-ui.jsonl`.

### 8. Contenus du cabinet — 0 critère sur 6

- **Reste.** Textes définitifs des pages, coordonnées validées, mentions
  légales, logos et photos réelles, publications réelles, partenaires réels :
  tout le contenu servi aujourd'hui est de démonstration (`sample`, `pub-`,
  « Partenaire Alpha »…). Aucune valeur n'a été inventée pour combler.
- **Preuve.** `content.data.ts` (`ORGANIZATION` = valeurs du document source),
  `publications.demo.ts`, `partners.demo.ts`, notice de la page Partenaires.

## b. Contrat, écrans, pages publiques

### Contrat

**Compteurs — source unique.** `node scripts/content-coverage.mjs` (définitions
dans l'en-tête du script, `--json` pour l'export). Ce script remplace les
relevés manuels des notes antérieures ; tout rapport futur cite ses chiffres.

| Mesure | Valeur |
|---|---|
| Routes du contrat | 103 |
| Opérations du contrat | 124 |
| Opérations implémentées (exposées) | 91 / 124 (73 %) |
| Routes avec un client (Frontend ou Backoffice) | 51 / 103 (50 %) |
| Routes sans client | 52 |
| Opérations implémentées hors contrat | 0 |
| Champs de schéma de premier niveau | 531 |
| Champs non lus par un client | 61 |
| Écrans Backoffice codés (route hors ComingSoon) | 16 / 26 |
| Écrans Backoffice à venir (ComingSoon) | 10 |

- **Écart 98/122 vs 87/123.** 122 et 123 sont le même dénominateur — les
  **opérations** (couples méthode + route) du contrat — avant et après l'ajout
  de `GET /partner-categories` (+1). 98 et 87 ne comptent pas la même chose :
  98 venait d'un relevé manuel des opérations « adossées à quelque chose »
  (déclarées, typées ou appelées par un écran), 87 ne comptait que les
  opérations **exposées par un routeur** (`@router.*`). Les deux séries sont
  donc incomparables et périmées ; le script sépare désormais routes (103),
  opérations (124), opérations exposées (91) et routes avec client (51).
- **Pourquoi 52 routes sans client et non 26 ?** Le script est mécanique : une
  route appelée par un gabarit générique (`/admin/{module}/{id}/{action}`,
  construction dynamique) ne correspond à aucun littéral d'URL et compte comme
  sans client. C'est une borne haute : le relevé manuel de
  `contrat-champs-routes-sans-client.md` (26) sous-estimait les workflows
  paginés/génériques, le script surestime les routes composées à l'exécution.
  Les deux listes restent consultables (`--json`).
- **61 champs** de premier niveau sans homonyme dans les deux `src` (même
  méthode que le script ; liste détaillée : `contrat-champs-routes-sans-client.md`).

### Écrans du Backoffice

| État | Écrans |
|---|---|
| Codés | Tableau de bord, Pages (liste + éditeur), Demandes, Bureaux, Équipe, Partenaires, Secteurs, Interventions, Services, Paramètres, Redirections, Connexion, Mot de passe oublié, Réinitialisation, Activation |
| « Bientôt disponible » (`ComingSoon`) | Publications, Médiathèque, Versions, Publication, Utilisateurs, Rôles, Audit, Profil, Mot de passe, Préférences |
| Esquisse sur `wip/backoffice-esquisses` (non relue, non reprise) | Publications, Médiathèque, Aperçu, Publication en ligne, Audit du site, Versions, profils/permissions |

### Pages publiques

| Page | Source |
|---|---|
| Accueil | API (`/pages/home` : titre, SEO, 10 blocs) |
| Partenaires | API (`/partners`) + démo de développement |
| Publications (liste, détail) | API (`/publications`, `/publications/{slug}`) + démo en développement |
| Services (index, domaine) | API (`/services-tree`) |
| Secteurs, Interventions | API (`/sectors`, `/intervention-types`) |
| Contact | API pour les bureaux (`/offices`) ; formulaires et textes locaux |
| À propos | API partielle (`fetchPage`), textes locaux |
| Mentions légales, Espace client, 404 | Locales (i18n), par conception pour l'instant |

## c. Ce qui reste, par taille

| # | Reste | Taille | Dépendances | Risque | Ce qu'il faut de vous |
|---|---|---|---|---|---|
| 1 | Contenus définitifs (pages, coordonnées, mentions légales) | M | Rédaction cabinet | Élevé : tout le site est en démonstration | Textes validés, informations légales |
| 2 | Écran Backoffice Publications (3c) | M | 7a (routes admin) | Moyen : publier sans visuel réel | — |
| 3 | Médias (stockage, téléversement, rendu) | L | Hébergement/stockage, antivirus, `ffprobe` dans l'image | Élevé : images de démonstration en ligne | Choix d'hébergement, volume de sauvegarde |
| 4 | Prérendu SSG (Q-107) | M | Pipeline de publication + CI | Élevé : SEO sans JS | Confirmer l'option A et l'hébergeur |
| 5 | Déploiement (hébergement, domaine, TLS, sauvegardes, supervision) | M/L | Décisions 2 et 4 | Élevé | Accès, domaine, budget d'hébergement |
| 6 | CI verte sur `main` | S/M | Logs du run poussé | Moyen : 40 commits non vérifiés | Les logs du prochain run |
| 7 | Partenaires réels et catégories au contrat | S/M | Liste réelle des partenaires | Faible (démo assumée) | Noms/logos autorisés, décision contrat |
| 8 | `featured` et `category` au contrat + Backoffice | S | Décision média/publications | Faible | Décision d'ajouter ces champs |
| 9 | Recherche serveur (`/search`) | M | Contenus réels indexés | Moyen | Priorité v1 ou v1.1 |
| 10 | Écrans Utilisateurs/Rôles/Redirections/Audit | M chacun | CI verte, priorités | Moyen | Priorisation |
| 11 | Espace client | L | Authentification client, documents | Élevé | Périmètre v2 (déjà Q-005) |
| 12 | Audit d'accessibilité et visuel complet | S | Pages stabilisées | Faible | Validation des écrans |

## d. Chemin critique vers une première mise en ligne

1. **Contenus et conformité** (textes, coordonnées, mentions) : sans eux, le site
   public ne peut pas être présenté comme celui du cabinet.
2. **Chaîne média** : note **validée le 2026-12-07** ; restent la migration
   0002 et le pipeline (point 3).
3. **Prérendu** : la décision Q-107 est prise, l'implémentation manque ; le
   sitemap dynamique est l'unique source (le statique a été supprimé).
4. **CI verte puis déploiement** : hébergement, domaine, TLS, sauvegardes,
   supervision et secrets.
5. **Recette visuelle et accessibilité** sur l'environnement réel.

Peut attendre une v1.1 : espace client, recherche serveur, écrans Utilisateurs /
Rôles / Redirections / Audit, médiathèque complète si les images simulées sont
assumées, notifications et exports avancés.

## e. Dette connue

- **Tests sautés** : sans base en local, les tests d'intégration sautent et
  leur compte est affiché dans le résumé pytest (`conftest.py`, `skip_or_fail`).
  `EXAUCE_REQUIRE_DB=1` (posé par `scripts/run-tests.ps1` quand db et MailHog
  sont prêts, à poser en CI) les fait échouer au lieu de sauter.
- **CI non constatée verte** : moyen de paiement corrigé le 2026-12-07, run
  relancé, logs attendus. Spectral et les types générés sont désormais
  rejouables localement (`node scripts/contract-guard.mjs`).
- **Avertissements Spectral** : `operation-description` sur les routes
  d'administration et composants non utilisés, non bloquants (doc 11 / note CI).
- **Vérifications visuelles** : captures à 360 px (FR) et 1280 px (FR/EN) des
  deux pages ; **768 et 1920 px non capturés**, et les animations de révélation
  ont été forcées à leur état final pour la capture. Non vérifié : Safari,
  contraste, clavier.
- **Comptes de démonstration** : `demo-admin`, `demo-editor`, `demo-reviewer`,
  `demo-crm`, `demo-viewer` sont semés **sans mot de passe**
  (`password_hash: None`) : il faut passer par l'invitation/activation. Aucun
  identifiant n'est donc utile pour les pages publiques, qui n'en demandent pas.
- **Mot de passe de développement** : le seed ne pose aucun secret ; la CI
  utilise un mot de passe PostgreSQL jetable et un `EXAUCE_SECRET_KEY` de test
  explicitement non réutilisable.
- **Données de démonstration** : 6 publications dans `publications.demo.ts`,
  7 dans le seed Backend (`pub-1..7`, dont 1 brouillon), servies par l'API en
  développement. La page affiche 6 cartes : avec `PAGE_SIZE = 6`, six publiées
  tiennent sur **une** page — la pagination n'est donc pas visible dans ce jeu,
  contrairement à l'objectif de l'étape 4 (écart signalé, page size non
  modifiée sans décision).
- **WIP non repris** : `wip/backoffice-esquisses` (écrans média/publication),
  `wip/backend-rate-limit`, `slice/frontend-deps`, `backup/*`.
- **Contrat aligné sur le design** : `featured` (publication) et `category`
  (partenaire) sont déclarés depuis `M3.3` ; les clients les lisaient déjà.
- **Captures** : la page Publications a été capturée à 1280 px (FR et EN) et
  une capture pleine page FR montre la grille et les couvertures graphiques.
  **768 et 1920 px ne sont pas vérifiés visuellement** : le panneau de préview
  impose un canvas fixe (la mise en page reste à 1280, `preview_resize` ne
  change que la colonne visible). La pagination n'a pas pu être cliquée : elle
  n'apparaît pas (6 publiées pour 6 cartes par page, voir ci-dessus).
- **Défaut visuel corrigé** : `text-display-*` était supprimé par
  `tailwind-merge` (titres à 16 px sur tout le site) — corrigé dans `345bb0c`,
  à revoir sur les pages non parcourues.
- **Nav FR** : « À propos de nous » passe sur trois lignes à 1280 px (en-tête
  existant, non modifié ici).

## f. Écarts entre la documentation d'analyse et le code

| Doc | Ce qu'elle affirme | État réel |
|---|---|---|
| 02 §A (EF-102) | le détail d'un domaine renvoie `prev`/`next` | le site calcule la navigation localement (`ALL_DOMAINS`, `domainNeighbors`) ; la route de détail n'est pas consommée |
| 02 §A (EF-105) | slug demandé dans la « mauvaise » langue → **301** vers le slug canonique | le détail résout le slug dans toutes les langues et répond 200 |
| 02 §A (EF-106) | aucune coordonnée en dur dans le frontend | `content.data.ts` porte encore `ORGANIZATION` ; `/settings/public` n'est pas lu |
| 02 §B | recherche plein texte indexée par langue via `/search` | recherche locale dans les données du bundle ; `/search` sans client |
| 02 §J / EF-109 | consentement horodaté enregistré côté serveur | bandeau local, aucune persistance serveur |
| 06 | modèle de données complet (médias, catégories) et « les 29 blocs » | tables présentes, mais 33 blocs semés ; `featured` et `category` vivent en JSON (réglage / traductions), pas en colonnes ; médias non servis |
| 08 §2 | pagination par curseur, `fields` sparse, tri `-published_at` | liste publique bornée à `limit=100` ; `next_cursor` ignoré ; pas de `fields` côté clients |
| 10 §3 | écrans Publications, Médiathèque, Redirections, Publication, Utilisateurs, Rôles, Audit | Redirections est codé ; Publications, Médiathèque, Publication, Utilisateurs, Rôles, Audit restent « bientôt disponible » ; esquisses non reprises |
| 13 §5 | 6 catégories / **3 publications** importées, sitemap **29** URL | **7** publications de démonstration au seed (6 publiées, 1 brouillon) et 6 dans la démo frontend ; sitemap statique supprimé (`c9312be`), seule la route dynamique subsiste |
| 15 / 16 | contenu intégralement éditable, `nav_label` servi | 10 blocs sur 33 lus par le site ; `nav_label` lu par aucune page ; 0/82 sur la couverture publique |
| 17 §5 | prérendu au build retenu (Q-107) | non implémenté : SPA Vite, SEO posé côté client (note `prerendu-ssg.md`) |
| 02 §A (EF-105) / 06 | ancienne URL d'un contenu renommé → 301 | la table `redirects` est lue par `public_content.py` : 301 vers le chemin canonique |
| 10 §2 | matrice RBAC (admin = `pages: publish`, reviewer = `review`) | conforme au code ; l'écran Pages n'explique pas le 403 d'approbation à un admin |

## g. Intégration des trois applications (2026-12-07)

- **Pile locale.** `compose.yaml` à la racine : PostgreSQL, MailHog, `migrate`
  (Alembic + seed), API, Frontend et Backoffice ; une commande
  `docker compose up --build`, ports 8000 / 5173 / 5174 / 8025 documentés dans
  `README.md`. `Backend/Dockerfile` copie désormais `alembic.ini` et `alembic/`
  pour le service de migration. **Non exécutée** : le moteur Docker du poste
  était arrêté au moment du relevé.
- **Configuration retenue.** CORS explicite côté API (`allow_credentials`,
  jamais de joker), aucun proxy de développement : les deux interfaces vivent
  sur des origines distinctes en développement comme en production. Cookies
  testés dans les deux configurations (`test_integration_config.py`) :
  host-only sur localhost, `Domain=.exauceac.com` + `Secure` en production ;
  refus 403 sans `X-CSRF-Token` déjà couvert par `test_csrf.py`.
- **Parcours de bout en bout.** `Backend/scripts/e2e_integration.py` contre
  l'API réelle et PostgreSQL : **35 étapes prouvées, 1 écart, 0 échec**
  (invitation, activation, MFA, codes de secours, édition FR/EN, relecture,
  approbation, publication, brouillon invisible, contact, alerte sans donnée
  personnelle, export CSV, refus RBAC, refus CSRF). Écart : 301 absent (ci-dessus).
  Non vérifiés : rendu navigateur du Frontend, IHM MailHog, pile Docker.
- **Garde du contrat.** `scripts/contract-guard.mjs` : régénère les deux clients
  dans un dossier temporaire et exige, pour chaque opération, une route exposée
  ou `x-status: a-venir` (33 opérations marquées, liste nominative dans
  `operations-a-venir.md`). 124 opérations, 91 servies.
- **Détail des écarts.** `integration-ecarts.md` (cause, gravité, correction).
  Deux écarts de configuration corrigés : lien d'invitation vers le Backoffice
  (5174) et `EXAUCE_ADMIN_BASE_URL` par défaut.

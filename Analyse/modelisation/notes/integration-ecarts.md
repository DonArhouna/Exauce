# Écarts d'intégration — Backend, Backoffice, Frontend

Date : 2026-12-07. Constat établi en connectant la pile locale (`compose.yaml`)
et en rejouant `Backend/scripts/e2e_integration.py` contre l'API réelle et
PostgreSQL. Chaque écart indique sa **cause**, sa **gravité** et la
**correction proposée** ; seuls les écarts de configuration ont été corrigés
dans cette tranche (marqués « corrigé »).

## Synthèse

| # | Écart | Gravité | État |
|---|---|---|---|
| 1 | L'ancienne URL d'un domaine renommé répond 404, pas 301 | Moyenne (SEO, liens) | ouvert |
| 2 | `GET /admin/redirects` absent : les redirections sont écrites mais invisibles | Moyenne | corrigé (`6c537fd`) |
| 3 | Un `admin` ne peut pas approuver une page (matrice : `pages: publish` seul) | Faible | corrigé (`301581f`, admin += review) |
| 4 | Les liens d'invitation pointaient sur le site public (5173) | Haute (parcours bloqué) | corrigé |
| 5 | `EXAUCE_ADMIN_BASE_URL` valait 5173, l'interface d'administration est sur 5174 | Haute (liens d'e-mail faux) | corrigé |
| 6 | Aucun prérendu : le HTML servi est une coquille Vite | Haute (SEO sans JS) | ouvert, note dédiée |
| 7 | `sitemap.xml` statique du Frontend doublonne la route dynamique | Faible | ouvert |
| 8 | Pile `compose.yaml` non exécutée (moteur Docker arrêté sur le poste) | — (vérification) | vérifié (Compose, 6 services, 2026-12-07) |
| 9 | MailHog non démarré : l'e-mail a été prouvé par un récepteur SMTP local | — (vérification) | vérifié (invitation + alerte dans MailHog 8025) |
| 10 | Deux clients générés pouvaient diverger du contrat sans échec local | Moyenne | corrigé (garde) |

## Détail

### 1. Pas de 301 sur l'ancienne URL d'un domaine renommé

- **Constat.** Le parcours de bout en bout renomme un domaine via
  `PUT /admin/content/node/{id}/translation/fr` : le nouveau slug répond 200 et
  l'ancien 404. `_write_redirects` écrit bien une ligne `redirects` (301), mais
  aucune route publique ne la lit.
- **Cause.** La table `redirects` est alimentée (arbre, dépublication,
  restauration) sans consommateur public : `GET /domains/{slug}` résout le slug
  courant et répond 404 sinon. `GET /admin/redirects` n'est pas implémenté.
- **Gravité.** Moyenne : les liens externes et l'indexation vers l'ancienne URL
  cassent silencieusement. Aucune perte de données.
- **Correction proposée.** Dans `public_content`, résoudre le chemin demandé
  (langue + slug) puis, si une ligne `redirects` existe, répondre
  `301 Location` vers le chemin canonique — avant de renvoyer 404. Le même
  mécanisme couvre EF-105 (slug demandé dans la mauvaise langue). À traiter
  avec l'écran `/redirections` (gestion manuelle 301/302).

### 2. Écran et routes `/admin/redirects` absents

- **Constat.** La table existe, le contrat décrit `GET/POST/DELETE`, aucune
  route n'est exposée (marquées `x-status: a-venir`).
- **Cause.** Tranche « redirections » non commencée.
- **Gravité.** Moyenne (pas de reprise en main manuelle des redirections).
- **Correction proposée.** Exposer les trois routes, puis l'écran Backoffice.

### 3. Approbation d'une page réservée au rôle `reviewer`

- **Constat.** Un compte `admin` reçoit 403 sur
  `POST /admin/pages/{id}/approve` ; le rôle `admin` ne porte que
  `pages: publish`. Un compte `reviewer` approuve, mais ne peut ni éditer ni
  publier.
- **Cause.** Matrice RBAC du registre (doc 10 §2) : `admin = pages: publish`,
  `reviewer = pages: view, review`. Le parcours « éditeur → relecteur →
  administrateur » est donc le seul possible, et il fonctionne : l'E2E le
  prouve (approbation par `reviewer`, publication par `super_admin`).
- **Gravité.** Faible, mais l'interface Backoffice ne l'explique pas encore :
  un administrateur qui ouvre une page en relecture ne voit pas pourquoi
  « Approuver » échoue.
- **Correction proposée.** Décider si `admin` doit porter `pages: review`
  (changement de registre, donc de doc 10 et du seed) ou afficher le motif 403
  dans l'écran Pages. Rien n'est changé ici : la matrice reste la référence.

### 4. Liens d'invitation et de réinitialisation sur le site public — corrigé

- **Constat.** `create_invitation` composait le lien avec `public_base_url`
  (`http://localhost:5173`) alors que les écrans `/admin/activate` et
  `/admin/reset-password` vivent dans le Backoffice (5174). Le lien tombait sur
  une route publique inexistante.
- **Correction.** `Backend/app/services/invitations.py` utilise désormais
  `admin_base_url`. L'E2E vérifie que le message contient
  `http://localhost:5174/admin/activate?token=…`.

### 5. `EXAUCE_ADMIN_BASE_URL` par défaut — corrigé

- **Constat.** La valeur par défaut valait `http://localhost:5173` (site
  public) ; l'alerte de demande et les liens d'administration pointaient donc
  sur le mauvais port.
- **Correction.** Défaut passé à `http://localhost:5174`, aligné sur
  `Backend/.env.example` et `compose.yaml`. En production :
  `https://admin.exauceac.com`.

### 6. Aucun prérendu (SSG)

- **Constat.** Voir `prerendu-ssg.md` : le HTML servi par Vite est une coquille,
  les balises SEO sont posées côté client.
- **Gravité.** Haute pour le référencement, nulle pour l'utilisateur avec
  JavaScript.
- **Correction proposée.** Décrite dans la note dédiée ; non implémentée sans
  accord.

### 7. `sitemap.xml` statique en doublon

- **Constat.** `Frontend/public/sitemap.xml` (33 URL) est servi par le site
  tandis que le Backend expose `GET /sitemap.xml` (29 URL attendues).
- **Cause.** Le fichier statique date d'avant la route dynamique.
- **Gravité.** Faible (contenu SEO divergent), mais trompeuse.
- **Correction proposée.** Supprimer le fichier statique et faire servir la
  route du Backend via le reverse proxy, ou générer le fichier au build depuis
  une source unique.

### 8. Pile Docker non exécutée

- **Constat.** `docker compose config` ne peut pas être rejoué ici : le moteur
  Docker Desktop est arrêté (`npipe:////./pipe/dockerDesktopLinuxEngine`
  introuvable). Le fichier `compose.yaml` n'a donc pas été démarré.
- **Correction proposée.** Démarrer Docker Desktop puis
  `docker compose up --build` ; vérifier 8000/5173/5174/8025.

### 9. MailHog remplacé par un récepteur SMTP local

- **Constat.** MailHog n'était pas démarré (Docker arrêté). L'E2E a ouvert un
  récepteur SMTP sur `127.0.0.1:1025` : même conversation SMTP, même message,
  mais l'interface MailHog n'a pas été vue.
- **Gravité.** Aucune sur le code ; la vérification visuelle de MailHog reste à
  faire.

### 10. Clients générés non gardés localement — corrigé

- **Constat.** Seul le job CI `contract` comparait les types générés ; en local,
  rien ne signalait une divergence ni une opération du contrat restée sans
  implémentation.
- **Correction.** `scripts/contract-guard.mjs` régénère les deux clients dans un
  dossier temporaire, compare aux fichiers versionnés et exige, pour chaque
  opération, une route exposée ou `x-status: a-venir` (36 opérations marquées
  dans `openapi.yaml`). Le job CI peut l'appeler après l'étape « Types des
  clients à jour » ; le workflow n'est pas modifié ici.

## Ce qui a été vérifié

- **Contre la vraie pile** (API uvicorn + PostgreSQL) : invitation, activation,
  MFA et codes de secours, édition FR/EN, relecture, approbation, publication,
  texte servi par l'API publique, brouillon invisible, formulaire de contact,
  alerte sans donnée personnelle, demande et export CSV, refus RBAC, refus CSRF.
- **Par script local** : les deux configurations de cookies (`localhost`
  host-only, `.exauceac.com` + `Secure`) et le refus CORS d'une origine
  étrangère (`Backend/tests/test_integration_config.py`).
- **Non vérifié** : rendu navigateur du Frontend (texte publié vu par l'API,
  pas par le DOM), interface MailHog, pile `compose.yaml` démarrée, 301 (écart
  ouvert).

## Mise à jour 2026-12-07 (suite)

- **Comptage blocs / sitemap.** Le seed contient 33 instances de sections
  (`SECTION_INSTANCES`) et le sitemap statique du Frontend (`Frontend/public/sitemap.xml`)
  en liste 33 URL, tandis que la route dynamique du Backend (`GET /sitemap.xml`)
  en sert 29. Écart à résorber avec la suppression du sitemap statique (écart 7).
- **Preuve DOM vs API.** L'E2E prouve le texte publié via `GET /pages/home?lang=fr/en`
  (API), pas par le DOM du Frontend. Le rendu navigateur et l'affichage des
  sections restent à vérifier manuellement / par Playwright (point 2 de la
  demande).
- **Écarts résolus depuis la première passe :** 2 (redirects), 3 (admin review),
  8 (Compose), 9 (MailHog). Restent ouverts : 1 (301), 6 (SSG), 7 (sitemap
  statique).

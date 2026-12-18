# Exauce

CMS du cabinet EXAUCE Audit & Conseils : Frontend public (React/Vite),
Backoffice d'administration (React/Vite) et API FastAPI/PostgreSQL.

## Démarrage local

### Pile complète, une seule commande

```bash
docker compose up --build
```

Le fichier `compose.yaml` à la racine démarre PostgreSQL, MailHog, l'API, le
Frontend et le Backoffice ; le service `migrate` applique Alembic puis sème les
données de démonstration avant que l'API ne démarre. `Backend/docker-compose.yml`
est le compose réduit (PostgreSQL, MailHog, API) utilisé pour les services
locaux, notamment par `scripts/run-tests.ps1` ; les deux portent les mêmes
ports et la même URL d'administration (5174 par défaut).

| Service | Variable de port | Défaut | Remarque |
|---|---|---|---|
| API FastAPI | `EXAUCE_API_PORT` | 8000 | docs : `/docs` ; rechargement à chaud |
| Frontend | `EXAUCE_FRONTEND_PORT` | 5173 | `VITE_API_URL=http://localhost:<API>/api` |
| Backoffice | `EXAUCE_BACKOFFICE_PORT` | 5174 | `VITE_API_MODE=http`, `VITE_API_BASE_URL=http://localhost:<API>/api/v1` |
| MailHog | — | 8025 (SMTP 1025) | non paramétré |
| PostgreSQL | `EXAUCE_DB_PORT` | 55432 | port hôte dédié ; le conteneur garde 5432 ; `exauce` / `exauce`, volume `dbdata` |

Les origines CORS (`EXAUCE_CORS_ORIGINS`), `EXAUCE_PUBLIC_BASE_URL`,
`EXAUCE_API_PUBLIC_BASE_URL`, `EXAUCE_ADMIN_BASE_URL` et les URL des deux
interfaces dérivent de ces variables dans `compose.yaml`. Pour cohabiter avec
un autre projet qui occupe 8000/5173/5174 (par exemple sur le même poste),
surcharger les quatre ports à la fois pour la pile et pour les parcours :

```bash
EXAUCE_DB_PORT=55432 EXAUCE_API_PORT=18000 \
  EXAUCE_FRONTEND_PORT=15173 EXAUCE_BACKOFFICE_PORT=15174 \
  docker compose up --build
```

Les ports publiés sont liés à `127.0.0.1` (rien sur le réseau) et les
`node_modules` des deux interfaces sont des volumes nommés : le poste n'est pas
modifié. Chaque application garde **un** fichier d'exemple
d'environnement — `Backend/.env.example`, `Frontend/.env.example`,
`Backoffice/.env.example` — sans aucune valeur réelle.

### Sans Docker pour les interfaces

```bash
cd Backend && docker compose up -d db mailhog
cd Backend && .venv/Scripts/python -m alembic upgrade head
cd Backend && .venv/Scripts/python -m app.cli.seed --with-demo
cd Backend && .venv/Scripts/python -m uvicorn app.main:app --reload --port 8000
cd Frontend && npm run dev      # http://localhost:5173
cd Backoffice && npm run dev   # http://localhost:5174
```

Sans variable, la base locale est attendue sur `localhost:55432` (défaut
`Backend/app/core/config.py`, aligné sur `EXAUCE_DB_PORT`). Si `EXAUCE_API_PORT`,
`EXAUCE_FRONTEND_PORT` ou `EXAUCE_BACKOFFICE_PORT` changent, aligner
`EXAUCE_DATABASE_URL`, `EXAUCE_CORS_ORIGINS`, les URL `EXAUCE_*_BASE_URL` et les
`VITE_*` correspondants.

### CORS et cookies entre les trois applications

Le Frontend et le Backoffice appellent l'API **directement**, avec des origines
explicites (`EXAUCE_CORS_ORIGINS`, `allow_credentials`, jamais de joker). Aucun
proxy de développement Vite : les deux interfaces vivent sur des origines
différentes en développement (5173, 5174) comme en production (sous-domaines),
et un proxy ne masquerait que le cas de développement — les cookies et le
préflight seraient alors découverts en production.

- `session_id` : cookie **HttpOnly**, `SameSite=Lax`, `Secure` en production ;
  en développement il est host-only (`EXAUCE_COOKIE_DOMAIN` vide).
- `csrf_token` : cookie **lisible**, même valeur que l'en-tête `X-CSRF-Token`
  exigé sur toute mutation `/admin/**` (403 `CSRF_TOKEN_MISSING` sans en-tête,
  `CSRF_TOKEN_MISMATCH` si les deux valeurs diffèrent).
- En production, `EXAUCE_COOKIE_DOMAIN=.exauceac.com` partage la session entre
  les sous-domaines du site et du Backoffice ; `EXAUCE_PUBLIC_BASE_URL` et
  `EXAUCE_ADMIN_BASE_URL` désignent alors chaque interface.

## Credentials de développement

Le couple PostgreSQL `exauce` / `exauce` présent dans
`.github/workflows/ci.yml`, `compose.yaml` et `Backend/docker-compose.yml` est un
**credential local jetable, jamais utilisé hors développement** : la base CI
est éphémère et le volume Compose ne quitte pas le poste. En production, le
démarrage refuse ce mot de passe comme les secrets par défaut
(`Backend/app/core/config.py`) ; utilisez un mot de passe propre à
l'installation.

## Tests

```bash
pwsh -File scripts/run-tests.ps1
```

La chaîne enchaîne Backend (ruff, mypy, pytest), Frontend et Backoffice
(lint, tsc, vitest, build, audit) puis Spectral. Chaque passage laisse une
trace dans `Backend/test-runs/` : `history.jsonl` (pytest) et
`history-ui.jsonl` + `<suite>-<horodatage>.json` (Vitest).

Quand Docker répond et que PostgreSQL et MailHog sont prêts, le script pose
`EXAUCE_REQUIRE_DB=1` : un test qui a besoin de la base ou de MailHog **échoue**
au lieu de sauter. Sans cette variable (exécution pytest seule en local), le
saut reste possible et son compte est affiché dans le résumé. La CI doit poser
la même variable (`EXAUCE_REQUIRE_DB: "1"`) pour que les sauts soient des
échecs.

Le test navigateur Playwright (Chromium) est séparé, car il exige un navigateur
installé :

```bash
cd Frontend
npx playwright install chromium   # une fois par poste
npm run test:e2e
```

Le parcours **complet** tourne contre la pile Compose déjà démarrée
(`docker compose up -d --build`) : invitation lue dans MailHog, activation,
MFA du fondateur, publication d'un texte d'accueil, DOM public FR/EN,
formulaire de contact et demande visible au Backoffice.

```bash
cd Frontend
npm run test:e2e:full
```

Ce parcours réinitialise le MFA du compte fondateur de la base de dev pour
rejouer l'enrôlement. Les étapes d'administration qui n'ont pas encore d'écran
(invitation, activation, édition/soumission/approbation/publication) sont
prouvées par l'API ; le DOM prouve la connexion TOTP, les pages publiques, le
formulaire de contact et la liste des demandes. Il est aussi lancé par le
workflow séparé `.github/workflows/e2e-full.yml`, non bloquant.

La remise à zéro du MFA, la lecture du jeton d'activation et le vidage de
MailHog passent par trois commandes dédiées, `python -m app.cli.dev_reset_mfa`,
`python -m app.cli.dev_mail_token` et `python -m app.cli.dev_clear_mail`.
Elles sont soumises à `app.core.dev_guard` : refus si `EXAUCE_ENV` n'est pas
`dev`/`test`, si la base n'est pas locale (`127.0.0.1`, `localhost`, `::1` ou
`db`), si le nom de la base n'est pas `exauce` ou `exauce_test`, ou si MailHog
n'est pas local / le service `mailhog`. Les mêmes règles s'appliquent à
`reset_demo_leads`, aux fixtures de purge et au parcours `test:e2e:full`.

Le parcours complet lit ses ports dans `EXAUCE_API_PORT`,
`EXAUCE_FRONTEND_PORT` et `EXAUCE_BACKOFFICE_PORT` (défauts 8000/5173/5174) :
si la pile a été démarrée avec des ports surchargés, lancer `npm run
test:e2e:full` avec les mêmes valeurs.

### Un état vert par commit

Depuis le 2026-12-01, chaque commit doit laisser la chaîne verte (lint, tests,
build, audit, Spectral). Deux commits antérieurs ne le font pas ; ils sont
conservés tels quels, faute de réécrire un historique déjà publié :

| Commit | Rouge parce que | Réparé par |
|---|---|---|
| `00a29e7` feat(arbre) | `ruff format --check` : un fichier de test non formaté | `a69ac78` |
| `fa2a4a3` test | l'étape pytest échouait, `Tee-Object` sur un chemin contenant une tabulation | `a62f267` |

Le tag `avant-restore-noeud` marque l'état vert de `a62f267`, avant la route de
restauration `POST /admin/tree/{id}/restore`.

### Un seul agent écrit à la fois

Deux agents ne doivent jamais écrire dans le même répertoire de travail. Si
deux agents travaillent en parallèle, chacun utilise **son worktree et sa
branche** (`git worktree add ../Exauce-<domaine> -b <branche>`), et la fusion
dans `main` est faite par une seule personne, après revue et chaîne verte. Un
commit reste limité à un domaine.

### CI locale en conteneurs (`scripts/ci-local.ps1`)

```bash
EXAUCE_DB_PORT=55470 pwsh -File scripts/ci-local.ps1
# un ou plusieurs jobs : -Only backend,frontend
```

Rejoue les jobs de `.github/workflows/ci.yml` dans des conteneurs Linux :
`python:3.12-slim` pour le Backend, `node:24-bookworm-slim` (Node 24,
`.nvmrc`) pour Frontend, Backoffice, contrat et garde. Le dépôt est copié dans
chaque conteneur (jamais monté), sans `.git` ni `node_modules`. PostgreSQL et
MailHog viennent de `Backend/docker-compose.yml` dans un projet Compose isolé
`exauce-ci-local` ; PostgreSQL est publié sur `127.0.0.1:EXAUCE_DB_PORT`
(défaut 55432, 5432 refusé) et les tests joignent `db` et `mailhog` par leur
nom. Tout est arrêté et le volume supprimé à la fin.

Jobs : `backend`, `schemathesis`, `frontend`, `backoffice`, `security`,
`contract`, `contract-guard`, `docker`. `EXAUCE_REQUIRE_DB=1` est posé : un saut
dans pytest ou Schemathesis est un échec. Journaux dans
`Backend/test-runs/ci-local/<job>.log`, totaux et durées en fin de passe.

Durées mesurées le 2026-12-18 (Docker Desktop sur poste Windows, réseau
npm/pip inclus) : backend 8,3 min (dont pytest 5,4 min), schemathesis 3,4 min,
frontend 3,5 min, backoffice 4,3 min, security 8,8 min, contract 2,9 min,
contract-guard 2,2 min, docker 5 s (image en cache).

Écarts avec `ci.yml` : le Backoffice lance Vitest avec 4 workers au plus
(`npx vitest run --minWorkers=1 --maxWorkers=4`), car 8 workers jsdom saturent
le poste et font dépasser les délais de 5 s des tests d'interface ; la
vérification « types générés » compare une copie avant/après au lieu de
`git diff`, le dépôt copié n'ayant pas `.git` ; le test d'invitation joint
l'API MailHog par `EXAUCE_MAILHOG_API_URL=http://mailhog:8025` (défaut
`http://127.0.0.1:8025` inchangé sur un runner GitHub).

Brouillons Codeberg : `.forgejo/workflows/ci-light.yml` (jobs sans base ni
Docker, labels `codeberg-tiny`/`codeberg-small`) et
`.forgejo/workflows/ci-self-hosted.yml` (base, Schemathesis, sécurité, image
Docker, Compose ; `runs-on: self-hosted`). Les Actions Codeberg ne sont pas
activées ; le dépôt public n'a pas encore de fichier de licence, exigé par les
CGU Codeberg pour un dépôt public.

### Spectral : les avertissements restants sont un chantier à part

Le job `contract` n'échoue que sur une **erreur**
(`--fail-severity=error`). Au 2026-12-02, `Analyse/modelisation/docs/openapi.yaml`
produit **0 erreur et 76 avertissements**, en deux familles qui ne sont pas
traitées ici :

| Avertissement | Nombre | Constat | Traitement prévu |
|---|---|---|---|
| `operation-description` | 75 | aucune opération ne porte de `description` (elles ont un `summary`) : 57 routes `/admin/**`, 4 `/client/**`, 14 publiques | rédiger les descriptions écran par écran, lot par lot |
| `oas3-unused-component` | 1 | `components.schemas.Partner` n'est référencé par aucune opération (les listes utilisent `PartnerList`) | le référencer depuis `PartnerList` ou le retirer |

Ils restent visibles dans le log du job, sans le faire échouer. Passer le seuil
en erreur suppose de les avoir tous traités : c'est un chantier distinct de la
chaîne verte, pas une condition pour la garder.

## Base de développement : revenir à l'état du seed

Les demandes créées par les essais (formulaire de contact, tests de bout en
bout) ne font pas partie du seed. Pour repartir d'une base propre :

```bash
cd Backend
.venv/Scripts/python -m app.cli.reset_demo_leads   # purge les demandes hors seed
.venv/Scripts/python -m app.cli.seed --with-demo   # réaligne le contenu (idempotent)
```

`reset_demo_leads` supprime les demandes et leurs notes/pièces liées, en
conservant le journal d'audit (append-only).

## Vérification visuelle

Les écrans suivants ne sont **pas vérifiés visuellement** : seule leur
structure a été contrôlée par les tests d'accessibilité. À relire dans un
navigateur avant livraison.

- Backoffice — Paramètres (`/parametres`) : **non vérifié visuellement**.
- Frontend — index des services (`/fr/services`) : **non vérifié visuellement**.
- Frontend — domaines (`/fr/services/{famille}/{domaine}`) : **non vérifié
  visuellement**.
- Frontend — formulaire de contact (`/fr/contact`) : **non vérifié
  visuellement** (l'arbre d'accessibilité vérifie la structure, pas
  l'apparence).

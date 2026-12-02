# Exauce

CMS du cabinet EXAUCE Audit & Conseils : Frontend public (React/Vite),
Backoffice d'administration (React/Vite) et API FastAPI/PostgreSQL.

## Démarrage local

```bash
cd Backend && docker compose up -d db mailhog
cd Backend && .venv/Scripts/python -m alembic upgrade head
cd Backend && .venv/Scripts/python -m app.cli.seed --with-demo
cd Backend && .venv/Scripts/python -m uvicorn app.main:app --reload --port 8000
cd Frontend && npm run dev      # http://localhost:5173
cd Backoffice && npm run dev   # http://localhost:5174
```

## Credentials de développement

Le couple PostgreSQL `exauce` / `exauce` présent dans
`.github/workflows/ci.yml` et `Backend/docker-compose.yml` est un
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

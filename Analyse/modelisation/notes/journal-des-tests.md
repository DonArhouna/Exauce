# Journal des passages de tests

Les tests ont déjà échoué de façon instable : sans trace conservée, un échec ne
se diagnostique que sur un terminal perdu. Chaque passage complet laisse donc
un fichier dans `test-runs/`, **hors versionnement** (`.gitignore`).

## Passage complet

```bash
scripts/run-tests.sh
```

Le script exécute les trois suites (backend, Frontend, Backoffice) et écrit
dans `test-runs/<horodatage UTC>/` :

| Fichier | Contenu |
| --- | --- |
| `summary.txt` | compteurs et code de sortie de chaque suite |
| `backend.log` | sortie `pytest -q` |
| `backend-<horodatage>.json` | issue, durée, compteurs, et pour chaque échec `nodeid`, phase (`when`) et message |
| `frontend.json` / `frontend.log` | rapport JSON Vitest et sortie console |
| `backoffice.json` / `backoffice.log` | idem |
| `failures.txt` | nom complet + message de chaque test Vitest en échec |

Le code de sortie du script est non nul dès qu'une suite échoue : un journal
écrit ne vaut pas succès.

## Pytest seul

Le hook de `Backend/tests/conftest.py` journalise **toute** exécution pytest,
même ciblée, dans `Backend/test-runs/` par défaut. Il suffit de lancer :

```bash
cd Backend && ./.venv/Scripts/python.exe -m pytest -q
```

`EXAUCE_TEST_RUN_DIR` déplace ce journal (le script de passage complet s'en
sert pour tout regrouper). `history.jsonl` garde une ligne par passage :
horodatage, code de sortie, compteurs et liste des `nodeid` en échec.

## Portée

Le journal couvre les tests automatisés ; il ne remplace ni la vérification
manuelle d'une page, ni l'aller-retour contre l'API réelle décrit dans
`slice-pages-liaison-publique.md`.

## Contrat public : les 16 tests de `test_contract_schemathesis.py`

Le module paramètre une opération publique par test, soit **16** :

| # | `operationId` | Route |
| --- | --- | --- |
| 1 | `getServicesTree` | `GET /services-tree` |
| 2 | `getFamily` | `GET /familles/{slug}` |
| 3 | `getDomain` | `GET /domains/{slug}` |
| 4 | `listSectors` | `GET /sectors` |
| 5 | `listInterventionTypes` | `GET /intervention-types` |
| 6 | `listOffices` | `GET /offices` |
| 7 | `listTeam` | `GET /team` |
| 8 | `listPublications` | `GET /publications` |
| 9 | `getPublication` | `GET /publications/{slug}` |
| 10 | `getPage` | `GET /pages/{key}` |
| 11 | `listPartners` | `GET /partners` |
| 12 | `listPartnerCategories` | `GET /partner-categories` |
| 13 | `getPublicSettings` | `GET /settings/public` |
| 14 | `listActiveLanguages` | `GET /languages/active` |
| 15 | `search` | `GET /search` |
| 16 | `getSitemapXml` | `GET /sitemap.xml` |

Quand la politique Windows de contrôle d'application bloquait la DLL de
`jsonschema_rs`, l'import de `schemathesis` échouait : le module sautait d'un
bloc (`pytest.skip` au niveau module, compté comme **1 skipped**) et les
**15** cas paramétrés restants n'étaient pas collectés. D'où l'écart
`274 passed + 1 skipped` au lieu de `290 passed` (274 + 16).

Depuis que la politique a laissé passer la DLL, les 16 cas sont collectés et
passent : la suite complète donne **305 passed** (`274` + les 15 tests de la
garde `dev_guard` + les 16 du contrat). Un workflow Linux séparé,
`.github/workflows/contract-schemathesis.yml`, rejoue ce module sans tolérer de
saut ; son premier run n'est pas encore lu.

**Contrat prouvé localement : oui (16/16, 2026-12-09). En CI : à vérifier.**


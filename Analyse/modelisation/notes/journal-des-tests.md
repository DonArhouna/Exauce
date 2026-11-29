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

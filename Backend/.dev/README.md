# Outils locaux de développement

Ce dossier n'est pas versionné, à l'exception de ce README. Les scripts qu'il
contient ne servent qu'à préparer ou inspecter une base PostgreSQL locale :
ils ne font partie ni de l'application, ni de la chaîne de tests.

## Scripts

- `scripts/bootstrap_db.py` : crée le rôle et la base `exauce` en local
  (connexion `postgres` en trust, aucun mot de passe stocké dans le dépôt).
- `scripts/check_db.py` : vérifie la connexion et la présence des tables du
  seed (`users`, `roles`, `site_settings`, `pages`, etc.).
- `scripts/dump_roles.py` : affiche les permissions des rôles `admin` et
  `editor`, pour calibrer les tests.
- `scripts/dump_seed.py` : résumé du seed (settings, utilisateurs, rôles,
  permissions, traductions).

## Exécution

Depuis `Backend/`, avec le même interpréteur que les tests :

```powershell
.\.venv\Scripts\python.exe .dev\scripts\check_db.py
```

## Identifiants

Les scripts ciblent la base de développement locale (`exauce` sur
`localhost:5432`) avec un couple utilisateur/mot de passe local jetable. Cet
identifiant ne doit jamais être réutilisé pour un environnement partagé ou de
production, ni recopié dans un fichier versionné.

Pour un autre serveur, `check_db.py` lit `EXAUCE_DATABASE_URL_SYNC` ; les
autres scripts ont leur URL en dur et doivent être adaptés localement.

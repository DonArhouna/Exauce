Point de vigilance : `pages.spec.tsx` peut durer jusqu’à 50 s ; `offices.spec.tsx`, jusqu’à 25 s.
`leads.spec.tsx` peut durer jusqu’à 21 s ; avant d’interpréter un échec, relever la charge système.

## Relevé du 2026-11-28 — critère « 3 suites consécutives à 100 % »

Charge relevée juste avant les trois passes : **2 743 Mo libres** sur 16 139 Mo,
**0 navigateur**, 6 WebView2, 1 processus Node (Vitest), 0 Python.

| Passe | Durée | Fichiers | Tests | Timeout (5 s) |
|---|---:|---|---:|---|
| 1 | 57 s | 14/14 | 77/77 | aucun |
| 2 | 58 s | 14/14 | 77/77 | aucun |
| 3 | 55 s | 14/14 | 77/77 | aucun |

Les saisies collées (`user.clear` puis `user.paste`) sont conservées ; aucun
délai n’a été relevé.

Contre-épreuve : des passes lancées en parallèle d’une autre suite (Backend)
ou avec moins de ~2 Go libres ont produit des timeouts à 5 s sur `pages`,
`leads`, `offices`, `login` et `sidebar`. La machine est le facteur, pas les
saisies : relever mémoire et processus avant d’interpréter un échec, et ne
pas relancer seul le fichier en échec comme preuve de stabilité.

# Conception détaillée — SSG option A (prérendu au build)

Date : 2026-12-07, révisée le 2026-12-08. **Document de conception : aucun code
n'est écrit avant accord sur la découpe du §10.**

## 1. Objectif

Générer, à chaque publication, un HTML complet pour chaque route canonique et
chaque langue, avec `<title>`, `meta description`, Open Graph, JSON-LD,
`hreflang` et `canonical` déjà présents dans le HTML. Le site est servi par
Nginx depuis une release immuable ; aucun serveur Node permanent.

## 2. Déclenchement : le bouton « Publier », rien d'autre

- Le bouton « Publier » du Backoffice appelle l'API de publication existante.
- Dans la même transaction que la publication, l'API **insère une ligne** dans
  `publication_jobs` (`status = 'pending'`, `publication_id`, `requested_by`,
  `requested_at`).
- **Pas de webhook, pas de cron.** La table est l'unique file de déclenchement.
- Si un job `pending` ou `running` existe déjà pour la même publication, le
  nouvel événement est fusionné : un seul build est planifié.

## 3. Worker unique et verrou

- Un seul worker (service systemd ou conteneur dédié) boucle :
  `SELECT ... FROM publication_jobs WHERE status = 'pending'
   ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1`.
- Il passe la ligne à `running`, renseigne `started_at` et `attempt`.
- `SKIP LOCKED` garantit qu'un second worker ne prend jamais la même ligne,
  même en cas de démarrage accidentel de deux processus.
- Heartbeat : un job `running` dont le heartbeat dépasse N minutes repasse
  `pending` ; après 3 tentatives, il passe `failed`.
- États : `pending`, `running`, `published`, `failed`.

## 4. Build sur le serveur, réseau interne

- Le worker lance le générateur Node **sur le serveur**, avec
  `EXAUCE_API_URL` pointant vers l'API par le **réseau interne** (aucune
  exposition publique supplémentaire).
- **Aucun secret en CI.** La CI ne fait que tester le générateur contre la pile
  Compose (job séparé) ; la production utilise l'environnement du serveur.
- Le générateur lit l'API : routes canoniques, contenus publiés, sitemap,
  table `redirects`.

## 5. Releases, bascule atomique, médias

- Trois releases conservées : `releases/<horodatage>/` ; la plus ancienne est
  purgée après une bascule réussie.
- Bascule : `ln -sfn releases/<nouvelle> current` — un lien symbolique, donc
  atomique. La release courante n'est jamais modifiée en place.
- Médias : `releases/<id>/media` est un arbre de **liens durs** vers
  `media-store/` (aucune copie, aucun fichier en base). Un lien dur ne coûte
  pas d'espace disque supplémentaire.
- **En cas d'échec, `current` n'est pas touché** : le site continue de servir
  la release précédente. La release fautive reste isolée pour diagnostic.

## 6. Une page HTML par route canonique

- Pour chaque route canonique (11 pages × 2 langues, publications, domaines de
  services, secteurs, etc.), le générateur écrit un `index.html` complet avec :
  - `<title>` et `meta description` issus du contenu publié ;
  - Open Graph et JSON-LD ;
  - `hreflang` `fr`, `en` et `x-default` ;
  - `canonical` **dans le HTML**, pas seulement côté client.
- Les anciennes URL ne génèrent pas de HTML : elles sont traitées par les
  redirections 301 (§8).

## 7. Sitemap unique

- Le générateur appelle `GET /api/v1/sitemap.xml` (source unique Backend) et
  écrit `current/sitemap.xml`.
- Aucun `sitemap.xml` statique dans le Frontend (déjà supprimé, `c9312be`).

## 8. Redirections 301

- Le générateur écrit `current/nginx-redirects.conf` à partir de la table
  `redirects` : une ligne `rewrite ^/ancien$ /nouveau permanent;` par entrée.
- Après la bascule du lien `current`, Nginx est rechargé :
  `nginx -t && nginx -s reload`.
- Si `nginx -t` ou le reload échoue, le lien `current` est remis sur la release
  précédente et le job passe `failed`.

## 9. États visibles dans le Backoffice (SSE)

- `GET /api/v1/admin/publication-jobs/stream` (SSE) diffuse les transitions
  `pending → running → published | failed` pour les publications.
- L'écran Publications affiche l'état, l'heure, l'erreur tronquée (500 car.) et
  la release publiée.
- Reconnexion automatique de `EventSource` ; repli polling toutes les 5 s si
  SSE est indisponible (proxy, onglet suspendu).

## 10. Découpe proposée (S/M), chaque tranche avec ses tests

| # | Taille | Contenu | Tests |
|---|---|---|---|
| T1 | M | Table `publication_jobs` + migration + insertion transactionnelle au moment de « Publier » (déduplication) ; worker unique, `FOR UPDATE SKIP LOCKED`, machine d'états, heartbeat et 3 tentatives. **Aucune génération HTML.** | Insertion, déduplication, rollback si la publication échoue, permission `publications:publish` ; deux workers / un seul job ; transitions ; reprise après heartbeat ; échec final. |
| T2 | M | Générateur : routes canoniques, HTML SEO/hreflang/canonical, sitemap, lecture API interne. | Rendu d'une page FR et EN, balises présentes, sitemap identique au Backend, test contre la pile Compose. |
| T3 | M | Releases, bascule `current`, conservation de 3 releases, médias en liens durs, non-régression en cas d'échec. | Arborescence temporaire, contenu de `current`, purge de la 4e, inode identique pour un média, échec sans bascule. |
| T4 | S | `nginx-redirects.conf` + `nginx -t` + reload + rollback du lien. | Contenu du mapping, config valide, reload simulé, retour arrière si échec. |
| T5 | S | Endpoint SSE + états et erreurs dans l'écran Publications, reconnexion et repli polling. | Événements SSE, affichage des 4 états, reconnexion, repli polling. |

La génération HTML commence à T2 : T1 s'arrête à la file, au worker et au
verrou, et ne produit aucun fichier.

Le parcours Playwright complet n'est plus une tranche de cette découpe : il est
livré (`0da35fa`) et lancé par le workflow séparé `.github/workflows/e2e-full.yml`,
non bloquant jusqu'à trois runs verts consécutifs sur GitHub.

Chaque tranche est un commit vert (ou une petite série de commits verts) et
livre ses tests avec le code. **Aucun code avant votre accord sur cette
découpe.**

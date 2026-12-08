# Conception détaillée — SSG option A (prérendu au build)

Date : 2026-12-07. **Conception validée (option A) le 2026-12-07 ; choix
arrêtés le 2026-12-08.** Document de conception : l'implémentation est
planifiée, pas encore livrée.

## 1. Objectif

Générer, à chaque publication, un HTML complet pour chaque page et chaque
langue (11 pages × 2 langues + publications + domaines de services), avec
`<title>`, `meta description`, Open Graph, JSON-LD et `hreflang` déjà présents,
servi par l'hébergeur statique. Aucun serveur Node permanent.

## 2. Déclenchement

- Le job de publication (`POST /admin/pages/{id}/publish` ou
  `/admin/publications/{id}/publish`) passe en statut `completed`.
- À la fin du job, le Backend émet un événement interne `publication.completed`
  (in-process, puis webhook si configuré).
- Le Frontend build est déclenché par un webhook CI/CD (GitHub Actions
  `repository_dispatch`) qui appelle `npm run build:ssg` ; un cron toutes les
  15 minutes sert de filet de sécurité si le webhook est perdu.
- Le webhook porte un jeton partagé (`SSG_WEBHOOK_SECRET`) en en-tête
  `X-SSG-Secret`, vérifié par le workflow.

## 3. États du job de build

| État | Signification | Transition |
|---|---|---|
| `idle` | Aucun build en cours | → `queued` sur événement publication |
| `queued` | Build demandé, en attente d'un worker | → `running` quand le worker démarre |
| `running` | Build en cours (fetch API + render + écriture) | → `succeeded` ou `failed` |
| `succeeded` | Build terminé, artefacts publiés | → `idle` (nouveau déclenchement possible) |
| `failed` | Échec du build | → `queued` (retry) ou `idle` après N échecs |

## 4. File d'attente et verrou

- Une seule file FIFO en base (`ssg_build_jobs`), colonnes : `id`, `triggered_by`
  (publication id), `status`, `started_at`, `finished_at`, `error`, `attempt`.
- Verrou : `SELECT ... FOR UPDATE` sur la ligne du job en cours ; un second
  déclenchement pendant `running` crée un job `queued` au lieu de lancer un
  build concurrent.
- Anti-rebond : si un job `queued` ou `running` existe déjà pour la même
  publication dans les 60 dernières secondes, le nouvel événement est ignoré
  (déduplication par `triggered_by` + fenêtre temporelle).

## 5. Échec et retour arrière

- Si le build échoue (réseau, API indisponible, erreur de rendu), le job passe
  en `failed` avec `error` tronqué (500 car.) et `attempt` incrémenté.
- Retry automatique : jusqu'à 3 tentatives avec backoff exponentiel (1 min,
  5 min, 15 min). Au-delà, statut `failed` final et alerte e-mail à
  l'administrateur (via l'outbox existante).
- Le site public continue de servir la dernière version prérendue réussie
  (répertoire `dist-previous/` conservé jusqu'au succès du build suivant).
- Bascule atomique : le build écrit dans `dist-next/`, puis renomme
  `dist/` → `dist-previous/` et `dist-next/` → `dist/` en une opération
  (rename atomique sur le même système de fichiers). En cas d'échec du rename,
  restauration depuis `dist-previous/`.

## 6. Sitemap unique

- Supprimer `Frontend/public/sitemap.xml` statique.
- Le build SSG génère `dist/sitemap.xml` à partir de la route Backend
  `GET /sitemap.xml` (source unique, 29 URL actuellement).
- L'hébergeur sert `dist/sitemap.xml` ; la route Backend reste la source pour
  les crawlers directs.

## 7. Redirections 301

- Le mapping Nginx (`nginx-redirects.conf`, généré au build) contient une ligne
  `rewrite ^/old-slug$ /new-slug permanent;` par ligne de la table `redirects`.
- Le fichier est inclus dans la configuration de l'hébergeur et rechargé à
  chaque build réussi (`nginx -s reload`).
- Les redirections manuelles créées via `/admin/redirects` sont prises en compte
  au prochain build.

## 8. Ce qui ne change pas

- Le Backoffice reste une SPA sur son sous-domaine.
- L'API reste la source de vérité ; le prérendu est un cache HTML.
- Les cookies de session et le CSRF sont inchangés.

## 9. Choix retenus

1. **Déclenchement** : webhook prioritaire depuis `publication.completed`
   (GitHub Actions `repository_dispatch`), avec cron de secours toutes les
   15 minutes. Jeton `SSG_WEBHOOK_SECRET` obligatoire.
2. **Hébergement** : Nginx (ou équivalent) sert `dist/`, applique
   `nginx-redirects.conf` et recharge sa configuration après un build réussi.
   Prérequis d'infrastructure : accès au rechargement depuis le runner.
3. **CI** : le workflow a un accès réseau à l'API publique et reçoit
   `EXAUCE_API_URL` et `SSG_WEBHOOK_SECRET` par les secrets CI.
4. **`dist-previous/`** : une seule version conservée (la dernière réussie) ;
   elle est remplacée au build suivant.

Ces choix sont ceux de l'option A validée : aucune question ouverte ne bloque
la conception. L'implémentation reste à planifier et à découper en tranches.

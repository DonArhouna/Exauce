# 11 · Architecture et déploiement

> 🟡 **Statut : M5 — à faire valider.**
> Vues C4 (contexte, conteneurs, composants), Docker Compose,
> environnements, CI/CD, observabilité, sauvegarde avec RPO/RTO,
> stockage des fichiers (ADR-011), e-mail transactionnel, hébergement
> (Q-008), migrations sans interruption, plan de reprise.

## 1. Vues C4

### 1.1 Contexte (niveau 1)

```mermaid
flowchart LR
  V["Visiteur / prospect"] --> S["Site public"]
  C["Client du cabinet"] --> EC["Espace client"]
  F["Fondateur / équipe"] --> BO["Back-office"]
  S --> API["API EXAUCE · /api/v1"]
  EC --> API
  BO --> API
  API --- DB[("PostgreSQL")]
  API --- ST[("Fichiers")]
  API -- SMTP --> MX["Messagerie du cabinet"]
```

*Figure 1 : contexte — 3 acteurs, 3 interfaces, 1 API, 3 dépendances.*

### 1.2 Conteneurs (niveau 2)

```mermaid
flowchart TB
  subgraph HOST["Serveur Debian + Docker Compose"]
    PX["Reverse proxy · Traefik<br/>TLS auto, HSTS"] --> FE["Frontend public (Nginx SSG)<br/>Pages HTML prérendues"]
    PX --> BO["Back-office SPA<br/>React + Vite"]
    PX --> API["Backend API<br/>FastAPI · Gunicorn + Uvicorn"]
    FE -. "301 & fallback" .-> API
    API --> DB[("PostgreSQL 16<br/>unaccent + pgcrypto")]
    API --> ST[("Fichiers · volume dédié")]
    API -- analyse --> CL["ClamAV"]
    WK["Worker / planificateur<br/>publications, outbox, purges"] --> DB
    WK -. "Rebuild SSG & map" .-> FE
    BK["Sauvegarde<br/>pg_dump chiffré + restic"] --> DB
    BK --> ST
  end
  PX -- Internet --> U["Utilisateurs"]
```

*Figure 2 : conteneurs — un seul compose, pas d'orchestrateur (H-002) ;
le worker partage l'image du backend.*

### 1.3 Composants du backend (niveau 3)

```mermaid
flowchart LR
  subgraph API["Backend FastAPI"]
    RTR["Routers /api/v1<br/>public · client · admin"] --> SVC["Services métier<br/>contenus, leads, docs…"]
    SVC --> ODM["SQLAlchemy 2.0"]
    SVC --> VAL["Schémas Pydantic v2"]
    SVC --> AN["Audit + permissions<br/>décorateur x-permission"]
    SVC --> OUT["Outbox e-mail"]
  end
  ODM --> DB[("PostgreSQL")]
```

*Figure 3 : composants — chaque route déclare sa permission ; le
décorateur applique la matrice (page 10) systématiquement.*

## 2. Déploiement Docker Compose et Architecture de Publication (SSG)

```yaml
services:
  proxy:    # Traefik v3 — TLS Let's Encrypt, HSTS, routage vers frontend, bo et api
  frontend: # Nginx Alpine — sert les 29 fichiers HTML prérendus + map 301 instantanée
  bo:       # Nginx Alpine — sert le Back-office SPA React
  api:      # FastAPI — image unique Python 3.12, workers Uvicorn
  worker:   # même image, exécute le worker de publication SSG, outbox e-mails, purges
  db:       # PostgreSQL 16, volume dédié, healthcheck pg_isready
  clamav:   # antivirus, réseau interne uniquement
  backup:   # cron : pg_dump -Fc chiffré, puis restic hors site
volumes:
  db-data:
  exauce-files:    # monté hors racine web
  static-releases: # volume partagé entre worker (génération SSG) et frontend (Nginx)
```

### 2.1 Traitement des redirections 301 et Nginx Map (Point 1 validé)
Puisque le frontend public est prérendu et servi par Nginx sans passer par le moteur Python, les redirections 301 issues de la table `redirects` sont exécutées directement par Nginx :
1. **Fichier `redirects.map`** : À chaque parution, le worker extrait les redirections actives (`/fr/localisations` $\rightarrow$ `/fr/contact#implantations`, anciens slugs) et génère `/etc/nginx/conf.d/redirects.map`.
2. **Rechargement Nginx** : Commande `nginx -s reload` exécutée par le worker. Nginx répond en 301 en < 5 ms en mémoire.
3. **Fallback dynamique `@fastapi_fallback`** : Si une URL inconnue arrive (`try_files` échoue), elle est relayée à FastAPI (`/api/v1/public/resolve-path`) qui vérifie la table `redirects` avant de renvoyer la 404.

### 2.2 Pipeline de publication automatisé (Point 2 validé)
- **Déclenchement** : Éditeur clique sur « Publier » dans le Back-office $\rightarrow$ création d'une entrée `publication_jobs`.
- **Worker** : Extrait la base, génère les 29 fichiers HTML, `sitemap.xml` et `redirects.map` dans `/var/www/releases/build-<id>`.
- **Smoke test & Déploiement atomique** : Si le build est complet, bascule atomique du lien symbolique `current -> build-<id>` et `nginx -s reload` (Zero Downtime).
- **Gestion des pannes & Rollback** : En cas d'erreur de génération, le symlink `current` reste inchangé : le site public en production reste 100 % en ligne. Le job passe à `status='failed'` et consigne les logs d'erreurs.
- **Feedback éditeur** : L'état (`queued` $\rightarrow$ `building` $\rightarrow$ `success`/`failed`) est affiché en direct dans le Back-office via SSE.

*Extrait illustratif ; le compose complet vivra dans le dépôt Backend
(M6+). Chaque service a un healthcheck et une politique de redémarrage.*

**Réseau** : seul `proxy` publie les ports 80/443 ; `db`, `clamav` et le
volume de fichiers ne sont accessibles que depuis le réseau interne Docker.

## 3. Environnements

| Environnement | But | Données | Accès |
|---|---|---|---|
| local | développement | seed de test (fixtures) | localhost (Vite + compose) |
| test | CI | conteneurs éphémères | — |
| pré-production | répétition de déploiement | copie anonymisée de prod | sous-domaine de staging |
| production | public | réelles | exauceac.com |

## 4. CI/CD

| Étape | Actions |
|---|---|
| Lint | `ruff` + `mypy --strict` (Python), eslint + `tsc --noEmit` (TS) |
| Tests | pytest (unitaires + intégration PostgreSQL éphémère), vitest, Playwright E2E |
| Contrat | openapi-spec-validator + types générés (openapi-typescript) comparés |
| Parité | test de seed 2 familles / 10 domaines / 20 groupes / 94 prestations (page 13) |
| Sécurité | pip-audit, npm audit, trivy (images), vérification des en-têtes en pré-production |
| Build | image Docker multi-stage, tag = empreinte git, registry privé |
| Déploiement | pré-production automatique sur `main` ; production sur tag de release avec approbation manuelle |

Mécanisme de mise en production : `docker compose pull && docker compose
up -d` (bascullement progressif) ; migrations Alembic exécutées par un
conteneur dédié avant la bascule (§9).

## 5. Observabilité

- **Logs structurés JSON** (correlation_id, durée, niveau) persistés par
  journald, rotation 90 jours (ENF-601).
- **Métriques** : endpoint `/metrics` (Prometheus, non exposé publiquement)
  — requêtes, latence P95, erreurs, pool de connexions, outbox en attente.
- **Healthchecks** : `/health` (processus vivant) et `/ready` (base
  joignable, migrations à jour).
- **Alertes** (EF-903) : disque > 85 %, outbox en échec depuis 15 min,
  sauvegarde en échec, certificat TLS expirant < 21 jours, ressources
  anormalement soutenues.

## 6. Sauvegarde / restauration (RPO/RTO)

| Objectif | Valeur proposée (à valider avec le cabinet) |
|---|---|
| RPO | ≤ 24 h (dump quotidien ; archivage WAL en option) |
| RTO | ≤ 4 h (procédure testée) |

- dump `pg_dump -Fc` **chiffré**, copie via **restic** vers un stockage
  **hors serveur** (Q-008) — y compris le volume de fichiers ;
- **test mensuel de restauration** (SC-511), résultat visible au
  tableau de bord ;
- runbook de restauration écrit pas à pas et répété.

### 6.1 Décisions du propriétaire (2026-12-07)

- **Base** : sauvegarde **chaque jour** (`pg_dump -Fc` chiffré), copies **hors
  du serveur** (restic, §6), rétention **7 quotidiennes + 4 hebdomadaires**
  (RPO ≤ 24 h).
- **Médias** : sauvegarde **incrémentale séparée** de celle de la base. Les
  fichiers sont nommés par **empreinte SHA-256** et ne sont **jamais réécrits**
  (un contenu modifié est un nouveau fichier) : l'incrémental est donc sûr et
  ne recopie que les nouveautés. Copies **hors du serveur**, même rétention
  7 + 4. Volume de référence : 2,5 Go au plafond de 5 vidéos de 500 Mo
  (note `conception-medias-images-videos.md` §4.1).
- **Test de restauration avant la mise en ligne** : base restaurée sur un
  environnement neuf, un échantillon de médias récupéré et vérifié par son
  SHA-256 ; la procédure est écrite pas à pas (runbook) et exécutée avant
  l'ouverture. Le test mensuel de restauration (SC-511) reste en vigueur.
- **Accès d'administration** : les **codes de secours MFA** du compte `admin`
  sont **conservés hors ligne** (papier ou coffre), jamais dans le dépôt, le
  serveur ni le back-office ; perte du second facteur = réinitialisation MFA
  par un `super_admin` (doc 09 §2, R-05).

## 7. Stockage des fichiers (ADR-010)

```admonition success title="ADR-010 · Volume local + interface de stockage basculable"
**Options** : (a) volume Docker local ; (b) MinIO auto-hébergé
(S3-compatible) ; (c) SaaS S3 (incompatible Q-008 par défaut).

**Décision : (a) pour la v1** — volume dédié monté hors racine web, servi
uniquement par l'API (vérification d'appartenance + URL signée 5 min).
**Compensation** : l'accès passe par une interface `StorageBackend` qui
permet basculer vers MinIO/S3 sans toucher aux services métier.
**Limite acceptée** : la sauvegarde du volume est à gérer explicitement
(restic, §6).
```

## 8. E-mail transactionnel

- **Sortie SMTP** : relais dédié ou SMTP de l'hébergeur — décision
  d'exploitation (Q-011) ; un relais géré améliore nettement la
  délivrabilité.
- **SPF, DKIM, DMARC** configurés sur `exauceac.com` (prérequis de
  délivrabilité ; vérification documentée au runbook).
- **Outbox** : aucun e-mail n'est envoyé au fil d'une requête ; le worker
  tente puis réessaie (backoff exponentiel), marque `abandoned` après N
  échecs et alerte (EF-306, EF-903 ; SC-305, SC-820) — **jamais de perte
  de lead**.

## 9. Migrations Alembic sans interruption

1. Les migrations sont **additives d'abord** (colonnes nouvelles
   nullables, tables nouvelles) ; les retraits de compatibilité sont
   reportés à la release suivante — le code déployé reste compatible avec
   le schéma intermédiaire.
2. Exécution : `docker compose run migrate` ; jamais de colonne renommée
   sans vue de compatibilité à la transition.
3. Chaque migration a un **script de rollback** testé en CI
   (downgrade → upgrade complet sur le schéma seed).

## 10. Performance et dimensionnement (indicatif)

- Cibles : page en cache < 200 ms (P95), recherche < 500 ms, tableau de
  bord back-office < 2 s (SC-560).
- Cache applicatif suffisant à l'échelle visée (page 08 §4) ;
- **Dimensionnement indicatif** : VPS 2–4 vCPU / 4–8 Go RAM / 80 Go SSD,
  PostgreSQL et ClamAV compris ; ajusté ensuite sur les métriques réelles.
- **Lighthouse mobile** : au backlog avant mise en production (page 14).

## 11. Q-008 — Où héberger ? (décision d'exploitation)

| Option | Avantages | Limites |
|---|---|---|
| VPS sénégalais (Dakar) | latence minimale pour les visiteurs du pays ; maintien des données au Sénégal (conformité simplifiée) | qualité/prix/connectivité à vérifier ; sauvegarde hors site à construire |
| VPS européen | offre mature, prix, sauvegarde simple | latence ~200–300 ms depuis Dakar ; hébergement des données hors Sénégal **À VALIDER JURIDIQUEMENT** |
| Deux sites (production sénégalaise + sauvegardes hors site) | résilience + conformité (**recommandation par défaut**) | gestion double légèrement plus lourde |

*Recommandation par défaut : production au Sénégal, sauvegardes chiffrées
hors site. Décision finale au cabinet — registre Q-008 (page 14).*

## 12. Plan de reprise (résumé)

| Situation | Réponse |
|---|---|
| Panne applicative | redémarrage du service concerné ; `/health` re-vérifié (1–2 min) |
| Base indisponible | mode dégradé lecture-seule depuis le cache (SC-502), retour par restauration (RTO ≤ 4 h) |
| Serveur perdu | reconstruction sur un nouveau VPS depuis les sauvegardes chiffrées + secrets (runbook) |
| Soupçon de compromission | révocation générale des sessions, rotation des secrets, restauration à un instant antérieur, audit |

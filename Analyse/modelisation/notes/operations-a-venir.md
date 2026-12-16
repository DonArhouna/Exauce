# Opérations du contrat marquées « à venir »

Date : 2026-12-16. Source : `Analyse/modelisation/docs/openapi.yaml`, champ
`x-status: a-venir`. Compteur de référence : `node scripts/content-coverage.mjs`
(124 opérations au contrat, 91 servies, **33 marquées « à venir »**).

Chaque opération listée ici n'est volontairement pas exposée par un routeur
FastAPI : `scripts/contract-guard.mjs` exige qu'elle porte `x-status: a-venir`
tant qu'elle n'est pas implémentée. Retirer la marque au moment de l'implémenter
(commit contrat isolé, puis types régénérés, puis implémentation).

## 1. Espace client — 4 opérations

Motif : espace client volontairement hors périmètre v1 (décision Q-005,
variante B v2.2 ; aucun écran, aucune authentification client).

| Méthode | Route | `operationId` |
|---|---|---|
| POST | `/client/auth/activate` | `activateClientAccount` |
| POST | `/client/auth/login` | `clientLogin` |
| GET | `/client/documents` | `listClientDocuments` |
| GET | `/client/documents/{id}/download` | `downloadClientDocument` |

## 2. Publication SSG (file de jobs, état, SSE) — 4 opérations

Motif : le pipeline de publication (jobs `publication_jobs`, worker sous
verrou, flux SSE) relève du lot SSG ; aucune table ni aucun worker n'existe
encore. Voir `ssg-design.md`.

| Méthode | Route | `operationId` |
|---|---|---|
| GET | `/admin/publication-jobs` | `adminListPublicationJobs` |
| POST | `/admin/publication-jobs` | `adminTriggerPublication` |
| GET | `/admin/publication-jobs/current` | `adminCurrentPublicationJob` |
| GET | `/admin/publication-status` | `adminPublicationStatusStream` |

## 3. Publications admin et leurs médias — 6 opérations

Motif : routes d'administration des publications (lot 4) et de leurs médias
(lot 5). Les médias restent dans leur tranche dédiée (note validée, migration
0002 et code à faire ; aucun binaire en base).

| Méthode | Route | `operationId` |
|---|---|---|
| GET | `/admin/publications` | `adminListPublications` |
| POST | `/admin/publications` | `adminCreatePublication` |
| GET | `/admin/publications/{id}/media` | `adminListPublicationMedia` |
| POST | `/admin/publications/{id}/media` | `adminAddPublicationMedia` |
| PATCH | `/admin/publications/{id}/media/{media_id}` | `adminUpdatePublicationMedia` |
| DELETE | `/admin/publications/{id}/media/{media_id}` | `adminRemovePublicationMedia` |

## 4. Publication générique de contenu — 1 opération

Motif : la publication générique `POST /admin/content/{type}/{id}/publish`
n'est pas branchée ; seules les routes dédiées par type (pages, arbre) sont
implémentées. Le workflow par type reste à décider (lot 2 et lot 6).

| Méthode | Route | `operationId` |
|---|---|---|
| POST | `/admin/content/{type}/{id}/publish` | `adminPublishContent` |

## 5. Workflow des secteurs — 4 opérations

Motif : workflow éditorial par entité (soumettre, approuver, rejeter, publier)
non implémenté pour les secteurs ; seul le workflow des pages existe (et le
réglage `workflow.mode` est du lot 2).

| Méthode | Route | `operationId` |
|---|---|---|
| POST | `/admin/sectors/{id}/submit-review` | `adminSubmitSectorReview` |
| POST | `/admin/sectors/{id}/approve` | `adminApproveSector` |
| POST | `/admin/sectors/{id}/reject` | `adminRejectSector` |
| POST | `/admin/sectors/{id}/publish` | `adminPublishSector` |

## 6. Workflow des types d'intervention — 4 opérations

Motif : même workflow éditorial par entité non implémenté pour les types
d'intervention (lot 2 et lot 6).

| Méthode | Route | `operationId` |
|---|---|---|
| POST | `/admin/intervention-types/{id}/submit-review` | `adminSubmitInterventionTypeReview` |
| POST | `/admin/intervention-types/{id}/approve` | `adminApproveInterventionType` |
| POST | `/admin/intervention-types/{id}/reject` | `adminRejectInterventionType` |
| POST | `/admin/intervention-types/{id}/publish` | `adminPublishInterventionType` |

## 7. Workflow des partenaires — 4 opérations

Motif : même workflow éditorial par entité non implémenté pour les partenaires
(lot 2 et lot 6).

| Méthode | Route | `operationId` |
|---|---|---|
| POST | `/admin/partners/{id}/submit-review` | `adminSubmitPartnerReview` |
| POST | `/admin/partners/{id}/approve` | `adminApprovePartner` |
| POST | `/admin/partners/{id}/reject` | `adminRejectPartner` |
| POST | `/admin/partners/{id}/publish` | `adminPublishPartner` |

## 8. Médiathèque — 6 opérations

Motif : chaîne média non commencée (lot 5 : migration 0002, téléversement
admin seul, variantes WebP, `ffprobe`, ClamAV, lecture publique des médias).
Aucun binaire n'est stocké en base.

| Méthode | Route | `operationId` |
|---|---|---|
| GET | `/admin/media` | `adminListMedia` |
| GET | `/admin/media/limits` | `adminMediaLimits` |
| POST | `/admin/media/upload` | `adminUploadMedia` |
| GET | `/admin/media/{id}` | `adminGetMedia` |
| DELETE | `/admin/media/{id}` | `adminDeleteMedia` |
| POST | `/admin/media/{id}/replace` | `adminReplaceMedia` |

**Total : 4 + 4 + 6 + 1 + 4 + 4 + 4 + 6 = 33 opérations.** Vérifié par
`node scripts/contract-guard.mjs` (« 91 servies, 33 marquées a-venir »).

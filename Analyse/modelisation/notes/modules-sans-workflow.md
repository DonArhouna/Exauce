# Modules de contenu et workflow

Date : 2026-11-29.

## Règle (révisée)

Le workflow éditorial dépend du **module de permissions** qui porte le contenu,
pas de sa nature :

| Module | Contenus | Règle de publication |
|---|---|---|
| `offices` | bureaux | réservé à l'admin → l'écriture **vaut publication** |
| `team` | équipe, fondateur | réservé à l'admin → l'écriture **vaut publication** |
| `pages` | pages et sections, **partenaires**, **secteurs**, **types d'intervention** | `draft → in_review → approved → published` |

Justification : la matrice de droits ne donne `offices:*` et `team:*` qu'à
`admin`/`super_admin` et en lecture aux autres rôles ; une écriture y est donc
déjà contrôlée par le même rôle que la publication. À l'inverse, `pages` donne
`create`/`edit` à `editor`, `review` à `reviewer` et `publish` à `admin` : sans
workflow, un éditeur publierait des contenus que la matrice réserve à l'admin.

## Conséquences, appliquées par le backend

Modules `offices` et `team` (publication immédiate) :

- chaque traduction est écrite dans `data` **et** `published_data` (le public ne
  lit que `published_data`, cf. `slice-pages-liaison-publique.md`) ;
- le statut de la traduction est `published` ;
- aucune `revision` n'est exposée : le dernier écrivain gagne ;
- le journal d'audit conserve `office.create/update/delete` et
  `team.create/update/delete` — une ligne par écriture.

Modules `pages` — partenaires, secteurs, types d'intervention :

- colonnes `status`, `revision`, `submitted_by` (migration
  `editorial_workflow`) ; transitions `submit-review`, `approve`, `reject`,
  `publish` via la fabrique `app/services/editorial.py` ;
- toute écriture d'un contenu non brouillon le repasse en `draft` (`reopen`) :
  publier à nouveau exige le workflow complet, et la copie publiée reste
  servie entre-temps ;
- auto-approbation interdite (403 `AUTO_APPROVAL_FORBIDDEN`), révision périmée
  refusée (409 `CONFLICT`) ;
- `published_data` est copiée à la publication, langue par langue ;
- audit : `<module>.workflow` par transition, `<module>.publish` à la mise en
  ligne.

Le couple fondateur / siège reste unique et protégé : `409
FOUNDER_PROTECTED` pour l'équipe, `400 HEADQUARTERS_PROTECTED` pour les
bureaux.

## Modules livrés (2026-11-29)

| Module | Routes | Tests |
|---|---|---|
| bureaux | `GET/POST /admin/offices`, `PATCH/DELETE /admin/offices/{id}` | `tests/test_admin_offices.py` |
| équipe | `GET/POST /admin/team`, `PATCH/DELETE /admin/team/{id}` | `tests/test_admin_team.py` |
| partenaires | `GET/POST /admin/partners`, `PATCH/DELETE /admin/partners/{id}` + workflow | `tests/test_admin_partners.py` |
| secteurs | `GET/POST /admin/sectors`, `PATCH/DELETE /admin/sectors/{id}` + workflow | `tests/test_admin_sectors.py` |
| types d'intervention | `GET /admin/intervention-types`, `PATCH /admin/intervention-types/{id}` + workflow (liste fermée : ni création ni suppression) | `tests/test_admin_interventions.py` |

Écrans Backoffice : `/bureaux`, `/equipe`, `/partenaires`, `/secteurs`,
`/interventions`, tous branchés dans `src/app/router.tsx` avec les permissions
du contrat.

## Secteurs — `approved`

`approved` est un indicateur du cabinet (« validé »), visible dans le
Backoffice et dans l'API admin. Il **ne filtre pas** l'API publique : le public
sort tout secteur ayant au moins une version publiée. Le passer à `true` exige
`pages:publish` (403 pour un éditeur).

## Médias et binaires

Médias **hors de cette tranche** : `logo_media_id` (partenaires) et `media_id`
(équipe) restent dans le contrat mais ne sont pas éditables à l'écran. La
tranche média est **validée le 2026-12-07** (note
`conception-medias-images-videos.md`) et non commencée : migration 0002 puis
pipeline. Périmètre visuel v1 : publications, logos de partenaires, photo du
fondateur. Aucun binaire en base, seulement des chemins relatifs.

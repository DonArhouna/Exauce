# Modules de contenu sans workflow

Date : 2026-11-29.

## Règle

Les pages et leurs sections ont un workflow (`draft → in_review → approved →
published`) et une révision optimiste. Les référentiels **bureaux, partenaires,
secteurs, équipe et types d'intervention** n'en ont pas : leur écriture vaut
publication.

Conséquences, appliquées par le backend :

- chaque traduction est écrite dans `data` **et** `published_data` (le public ne
  lit que `published_data`, cf. `slice-pages-liaison-publique.md`) ;
- le statut de la traduction est `published` ;
- aucune `revision` n'est exposée : le dernier écrivain gagne ;
- le journal d'audit conserve `office.create/update/delete` (et l'équivalent
  pour les modules suivants).

Cette règle est assumée : ces contenus sont des fiches courtes, sans relecture
éditoriale. Si un module doit un jour passer par le workflow, il faudra une
colonne de révision et un écran d'états, comme pour les pages.

## Bureaux — livré (2026-11-29)

- `GET/POST /admin/offices`, `PATCH/DELETE /admin/offices/{id}`.
- RBAC : `offices:view/create/edit/delete`.
- `AdminOffice` porte `position` et les traductions FR/EN ; `OfficeUpsert`
  exige le FR, l'EN absent reprend le FR.
- Un seul siège (index partiel) ; supprimer le siège renvoie
  `400 HEADQUARTERS_PROTECTED` ; code déjà pris → `409 CONFLICT`.
- Tests : `Backend/tests/test_admin_offices.py` (401/403, création publiée
  immédiatement, modification visible, doublon, payload invalide, siège unique
  et protégé). Aller-retour réel : `tmp/e2e_offices.py` (création → public
  FR/EN → renommage → suppression), base remise au seed ensuite.

## Reste à faire

Dans l'ordre : partenaires, secteurs, équipe, types d'intervention.

- Backend : routes `/admin/partners`, `/admin/sectors`,
  `/admin/intervention-types`, `/admin/team` (contrat déjà présent, écriture
  publiée immédiatement), tests et aller-retour réel.
- Backoffice : écrans de liste/édition (aucun n'existe encore, malgré la
  mention des écarts mock dans `Backoffice/docs/mock-divergences.md` §10) ;
  brancher les routes du routeur et les permissions.
- Médias : **gelés** pour cette tranche ; `logo_media_id`/`media_id` restent
  non éditables.

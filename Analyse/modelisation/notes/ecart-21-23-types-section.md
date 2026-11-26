# Écart de comptage : 21 contre 23 types de section

Date : 2026-11-26. Statut : réconcilié, aucune donnée modifiée.

## Constat

- Référence éditoriale : `Analyse/modelisation/docs/16-modele-editorial.md`
  §3.4 liste **23 codes**, de `hero` à `partners_grid`.
- Seed Backend : `Backend/app/seed/data/section_types.json` contient
  **23 types** (`count: 23`) et le payload en construit 23.
- Mock Backoffice : `Backoffice/src/services/api/mock/sectionTypes.ts`
  contient **22 types** ; `page_header` n'y figure pas.

## D'où vient le « 21 »

Le catalogue initial comptait 21 types. L'ajout de la onzième page
(Partenaires) a ajouté deux types, `partners_marquee` et `partners_grid`,
portant le total à 23. Le tableau du doc 16 §3.4 a été mis à jour, mais
plusieurs commentaires ou documents sont restés sur l'ancien compte :

- `Backend/scripts/export_section_types.py` : docstring « registre (21 codes) »
  — corrigé dans le même commit que cette note ;
- `Backoffice/src/services/api/mock/sectionTypes.ts` : en-tête « 21 codes » —
  le mock sera retiré quand le Backoffice lira `GET /admin/section-types` ;
- `Backoffice/docs/mock-divergences.md` §3 et §4 : décrivent l'état du mock,
  pas celui du seed.

## Coïncidence à ne pas confondre

- **23** types au total ;
- **21** types éditables (`editable: true`) ;
- **2** types non éditables : `page_header` et `coming_soon`, les deux types
  que le site ne rend pas.

Le « 21 » historique est un total de types, pas le nombre de types éditables.
Les deux valeurs sont égales aujourd'hui par coïncidence.

## Décision

- Conserver les 23 types ; ne supprimer aucun type du seed ni du doc 16.
- Le seed fait foi pour le contrat et l'éditeur.
- Aucune donnée n'est modifiée par cette note.
- Le mock sera supprimé, pas aligné, au moment du branchement HTTP.

## Vérification

- `build_payload(with_demo=True).section_types` : 23 entrées ;
- `test_payload_section_types_schema_complete` : 23 types, exactement
  `page_header` et `coming_soon` non éditables, schéma complet pour les 21
  autres ;
- test d'intégration du seed : 21 lignes `is_editable=true`, 2 `false`.

# Contrat — routes et champs sans client (2026-12-04)

Relecture de `Analyse/modelisation/docs/openapi.yaml` (102 routes, 99 schémas)
après les ajouts `slugs`, `related` et `category_unknown_count` du 2026-12-03.
Cette note recense ce que **ni le Frontend ni le Backoffice ne lisent encore** :
ce n'est pas une liste de défauts, mais l'écart entre le contrat et les écrans
livrés.

## 1. Les derniers ajouts sont bien additifs

| Ajout | Statut dans le contrat | Effet client |
|---|---|---|
| `PublicationSummary.slugs` | nouveau champ, **hors** tout bloc `required` (`PublicationSummary` n'en a aucun) | optionnel : un client qui l'ignore garde `slug` |
| `PublicationDetail.related` (`PublicationRelated`, `maxItems: 3`) | nouveau champ optionnel | les clients existants ignorent le tableau |
| `AdminDashboard.publications.category_unknown_count` | **retiré** des champs obligatoires, `default: 0` | absence = 0 (Backoffice déjà couvert par test) |

Aucun champ renommé ou retiré, aucun `required` ajouté, aucune route supprimée.
Les seules évolutions de schéma sont des champs supplémentaires ou une
obligation **relâchée**.

## 2. Routes qu'aucun client n'appelle (26 sur 102)

Vérifié sur les littéraux d'URL de `Frontend/src` et `Backoffice/src`, types
générés exclus (une route peut y figurer sans être appelée). Les routes
publiques construites en gabarit (`${API_URL}/v1/…`) sont comptées comme
utilisées.

| Route | Méthodes | État |
|---|---|---|
| `/health` | GET | sonde d'infrastructure (Docker/CI), pas un écran |
| `/familles/{slug}` | GET | le Frontend ne lit que `/services-tree` |
| `/domains/{slug}` | GET | idem |
| `/settings/public` | GET | coordonnées encore dans `content.data.ts` |
| `/languages/active` | GET | fr/en codés en dur côté site |
| `/search` | GET | `SearchOverlay` cherche dans les données locales |
| `/sitemap.xml` | GET | produit par le Backend, aucun client ne le consomme |
| `/client/auth/activate` | POST | Espace Client non branché (UI seule) |
| `/client/auth/login` | POST | idem |
| `/client/documents` | GET | idem |
| `/client/documents/{id}/download` | GET | idem |
| `/admin/auth/mfa/recovery-codes` | POST | pas d'écran codes de secours |
| `/admin/users/{id}/mfa/reset` | POST | module Utilisateurs non commencé |
| `/admin/search` | GET | pas de recherche globale en Backoffice |
| `/admin/publications` | GET, POST | écran Publications non commencé (3c) |
| `/admin/publications/{id}/media` | GET, POST | tranche média **validée le 2026-12-07**, non commencée : migration 0002 puis pipeline |
| `/admin/publications/{id}/media/{media_id}` | DELETE, PATCH | idem |
| `/admin/media/limits` | GET | limite connue en dur (`MAX_UPLOAD_BYTES`) ; valeurs de la note média validée à exposer |
| `/admin/redirects` | GET, POST | écran Redirections non commencé |
| `/admin/redirects/{id}` | DELETE | idem |
| `/admin/users` | GET, POST | module Utilisateurs non commencé |
| `/admin/users/{id}` | GET, PATCH | idem |
| `/admin/users/{id}/deactivate` | POST | idem |
| `/admin/roles` | GET | idem |
| `/admin/permissions` | GET | cité en commentaire seulement (`navigation.ts`) |
| `/admin/audit` | GET | journal non exposé en écran |

Déjà branchés et donc hors liste : `publication-jobs`, `publication-jobs/current`
et `publication-status` (suivi temps réel du Backoffice), `media`, `media/upload`,
`media/{id}`, `media/{id}/replace` (composants de la médiathèque), `leads`
(y compris `export.csv`), `notifications`, `reports/dashboard`, tout le contenu
(pages, sections, secteurs, interventions, bureaux, équipe, partenaires),
`content/tree`, `section-types`, `settings` et les workflows de revue.

## 3. Champs qu'aucun client ne lit (44)

Recherche par nom (serpent et camelCase) dans les deux `src`, types générés
exclus, puis revue manuelle des champs déclarés mais jamais lus.

### Publications (public)

| Champ | Où | Remarque |
|---|---|---|
| `cover_url` | `PublicationSummary` | déclaré dans `api.ts`, jamais lu : la couverture vient de la démo (dev) |
| `is_fallback` | `PublicationSummary`, `PublicationDetail.body` | déclaré dans les deux clients, jamais lu |
| `next_cursor`, `total` | `PublicationList` | la liste charge `limit=100`, pas de pagination API |
| `media`, `media_count`, `cover_media_id` | `PublicationDetail` | médias dégelés, non servis par le Backend |
| `publication_id`, `external_url`, `poster_media_id` | `PublicationMedia` | avec la migration média |
| `external_url`, `poster_media_id` | `PublicationMediaUpsert` | idem |

### Recherche, erreurs, langues, paramètres

| Champ | Où |
|---|---|
| `rank` | `SearchHit` (tri serveur, non affiché) |
| `correlation_id` | `Problem` |
| `is_default` | `Language` |
| `socials`, `seo_default` | `PublicSettings` |

### Médias, versions, sections

| Champ | Où |
|---|---|
| `usage_count`, `scan_status` | `MediaItem` |
| `edit_path` | `MediaUsage` |
| `max_bytes`, `max_height`, `max_duration_ms` | `MediaLimit` |
| `version_num` | `ContentVersion` |
| `config_schema` | `SectionType` |
| `poster_media_id` | `SectionVideo` |

### Redirections, utilisateurs, espace client

| Champ | Où |
|---|---|
| `old_path`, `target_path`, `status_code`, `auto_generated` | `RedirectItem` |
| `old_path`, `target_path`, `status_code` | `RedirectCreate` |
| `last_login_at` | `AdminUser` |
| `send_invitation` | `AdminUserCreate` |
| `original_name` | `ClientDocument` |

### Authentification / MFA

| Champ | Où |
|---|---|
| `recovery_code` | `AdminLoginRequest` |
| `mfa_enrollment` | `AdminLoginMfaEnrollmentRequired` |
| `totp_secret`, `otpauth_uri`, `qr_svg`, `backup_codes` | `AdminMfaEnrollment` |
| `recovery_codes` | `RecoveryCodes` |
| `mfa_enrollment_required` | `AdminSessionUser` |

## 4. Méthode et limites

- Les routes sont vérifiées sur les littéraux (`/admin/...`, `/v1/...`) ; une
  route construite par concaténation dynamique échapperait au contrôle.
- Les champs sont vérifiés par nom, types générés exclus. Un champ au nom très
  courant (`id`, `media`) n'est pas détectable ainsi : les entrées ci-dessus ont
  donc été recontrôlées à la main.
- « Déclaré dans un type sans être lu » compte comme non utilisé : c'est le cas
  de `cover_url`, `is_fallback`, `next_cursor` et de quelques champs média.
- Cette liste se réduit au fur et à mesure des écrans (Publications 3c,
  Utilisateurs, Redirections, médiathèque) ; elle ne demande aucune modification
  du contrat tant que ces écrans ne sont pas commencés.

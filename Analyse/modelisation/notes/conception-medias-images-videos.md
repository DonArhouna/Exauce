# Note de conception — images et vidéos dans les sections

> **Statut : dégelée le 2026-12-07 par le propriétaire (première mise en ligne
> avec images et 3 à 5 vidéos) ; aucune migration 0002 ni code média avant la
> mention « note validée ».** Les valeurs de §4 et §5 sont des **décisions**,
> plus des propositions, et vivent en configuration (§5.8).
> Branche `backend/main`. S'appuie sur la doc 06 (§2.6 médias), la page 10
> (matrice RBAC), la page 09 (§stockage, ClamAV) et le document des besoins
> Backoffice `Backoffice/docs/contract-needs-media.md`.

**Décisions du propriétaire (2026-11-02) — déjà intégrées :** vidéos hébergées
sur le serveur (option B) avec le champ `source` conservé pour garder les deux
voies ; deux dossiers `Images/` et `Videos/` hors dépôt, chemins relatifs en
base, noms SHA-256, sous-dossiers année/mois, racine en variable
d'environnement, volume Docker persistant, `.gitignore`, sauvegarde incluse ;
MP4 (H.264) + WebM sans transcodage, affiche obligatoire, lecture par requêtes
plage (Range) côté Nginx ; suppression physique d'un fichier uniquement quand
plus aucune référence. Reste ouvert : §10.

**Décisions du propriétaire (2026-11-20) — variantes d'images :**

- v1 = **original nettoyé** (EXIF/GPS supprimés) **+ WebP en 400, 800 et
  1 600 px de large**, générés à l'upload ; **1 200 px retiré** du jeu v1 ;
  **AVIF accepté en entrée, jamais produit** (seul WebP est encodé, §2.2).
- Chaque variante porte **`width` et `height`** (colonnes `NN`) : le `srcset`
  se construit sans CLS.
- **Logos de partenaires : PNG + WebP** en v1 ; **SVG reporté** tant qu'aucun
  nettoyage serveur fiable n'existe (le Frontend simule des SVG — écart
  assumé, à signaler).
- Le worker de publication **copie les variantes publiées** vers Nginx ; le
  HTML prérendu émet `srcset`, `width` et `height` (§7).

**Décisions du propriétaire (2026-12-07) — dégel de la tranche médias :**

- **Images** : JPEG, PNG, WebP et **AVIF** acceptés, **5 Mo**, **6 000 px** de
  plus grand côté, **SVG refusé**, EXIF supprimé ; variantes **WebP 400, 800 et
  1 600 px** (§5.1, §5.2, §2.2).
- **Vidéos** : MP4 H.264 et WebM, **250 Mo**, **15 min au plus**, **1080p**,
  **3 à 5 Mb/s conseillés et affichés dans l'interface**, affiche obligatoire,
  **aucun transcodage**, **requêtes par plage** côté Nginx, **chargement au
  clic**, **jamais de lecture automatique ni de préchargement** ; lien externe
  conservé via `source` (YouTube **nocookie**) (§4, §7).
- **Médias par publication : 20** (plafond applicatif, §4.3, §5.8).
- **RBAC** : `editor` et `admin` téléversent ; **suppression réservée à
  `admin`** ; `viewer` sans droit (§8).
- **Valeurs en configuration, pas en constantes** (§5.8) ; **aucun fichier en
  base**, seulement des chemins relatifs (§1.3).

## 1. Principes

1. **Jamais d'URL libre pour une image.** Toute image est référencée par
   `media_id` (colonnes FK ou `config` JSONB des sections). Le seul cas d'URL
   externe est la **vidéo liée** (`medias.source='external'`, §4), et elle est
   reconstruite côté serveur à partir d'un identifiant validé sur liste
   blanche — l'URL saisie par l'utilisateur n'est jamais stockée ni servie
   telle quelle.
2. **Les fichiers vivent hors du dépôt.** Deux dossiers, `Images/` et
   `Videos/`, sous une racine configurable par variable d'environnement, montée
   en volume Docker persistant (§5.7). La base ne stocke que des **chemins
   relatifs** ; les noms de fichiers sont **générés** (SHA-256), jamais ceux
   fournis par l'utilisateur.
3. **Aucun binaire en base (règle 2026-11-20).** On ne stocke **jamais** un
   fichier dans PostgreSQL : ni `bytea`, ni `BLOB`, ni base64. Seuls le chemin
   relatif (`storage_key`) et les métadonnées (SHA-256, dimensions, durée,
   MIME) sont en base. Le test `Backend/tests/test_schema_no_blobs.py` échoue
   si une colonne `LargeBinary`/`BYTEA` apparaît. Les leads v1 n'ont aucune
   pièce jointe.
4. **Zéro migration lourde ensuite.** Les nouveaux emplacements média sont des
   *données* (`section_types.config_schema`, lignes `section_types`), pas du
   DDL. Ajouter un visuel à une section existante = mise à jour d'un schéma
   JSON en base ; ajouter un type de section = une ligne de seed. La migration
   0002 ne touche que les colonnes/listes des tables médias elles-mêmes.
5. **Le serveur est l'autorité** : validation des types, des tailles, de
   l'antivirus, de la liste blanche vidéo et du texte alternatif à la
   publication. Le Backoffice affiche, il ne décide pas.

## 2. Modèle de données — migration 0002 (proposition)

### 2.1 `medias` — extension

| Colonne | Type | Changement |
|---|---|---|
| `kind` | ck | étendu : `image, pdf, document, video` |
| `source` | `VARCHAR(10)` ck `upload / external` NN déf. `upload` | **nouvelle** — `external` uniquement si `kind='video'` (ck : `source='upload' OR kind='video'`) |
| `provider` | `VARCHAR(16)` ck `youtube / vimeo` NULL | **nouvelle** — exigé si `source='external'` |
| `external_id` | `VARCHAR(64)` NULL | **nouvelle** — identifiant canonique côté fournisseur, exigé si `source='external'` |
| `storage_key` | `VARCHAR(255)` | NN **levé** pour `source='external'` (aucun fichier) ; `UNIQUE` conservé (les NULL ne collisionnent pas en PostgreSQL). Format **relatif** à la racine `MEDIA_ROOT` (variable d'environnement) : `Images/<AAAA>/<MM>/<sha256>.<ext>` ou `Videos/<AAAA>/<MM>/<sha256>.<ext>` — chemin absolu jamais stocké ni exposé (§5.7) |
| `checksum` | `VARCHAR(64)` | NN **levé** pour `source='external'` ; sinon SHA-256 **après** nettoyage EXIF (§6) |
| `width`, `height` | `SMALLINT` NULL | **nouvelles** — dimensions d'origine (image : à l'upload ; vidéo externe : relevées à la création) |
| `duration_ms` | `INTEGER` NULL | **nouvelle** — ck : non NULL ⇒ `kind='video'` |
| `poster_media_id` | `UUID` FK `medias` **RESTRICT** NULL | **nouvelle** — affiche de la vidéo, obligatoire à la publication (§4) |
| `scan_status` | ck `pending / clean / infected` NN déf. `pending` | **nouvelle** — scan ClamAV synchrone (images, PDF) ou différé (grosses vidéos, page 09) ; publication exigée `clean` |

Contraintes conservées : `status ck active/replaced/deleted`, `replaced_by`,
`uploaded_by`, `uq storage_key`. **FK `RESTRICT` partout** (cohérent §3/§4 ;
voir §10 l'écart du §7 à corriger dans le doc).

### 2.2 `media_variants` — extension

- `format` ck étendu : `webp, jpg, avif` — l'AVIF est **reporté en v2**
  (décision 2026-11-20) : la contrainte l'accepte déjà pour éviter une seconde
  migration, mais **seul WebP est encodé en v1**.
- Chaque variante porte **`width` et `height`** (`SMALLINT NN`) : le `srcset`
  se construit sans CLS.
- Jeu de largeurs **v1 : 400 / 800 / 1 600 px** de large (décision
  2026-11-20 ; **1 200 px retiré**). Une image d'origine plus petite n'est pas
  agrandie ; l'original nettoyé est conservé tel quel.
- **Logos de partenaires** : **PNG + WebP** en v1 ; SVG refusé (§6).

### 2.3 `media_subtitles` — nouvelle table (VTT)

`id PK`, `media_id FK medias CASCADE`, `lang FK languages RESTRICT`,
`storage_key NN UQ`, `size_bytes`, `created_at`, **uq `(media_id, lang)`**.
Un fichier WebVTT par vidéo et par langue, passé par le même pipeline que les
images (en-tête `WEBVTT`, taille ≤ 100 Ko, ClamAV).

### 2.4 Traductions (`entity_translations`, `entity_type='media'`)

Déjà supporté par le registre (`EntityType.MEDIA`). Champs de `data` :

| Champ | Langue | Règle |
|---|---|---|
| `alt` | par langue | **obligatoire pour une image non décorative** dans toutes les langues publiées — contrôle à la publication (§3) |
| `caption` | par langue | optionnel |
| `transcript` | par langue | optionnel — transcription textuelle (vidéo) |

Les sous-titres VTT restent des fichiers (§2.3), pas du texte en base.

### 2.5 `media_refs` — journal inchangé, rôle précisé

Écriture transactionnelle de **toutes** les références (colonnes FK *et*
emplacements du `config` JSONB des sections). Deux usages :

1. `GET /admin/media/{id}` → `usages[]` + `usage_count` (besoin P1 Backoffice ;
   explique le `409` de suppression) ;
2. garde de suppression pour les références JSONB, qui n'ont **pas** de FK.

Les FK `RESTRICT` sur colonnes (`og_media_id`, `icon_media_id`,
`cover_media_id`, `offices.media_id`, `team_members.media_id`,
`poster_media_id`) restent le filet de sécurité de dernier rang.

## 3. Sections : blocs média et emplacements optionnels

### 3.1 Trois types de section génériques (lignes `section_types`, seed)

| `code` | `config_schema` (JSON Schema 2020-12) |
|---|---|
| `media` | `media_id` (uuid), `decorative` (bool), `layout` (enum `inline/full_width`) |
| `gallery` | `items[]` : `media_id`, `decorative`, `order` — **20 au plus**, même plafond qu'une publication (§4.3, §5.8) |
| `video` | `media_id` (vidéo), `poster_media_id?`, `autoplay` (false imposé ; lecteur monté au clic, §7) |

Les textes traduits (titre, intro) passent par `translation_schema` +
`entity_translations`, comme les autres sections.

### 3.2 Emplacements média optionnels dans les sections existantes

Chaque `section_types.config_schema` existant gagne des propriétés **optionnelles**
(ex. `hero.media_id`, `about_preview.media_id`, `founder_card` → déjà couvert
par la colonne `team_members.media_id`). Écriture dans `config_schema` :
**donnée, pas de DDL** (principe 2). La validation `config` par le schéma de la
section reste en place ; toute propriété inconnue est rejetée.

### 3.3 Règle de publication (autorité serveur)

Une section dont une image **non décorative** n'a pas d'`alt` dans toutes les
langues publiées bloque la publication : code `SECTION_MEDIA_ALT_MISSING`,
`errors[]` avec `field = sections[].config.<chemin>.alt.<lang>` (besoin
Backoffice §3). Le décoratif (`decorative=true`) impose `alt=""` explicite en
génération SSG, pas en base.

## 4. Vidéos — option B retenue (hébergées) : coût et taille maximale

> **Décision du propriétaire (2026-11-02) : les vidéos sont hébergées sur le
> serveur (option B).** Le champ `source` (`upload` / `external`) est conservé
> dans 0002 : rester ou basculer sur une vidéo liée (YouTube/Vimeo) plus tard
> reste possible **sans DDL**. Tranche dégelée le 2026-12-07 ; aucune migration
> 0002 ni code média avant la mention « note validée ».

Règles de phase 1 (actées) :

- **MP4 (H.264) et WebM** uniquement, formats de la liste fermée (§5.2).
- **250 Mo, 15 min au plus, 1080p au plus** (décision 2026-12-07) ;
  **3 à 5 Mb/s conseillés**, valeur **affichée dans l'interface** de
  téléversement — indication, pas de contrôle de débit (§4.3, §5.8).
- **Pas de transcodage** : un fichier, une qualité ; ni variantes, ni bitrate
  adaptatif (HLS/DASH hors périmètre).
- **Affiche obligatoire** (`poster_media_id` exigé à la publication) : image
  téléversée manuellement — extraction automatique (ffmpeg) hors phase 1.
- **Lecture par requêtes plage** : Nginx sert la vidéo avec
  `Accept-Ranges: bytes` (module `mp4` activé pour la délimitation de début),
  ce qui permet la barre de progression et les sauts sans re-télécharger le
  fichier (§7).
- **Stockage** : racine `MEDIA_ROOT` (variable d'environnement) sur volume
  Docker persistant hors dépôt (§5.7) ; la base ne stocke que le chemin
  relatif `Videos/<AAAA>/<MM>/<sha256>.<ext>`.

### 4.1 Coût disque — cas demandé : 5 vidéos de 250 Mo

Fichier unique 1080p H.264 ≈ 5 Mb/s ⇒ **≈ 2,25 Go/heure** (37,5 Mo/min) ;
à 3 Mb/s ⇒ ≈ 1,35 Go/heure. Posters et sous-titres négligeables (< 1 %).

| Jeu | Volume | Avec sauvegarde (×2) |
|---|---|---|
| **5 vidéos au plafond (250 Mo)** | **1,25 Go** | **2,5 Go** |
| 5 vidéos réalistes (3–5 min, 3–5 Mb/s : 67–188 Mo pièce) | 0,34 – 0,94 Go | 0,7 – 1,9 Go |
| 3 vidéos au plafond | 0,75 Go | 1,5 Go |

S'y ajoutent les **images** : 20 par publication (§4.3), 13 publications de
démonstration au plus ⇒ 260 originaux au plafond de 5 Mo = **1,3 Go**
(réaliste ≈ 0,3 Go) et leurs variantes WebP ≈ 6 Mo par publication
(≈ 80 Mo pour 13). **Ordre de grandeur de la première mise en ligne : 1,5 à
3 Go de volume, 3 à 6 Go avec sauvegarde.**

Extension ultérieure : 10 → 5–23 Go, 50 → 25–115 Go, 100 → 50–230 Go selon la
durée moyenne (×2 avec sauvegarde).

### 4.2 Coût bande passante (sortie serveur)

≈ **1,4 Go par heure de visionnage** en 1080p (~3,3 Mb/s moyens ; les
requêtes plage évitent les re-téléchargements complets lors des sauts).

| Visionnage mensuel | Sortie mensuelle | Repère par vidéo |
|---|---|---|
| 10 h/mois | ≈ 14 Go | |
| 50 h/mois | ≈ 70 Go | |
| 100 h/mois | ≈ 140 Go | 3 min vue 100 fois/mois ≈ 4,5 Go |

Une vidéo de 250 Mo vue 100 fois par mois = **25 Go** ; les 5 vidéos =
**125 Go/mois**. À rapprocher du forfait hébergeur (souvent « illimité
raisonnable » ou facturé au Go) — chiffres à confirmer avec le forfait.

### 4.3 Limites actées (2026-12-07)

| Limite | Valeur | Rejet |
|---|---|---|
| Taille d'une vidéo | **250 Mo** | `413 TOO_LARGE` |
| Durée | **15 min au plus** | `422 VIDEO_TOO_LONG` |
| Hauteur | **1080 px au plus** | `422 VIDEO_TOO_TALL` |
| Débit conseillé | **3 à 5 Mb/s** | aucun rejet : indication d'interface |
| Taille d'une image | 5 Mo | `413 TOO_LARGE` |
| Dimension d'une image | 6 000 px (plus grand côté) | `422 IMAGE_TOO_LARGE` |
| Un fichier VTT | 100 Ko | `422 VTT_INVALID` |
| Médias par publication | **20** | `422 MEDIA_LIMIT_REACHED` |

**Arithmétique à connaître** : 250 Mo à 5 Mb/s = 6 min 40 s, à 3 Mb/s =
11 min. **250 Mo et 15 min ne tiennent ensemble qu'à ≈ 2,2 Mb/s** ; une vidéo
de 15 min à 3–5 Mb/s pèse 340–560 Mo. Question §10-Q9 : relever le plafond
(≈ 600 Mo) ou garder 250 Mo en sachant que la durée utile est 6–11 min.

**Affiche** : `poster_media_id` — obligatoire, téléversée manuellement (pas
d'extraction ffmpeg en phase 1) ; le poster suit le pipeline images (§5),
chemin relatif `Images/…`.

## 5. Pipeline d'images à l'upload (phase 1)

Étapes, dans l'ordre, en une transaction de métadonnées + fichiers :

1. **Limites** (configuration §5.8, jamais de constantes) : image ≤ **5 Mo**
   et **6 000 px** de plus grand côté ; vidéo ≤ **250 Mo**, **15 min**,
   **1080 px** de haut (§4.3) ; VTT ≤ 100 Ko. Corps de requête streaming,
   jamais en mémoire complète.
2. **Magic bytes** : type réel via libmagic confronté à la **liste fermée**
   `image/jpeg, image/png, image/webp, image/avif`, `video/mp4, video/webm`
   (vidéos hébergées, option B actée), `application/pdf` inchangé.
   L'extension de fichier ne fait foi pour rien. **AVIF accepté en entrée**
   (2026-12-07) : il est nettoyé puis **décodé en WebP** pour les variantes,
   aucun AVIF n'est produit en v1 ; `image/svg+xml` reste absent de la liste
   (`415 MIME_NOT_ALLOWED`, §6).
3. **ClamAV** : scan à l'upload ; échec ⇒ rejet `415` + alerte (page 09).
   Images/PDF en synchrone ; grosses vidéos en différé via `scan_status`
   (§2.1) — publication bloquée tant que `clean`.
4. **EXIF** : suppression systématique des métadonnées **dont le GPS**, avant
   calcul du `checksum` (le hash porte sur le fichier nettoyé → la dédup est
   stable).
5. **Dédup SHA-256** : index unique partiel `(checksum) WHERE status='active'`.
   Un fichier déjà présent renvoie le média existant (`deduplicated: true` en
   réponse, §8) — voir §10-Q5 (partage de l'`alt`).
6. **Variantes** : WebP **400 / 800 / 1 600 px** (§2.2) généré à l'upload ;
   AVIF en v2 ; échec de conversion ⇒ log + retry, jamais de rejet du fichier
   d'origine (SC-803).
7. **Stockage — décisions 2026-11-02 (§5.7)** :
   - **Racine** : variable d'environnement `MEDIA_ROOT`, montée en **volume
     Docker persistant** (docker-compose) ; dossier **hors dépôt** — jamais
     de fichier média versionné dans Git.
   - **Arborescence** : deux dossiers de premier niveau **`Images/`** et
     **`Videos/`**, puis sous-dossiers **année/mois** de téléversement
     (`<AAAA>/<MM>`) — la base ne stocke que ce **chemin relatif**
     (`storage_key`, §2.1), le chemin absolu n'est ni stocké ni exposé.
   - **Noms générés** : `sha256` du fichier nettoyé (§5.4), jamais le nom
     fourni par l'utilisateur ; variantes `<sha256>_<largeur>.<fmt>` dans le
     même dossier. La clé porte l'empreinte ⇒ noms « à empreinte » pour le
     cache (§7).
   - **`.gitignore`** : filet de sécurité (`Images/`, `Videos/`, `media/`,
     `*.mp4`, `*.webm`) au cas où un développeur pointerait `MEDIA_ROOT`
     dans le dépôt en local — les dossiers de production restent hors
     dépôt.
   - **Sauvegarde** : le volume est **inclus dans la sauvegarde** du serveur
     (même plan que la base, §09 stockage) — sans lui, restauration du site
     sans médias. Volume chiffré à §4.1 : 1,25 Go de vidéos au plafond.

### 5.8 Valeurs en configuration (jamais en constantes)

Décision 2026-12-07 : toutes les limites et listes ci-dessus sont lues dans
l'environnement ; `GET /admin/media/limits` les renvoie au Backoffice, qui les
affiche (taille, durée, débit conseillé) et refuse l'envoi avant la requête.

| Variable | Défaut proposé | Rôle |
|---|---|---|
| `MEDIA_ROOT` | hors dépôt | racine des deux dossiers (§5.7) |
| `MEDIA_MAX_IMAGE_BYTES` | `5242880` | 5 Mo |
| `MEDIA_IMAGE_MAX_PX` | `6000` | plus grand côté |
| `MEDIA_IMAGE_MIME_ALLOWED` | `image/jpeg,image/png,image/webp,image/avif` | liste fermée, SVG absent |
| `MEDIA_VARIANT_WIDTHS` | `400,800,1600` | variantes WebP |
| `MEDIA_MAX_VIDEO_BYTES` | `262144000` | 250 Mo |
| `MEDIA_VIDEO_MAX_DURATION_S` | `900` | 15 min |
| `MEDIA_VIDEO_MAX_HEIGHT` | `1080` | 1080p |
| `MEDIA_VIDEO_BITRATE_HINT_MBPS` | `3,5` | indication affichée seulement |
| `MEDIA_VIDEO_MIME_ALLOWED` | `video/mp4,video/webm` | liste fermée |
| `MEDIA_MAX_PER_PUBLICATION` | `20` | plafond de la galerie |

`.env.example` porte les noms et les défauts ; aucune valeur de production
n'est écrite dans le dépôt.

## 6. Sécurité

- **SVG : refus total en phase 1** (absent de la liste fermée) — aucun
  nettoyage à risque. Réintroduction éventuelle = filtre serveur dédié, hors
  périmètre (§10-Q6).
- **MIME en liste fermée** (§5.2), vérifié sur les octets réels.
- **CSP** (site prérendu Nginx + back-office) :
  `frame-src https://www.youtube-nocookie.com https://player.vimeo.com`
  (voie `source='external'` conservée) ; `img-src 'self' data:` ;
  `media-src 'self'` (vidéos hébergées). Aucun domaine tiers
  en `default-src`.
- **URLs externes** : seules les vidéos, via `provider`+`external_id` validés
  (regex d'identifiant + domaine reconstruit depuis la liste blanche) ; toute
  autre URL externe dans un champ de contenu est rejetée à la validation.
- Téléversement : permission `media:create` + CSRF (règle générale), limites
  de taille et de dimensions côté serveur, antivirus (page 09).

## 7. Publication SSG

- Le worker, à chaque parution, copie vers `static-releases` **uniquement les
  médias référencés par du contenu publié** (via `media_refs`), en conservant
  l'arborescence relative sous `/media/` (ex.
  `/media/Images/2026/11/<sha256>.jpg`, `/media/Videos/2026/11/<sha256>.mp4`,
  variantes dans le même dossier). Noms à empreinte ⇒
  `Cache-Control: public, max-age=31536000, immutable` ; purge = suppression
  des anciennes releases, jamais de réécriture en place.
- **Conséquence du dégel** : une release porte désormais jusqu'à 1,25 Go de
  vidéos plus les images. La copie se fait en **liens durs** (ou `rsync
  --link-dest`) quand `MEDIA_ROOT` est sur le même volume, sinon en
  **incrémental** (seuls les fichiers absents sont copiés) ; jamais de
  duplication complète par release. Aucun transcodage : le worker vérifie la
  présence de l'affiche, la présence du fichier et copie.
- Le HTML émis porte **`width`/`height`** (origine ou variante) pour zéro CLS,
  **`loading="lazy"`** sauf image LCP de première section
  (`loading="eager" fetchpriority="high"`), et **`srcset`/`sizes`** + `<picture>`
  **WebP → original** en v1 (AVIF ajouté en v2).
- Vidéo hébergée (option B), **chargement au clic (décision 2026-12-07)** :
  le HTML ne porte qu'une **affiche** et un bouton ; au clic, le lecteur est
  monté (`<video controls preload="none" poster="/media/Images/…">` avec
  `<source>` MP4 + WebM) et la lecture démarre depuis ce geste. **Jamais
  d'attribut `autoplay`, jamais de `preload` autre que `none`** : aucun octet
  de vidéo avant le clic. Nginx sert le fichier avec `Accept-Ranges: bytes`
  (progression et sauts sans re-téléchargement) ; sans JavaScript : lien
  direct de téléchargement. La voie externe (`source='external'`) reste :
  affiche locale + clic qui injecte l'iframe **YouTube nocookie** (aucun tiers
  avant le clic).
- Back-office : aperçus servis par l'API en **URL signée courte** (page 09,
  « stockage hors webroot »), pas par Nginx statique.

### 7.1 Ce que le dégel change pour Nginx

| Réglage | Valeur | Pourquoi |
|---|---|---|
| `client_max_body_size` | **260m sur la route d'upload seulement** | 250 Mo + marge ; au défaut de 1 Mo, Nginx renvoie `413` avant l'API et le message d'erreur du contrat n'est jamais atteint |
| `proxy_request_buffering off` | route d'upload | 250 Mo écrits en flux vers l'API, pas recopiés dans un fichier temporaire Nginx |
| `proxy_read_timeout` / `proxy_send_timeout` | 120 s et plus | un envoi de 250 Mo sur un lien lent dépasse les 60 s par défaut |
| `location /media/` | `try_files $uri =404; autoindex off;` | seuls les fichiers publiés sont servis, pas de listing |
| En-têtes | `Accept-Ranges: bytes` (natif), `Cache-Control: public, max-age=31536000, immutable` sur les noms à empreinte | progression et sauts en `206`, cache long |
| `gzip` | **désactivé** sur `mp4`/`webm`/images déjà compressées | recompresser un MP4 coûte du CPU pour rien |
| `sendfile on; tcp_nopush on;` | serveur | gros fichiers statiques sans copie inutile |

Le volume média n'est **pas** monté sous la racine web : Nginx ne sert que ce que le worker a publié sous `/media/`. Un média dépublié disparaît de la release suivante.

## 8. RBAC et suppression

| Geste | Permission (registre page 10, inchangé) | Rôles (décision 2026-12-07) |
|---|---|---|
| Téléverser | `media, create, default` | `editor`, `admin` |
| Remplacer / renommer | `media, edit, default` | `editor`, `admin` |
| Supprimer | `media, delete, default` | **`admin` seulement** |
| Consulter | `media, view, default` | `viewer` **sans aucun droit média** |

La matrice existante (doc 06 §16 : `editor` a `media` sans `delete média`,
`viewer` n'a aucune permission) **satisfait déjà** cette décision : **aucun
ajout au registre de permissions**, seulement le `403` de
`DELETE /admin/media/{id}` pour `editor` à couvrir par un test.

- **Suppression d'un média référencé ⇒ refus `409 MEDIA_IN_USE`** avec
  `errors[]` listant les usages : contrôle applicatif sur `media_refs` +
  FK `RESTRICT` sur colonnes (§2.5). **La FK `RESTRICT` est conservée** (§10).
- **Suppression physique du fichier** : uniquement quand **plus aucune
  référence ne subsiste** — `media_refs` vide, aucune FK colonne ne pointe
  vers le média (le refus `409` + `RESTRICT` garantit ce point), posters et
  sous-titres du média eux-mêmes non référencés. Ordre : `status='deleted'`
  en base (ligne conservée, journal lisible) **puis**, dans un second temps
  explicite confirmé dans le back-office, purge des variantes/sous-titres et
  `unlink` du fichier et du poster. Les variantes d'un fichier remplacé
  suivent la même règle (ancien fichier ⇒ zéro référence après remplacement).
- Remplacement : même `media_id`, mêmes références, nouveau fichier +
  variantes régénérés (`POST /admin/media/{id}/replace`, §9).
- Qui a ces rôles : matrice page 10 → `editor` et `admin`, suppression `admin`
  seule — **confirmé par le propriétaire le 2026-12-07 (§10-Q4 close)**.

## 9. Contrat OpenAPI — liste précise des changements

> Processus (décision 2026-11-02) : cette liste est **intégrée à la seule PR
> de contrat coordonnée** (mapping `entity_type` → module, `csrfHeader`,
> besoins média P1, besoins de l'arbre des services) — **un seul commit**,
> porté par l'équipe Backoffice, relu par le Backend puis fusionné. Aucune PR
> parallèle, aucun changement silencieux.

1. **`MediaItem`** : + `source`, `provider`, `external_id`, `width`, `height`,
   `duration_ms`, `poster_media_id`, `scan_status`, `usage_count`, `usages[]`
   (`entity_type`, `entity_id`, `title`, `edit_path`), `variants[]`
   (`format`, `width`, `height`, `url`), `subtitles[]` (`lang`, `url`) ;
   `alt`/`caption` deviennent des objets par langue quand `all_langs=true`
   (paramètre existant, réutilisé).
2. **`GET /admin/media`** : + `created_from`, `created_to`,
   `usage ∈ used|unused`, `sort ∈ created_at|-created_at`.
3. **`POST /admin/media/upload`** : + `kind ∈ …|video` ; + champ `poster`
   (optionnel à l'upload, **exigé pour une vidéo à la publication**, §4) ;
   seuils documentés (§4.3) : image **5 Mo / 6 000 px**, vidéo **250 Mo /
   15 min / 1080p**, VTT 100 Ko, **20 médias par publication** ; sous-codes
   d'erreur dans `Problem.errors[]` : `MIME_NOT_ALLOWED`, `TOO_LARGE`,
   `INFECTED`, `VIDEO_TOO_LONG`, `VIDEO_TOO_TALL`, `IMAGE_TOO_LARGE`,
   `MEDIA_LIMIT_REACHED` ; + `deduplicated` dans la réponse.
4. **`POST /admin/media/{id}/replace`** (nouveau) : multipart, même id,
   `200 MediaItem` ; `x-permission: [media, edit, default]` ; mêmes codes
   d'erreur que l'upload.
5. **`POST /admin/media/external`** (nouveau) : création de vidéo liée
   `{provider, video_id}` (+ affiche téléchargée serveur) ;
   `422 VIDEO_PROVIDER_NOT_ALLOWED` si hors liste blanche ;
   `x-permission: [media, create, default]`.
6. **`PATCH /admin/media/{id}`** (nouveau, P2) : métadonnées mineures ;
   `x-permission: [media, edit, default]`.
7. **Sous-titres** : `POST /admin/media/{id}/subtitles/{lang}` (VTT) → `201` ;
   `DELETE …` → `204` ; `422 VTT_INVALID` (en-tête/taille) ;
   `x-permission: [media, edit, default]`.
8. **`PUT /admin/content/media/{id}/translation/{lang}`** (existant) :
   documenter `alt`, `caption`, `transcript` dans `data` ; `alt` exigé à la
   publication, pas à l'écriture du brouillon.
9. **Publication** : `422 SECTION_MEDIA_ALT_MISSING` + `errors[]`
   (`field = sections[].config.<chemin>.alt.<lang>`) sur l'endpoint de
   publication (§3.3) ; idem pour l'affiche de vidéo manquante :
   `422 SECTION_VIDEO_POSTER_MISSING`
   (`field = sections[].config.poster_media_id`, §4).
10. **Schémas de section** : `SectionMedia`, `SectionGallery`, `SectionVideo`
    référencés par `SectionUpsert.config` ; `section_type` documenté avec
    `media | gallery | video` (besoins Backoffice §3).
11. **Enum `Problem.code`** : + `MEDIA_IN_USE`, `VIDEO_PROVIDER_NOT_ALLOWED`,
    `SECTION_MEDIA_ALT_MISSING`, `SECTION_VIDEO_POSTER_MISSING`,
    `MEDIA_LIMIT_REACHED`, `VIDEO_TOO_LONG`, `VIDEO_TOO_TALL`,
    `IMAGE_TOO_LARGE`.
12. **`GET /admin/media/limits`** (existe au contrat, valeur en dur
    aujourd'hui, lu par aucun client) : renvoie les valeurs configurées de
    §5.8 (`max_image_bytes`, `image_max_px`, `mime_allowed[]`,
    `variant_widths[]`, `max_video_bytes`, `video_max_duration_s`,
    `video_max_height`, `video_bitrate_hint_mbps`, `max_per_publication`) ;
    c'est la source unique de l'interface de téléversement.
13. **Aucun endpoint public média** : le site public est prérendu, les
    fichiers sont servis par Nginx (§7) — rien à ajouter sur `/api/v1` public.

## 10. Questions ouvertes (propriétaire)

| # | Question | Éléments de décision |
|---|---|---|
| **Q1** | ~~Vidéos hébergées ou liées ?~~ **Actée le 2026-11-02 : option B, hébergées sur le serveur** | Coûts chiffrés §4.1/§4.2 ; `source` conservé dans 0002 ⇒ la voie « lien externe » reste possible sans DDL. |
| **Q2** | **Quelles sections portent un média en phase 1 ?** | Types `media/gallery/video` disponibles partout ; galerie plafonnée à **20** (décision 2026-12-07) ; reste à dire quelles sections reçoivent un visuel en v1. |
| **Q3** | ~~Tailles maximales ?~~ **Actée le 2026-12-07 : vidéo 250 Mo / 15 min / 1080p ; image 5 Mo / 6 000 px ; VTT 100 Ko ; 20 médias par publication** | Tableau §4.3. Reste la tension 250 Mo ↔ 15 min (Q9). |
| **Q4** | ~~Qui téléverse / remplace / supprime ?~~ **Actée le 2026-12-07 : `editor` et `admin` téléversent, suppression `admin` seule, `viewer` sans droit** | La matrice page 10 suffit, aucune permission à ajouter (§8). |
| **Q5** | **Dédup : alt partagé ?** | Un même fichier remonte la ligne existante : l'`alt` devient commun aux deux usages. Acceptable, ou dédup au seul niveau fichier (plus complexe) ? |
| **Q6** | ~~SVG ?~~ **Actée le 2026-11-20 : refusé en v1, y compris pour les logos de partenaires (PNG + WebP)** | Le Frontend simule des SVG : écart assumé jusqu'à un nettoyage serveur fiable. |
| **Q7** | ~~AVIF ?~~ **Actée le 2026-11-20 (aucune variante AVIF en v1) ; complétée le 2026-12-07 : AVIF accepté en entrée** | Décodé puis encodé en WebP ; aucun AVIF produit. La contrainte `format` accepte déjà `avif` si v2 l'active. |
| **Q8** | ~~Combien de vidéos, et pour quelle durée ?~~ **Actée le 2026-12-07 : 3 à 5 vidéos de 3 min ou plus pour la première mise en ligne** | Chiffrage §4.1 : 1,25 Go au plafond de 250 Mo pièce, 2,5 Go avec sauvegarde. |
| **Q9** | **250 Mo et 15 min sont incompatibles à 3–5 Mb/s** | 250 Mo = 6 min 40 s à 5 Mb/s, 11 min à 3 Mb/s. Relever le plafond à ≈ 600 Mo pour tenir 15 min, ou garder 250 Mo et documenter 6–11 min ? |
| **Q10** | **Mesure serveur de la durée et de la hauteur** | `ffprobe` en **lecture seule** dans l'image de l'API (aucun transcodage) : acceptable ? Sans lui, ni la durée ni le 1080p ne sont vérifiables côté serveur, sauf à croire le client — contraire au principe 5. |
| **Q11** | **Sauvegarde du volume média** | Même plan que la base (quotidien, rétention) ou incrémental séparé ? 1,25 Go de vidéos changent peu : une copie complète quotidienne coûte 2,5 Go de stockage de sauvegarde. |
| **Q12** | **Clic sur une vidéo : un temps ou deux ?** | Proposition : un seul clic monte le lecteur **et** lance la lecture (geste utilisateur, donc pas d'autoplay) ; variante : clic 1 = lecteur, clic 2 = lecture. |

## 11. Écarts documentaires connus (correction du doc, pas du schéma)

- **Doc 06 §7 (DDL illustratif)** : `og_media_id`, `offices.media_id`,
  `team_members.media_id` y sont en `ON DELETE SET NULL`, alors que §3/§4
  imposent **RESTRICT**. Le schéma (migration 0001) applique RESTRICT, comme
  décidé ; **le §7 doit être corrigé**.
- **EF-803** ne citait que WebP ; l'AVIF, **accepté en entrée et non produit en
  v1**, vient de cette note (Q7).
- Décision **ENF-701** (rollover d'audit levant l'append-only) : tracée,
  arbitrage Sprint 4 — hors périmètre de cette note.

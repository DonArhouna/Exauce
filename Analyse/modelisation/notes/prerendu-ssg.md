# Prérendu (SSG) — état et conditions

Date : 2026-12-07. Note d'analyse ; **rien n'est implémenté** dans cette
tranche (décision Q-107 option A actée, exécution à valider).

## Où en est le site aujourd'hui

- Le Frontend est une **SPA Vite** : `index.html` ne contient qu'un `<div
  id="root">` et le chargement du bundle. Toutes les balises `<title>`,
  `meta description`, Open Graph et `hreflang` sont posées à l'exécution par
  `src/lib/seo.ts` (`usePageSeo`, `BreadcrumbJsonLd`).
- Les contenus viennent de l'API à chaque visite (`fetchPage`, `/publications`,
  `/services-tree`…), avec repli local pour certains référentiels. La réponse
  HTML initiale ne contient donc **aucun texte éditorial**.
- Le Backend expose déjà `GET /sitemap.xml`, `robots.txt` et l'ensemble des
  routes publiques nécessaires. Les jobs de publication
  (`/admin/publication-jobs`, `/admin/publication-status`) existent mais ne
  déclenchent aucun build.
- Conséquence : un robot sans JavaScript, un aperçu de lien social ou un
  crawler d'IA voit un titre générique et aucune description. Google exécute
  JavaScript, mais l'indexation est plus lente et les aperçus sociaux restent
  vides.

## Ce qu'il faudrait pour des balises visibles sans JavaScript

1. **Un rendu serveur ou un prérendu au build.** Deux voies :
   - **SSG au build** (option A de Q-107) : générer, pour chaque page et chaque
     langue, un HTML complet (11 pages × 2 langues, plus les publications et
     les domaines de services) à partir des réponses de l'API, avec `<title>`,
     `meta`, Open Graph, JSON-LD et `hreflang` déjà présents.
   - **SSR à la demande** : un serveur Node rend chaque route ; plus lourd à
     héberger, inutile pour un site dont le contenu change à la publication.
2. **Déclencher le build à la publication.** Le job de publication doit appeler
   un webhook de build (ou un build planifié) après l'étape « publish » : sans
   cela, le HTML prérendu reste en retard sur l'API.
3. **Une source unique de vérité SEO.** Aujourd'hui `usePageSeo` et les
   réponses API peuvent diverger. Le prérendu doit lire les mêmes champs
   (`seo_title`, `seo_description`, `slugs`) que le client, et le client ne doit
   plus les réécrire au chargement (ou seulement pour les navigations internes).
4. **Un sitemap unique.** Supprimer `Frontend/public/sitemap.xml` statique et
   servir la route dynamique du Backend (ou la figer au build depuis la même
   source).
5. **Les redirections 301.** Un prérendu fige les URL : chaque ancien slug doit
   être servi en 301 par l'hébergeur (ou par un petit serveur) à partir de la
   table `redirects` — sinon les anciennes URL prérendues disparaissent.

## Ce que cela change pour l'hébergement

- Aujourd'hui : un simple hébergement statique suffit (fichiers `dist/`), l'API
  étant appelée en direct depuis le navigateur avec CORS explicite.
- Avec le prérendu : il faut **un build dans la chaîne de publication** (accès à
  l'API au moment du build, donc réseau et secrets côté CI) et **un serveur qui
  sert les fichiers prérendus avec les bonnes redirections** (Nginx, ou un
  hébergeur statique qui gère les règles de rewrite et les 301).
- Les cookies de session du Backoffice ne changent pas : l'administration reste
  une SPA sur son sous-domaine (`admin.exauceac.com`), seuls le site public et
  ses métadonnées sont prérendus.
- Coût : un build par publication (ou planifié), et un stockage des pages
  générées. Aucun serveur Node permanent n'est nécessaire pour l'option A.

## Décision attendue

Confirmer l'option A (SSG au build déclenché par la publication), le mode de
déclenchement (webhook depuis le job de publication ou cron) et l'hébergeur
capable de servir les 301. Sans cette confirmation, le site reste une SPA : il
fonctionne, mais les balises SEO ne sont pas dans le HTML initial.

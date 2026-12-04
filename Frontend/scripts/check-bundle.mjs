import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

/**
 * Garde du bundle : aucune donnée de démonstration en production.
 *
 * Publications et partenaires de démo ne sont chargés qu'en développement
 * (`loadDemoPublications` / `loadDemoPartners`, derrière `import.meta.env.DEV`)
 * et les pages affichent un état d'erreur quand l'API est injoignable. Cette
 * vérification échoue si le bundle livré contient encore un slug de publication
 * ou un nom de partenaire fictif — même garde que `check-bundle.mjs` du
 * Backoffice pour les mots de passe du mock.
 */

const root = fileURLToPath(new URL('..', import.meta.url));
const dist = join(root, 'dist');
const source = readFileSync(join(root, 'src/data/publications.demo.ts'), 'utf8');

// Chaque publication de démonstration déclare ses deux slugs : marque stable,
// indépendante des textes éditoriaux.
const slugs = [
  ...source.matchAll(/slug:\s*\{\s*fr:\s*'([^']+)',\s*en:\s*'([^']+)'\s*\}/g),
].flatMap((match) => [match[1], match[2]]);

if (slugs.length === 0) {
  throw new Error('Aucun slug de publication de démonstration trouvé dans le module de démo.');
}

function filesUnder(directory) {
  return readdirSync(directory).flatMap((name) => {
    const path = join(directory, name);
    return statSync(path).isDirectory() ? filesUnder(path) : [path];
  });
}

// Partenaires fictifs : le nom est la marque stable du module de démo.
const partnerSource = readFileSync(join(root, 'src/data/partners.demo.ts'), 'utf8');
const partnerNames = [
  ...partnerSource.matchAll(/name:\s*'([^']+)'/g),
].map((match) => match[1]);

if (partnerNames.length === 0) {
  throw new Error('Aucun nom de partenaire de démonstration trouvé dans le module de démo.');
}

const bundle = filesUnder(dist)
  .filter((path) => /\.(js|html|css)$/.test(path))
  .map((path) => readFileSync(path, 'utf8'))
  .join('\n');

const leaked = slugs.filter((slug) => bundle.includes(slug));
if (leaked.length > 0) {
  throw new Error(
    `Bundle de production : ${leaked.length} slug(s) de publication de démonstration présent(s) (${leaked
      .slice(0, 3)
      .join(', ')}…).`,
  );
}

const leakedPartners = partnerNames.filter((name) => bundle.includes(name));
if (leakedPartners.length > 0) {
  throw new Error(
    `Bundle de production : ${leakedPartners.length} nom(s) de partenaire de démonstration présent(s) (${leakedPartners
      .slice(0, 3)
      .join(', ')}…).`,
  );
}

console.log(
  `Bundle de production vérifié : ${slugs.length} slugs de publication et ${partnerNames.length} noms de partenaire de démonstration absents.`,
);

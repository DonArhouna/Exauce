#!/usr/bin/env node
/**
 * Compteur unique contrat ↔ implémentations ↔ clients — source des rapports.
 *
 * Usage : node scripts/content-coverage.mjs [--json]
 *
 * Six définitions (aucune ambiguïté entre rapports) :
 *
 * 1. Route du contrat — chemin déclaré sous `paths:` de
 *    `Analyse/modelisation/docs/openapi.yaml`. Une route peut porter plusieurs
 *    opérations (GET, POST…), comptées à part. Les paramètres de chemin sont
 *    normalisés en `{}`.
 * 2. Opération du contrat — couple (méthode HTTP, route). `124 opérations sur
 *    103 routes` signifie donc 124 couples, pas 124 chemins distincts.
 * 3. Opération implémentée — couple exposé par un routeur FastAPI : préfixe
 *    `APIRouter(prefix="…")` + chemin du décorateur `@router.<méthode>("…")`.
 *    Les routeurs sont montés sous `/api/v1`, préfixe absent du contrat.
 * 4. Route sans client — route du contrat qu'aucun littéral d'URL des `src` du
 *    Frontend et du Backoffice ne référence, directement (`'/admin/settings'`,
 *    `'/publications'`) ou en gabarit (`/admin/settings/${…}`). Les types
 *    générés et le mock de développement sont exclus : un type peut nommer une
 *    route sans l'appeler. C'est une mesure de **route**, pas d'opération.
 * 5. Champ non lu — propriété de premier niveau d'un schéma de
 *    `components/schemas` dont le nom n'apparaît nulle part dans les `src` des
 *    deux clients (mêmes exclusions). Un homonyme suffit à le compter comme lu :
 *    indicateur de surface, pas preuve d'usage.
 * 6. Écran codé — route du Backoffice (`Backoffice/src/app/router.tsx`) dont
 *    l'élément rendu n'est pas `<ComingSoon />`. Les entrées de `NAV_ITEMS`
 *    sans route explicite et les routes de `EXTRA_ROUTES` restent « à venir ».
 */

import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, resolve } from 'node:path';

const ROOT = resolve(new URL('..', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1'));
const CONTRACT = join(ROOT, 'Analyse/modelisation/docs/openapi.yaml');
const BACKEND_API = join(ROOT, 'Backend/app/api');
const BACKOFFICE_SRC = join(ROOT, 'Backoffice/src');
const CLIENTS = [
  { name: 'Frontend', dir: join(ROOT, 'Frontend/src') },
  { name: 'Backoffice', dir: join(ROOT, 'Backoffice/src') },
];
const EXCLUDED = /(?:^|[\\/])(generated|node_modules|mock)(?:[\\/]|$)/;
const METHODS = ['get', 'post', 'put', 'patch', 'delete'];

const normalize = (path) =>
  path
    .replace(/\$\{[^}]*\}/g, '{}')
    .replace(/\{[^}]*\}/g, '{}')
    .replace(/[?#].*$/, '')
    .replace(/\/+$/, '') || '/';

/** Routes déclarées sous `paths:` (indentation 2) et opérations (indentation 4). */
function contractOperations(yaml) {
  const operations = [];
  const routes = [];
  let current = null;
  for (const line of yaml.split(/\r?\n/)) {
    const path = line.match(/^ {2}(\/[^:]*):\s*$/);
    if (path) {
      current = normalize(path[1]);
      routes.push(current);
      continue;
    }
    const method = line.match(/^ {4}(get|post|put|patch|delete):\s*$/);
    if (method && current) operations.push({ method: method[1], path: current });
  }
  return { operations, routes };
}

/** Propriétés de premier niveau des schémas de `components/schemas`. */
function schemaFields(yaml) {
  const fields = new Map();
  const lines = yaml.split(/\r?\n/);
  let inSchemas = false;
  let schema = null;
  let inProperties = false;
  for (const line of lines) {
    if (/^ {2}schemas:\s*$/.test(line)) {
      inSchemas = true;
      continue;
    }
    if (!inSchemas) continue;
    if (/^ {2}[a-zA-Z]/.test(line) && !/^ {2}schemas:/.test(line)) {
      inSchemas = false;
      continue;
    }
    const name = line.match(/^ {4}([A-Za-z0-9_]+):\s*$/);
    if (name) {
      schema = name[1];
      fields.set(schema, new Set());
      inProperties = false;
      continue;
    }
    if (!schema) continue;
    if (/^ {6}properties:\s*$/.test(line)) {
      inProperties = true;
      continue;
    }
    const inline = line.match(/^ {6}properties:\s*\{(.*)\}\s*$/);
    if (inline) {
      for (const part of inline[1].split(',')) {
        const key = part.split(':')[0].trim();
        if (key) fields.get(schema).add(key);
      }
      inProperties = false;
      continue;
    }
    if (inProperties) {
      const prop = line.match(/^ {8}(["']?[A-Za-z0-9_-]+["']?):/);
      if (prop) {
        fields.get(schema).add(prop[1].replace(/["']/g, ''));
        continue;
      }
      if (/^ {0,7}\S/.test(line)) inProperties = false;
    }
  }
  return fields;
}

/** Opérations exposées par `Backend/app/api/*.py`. */
function implementedOperations() {
  const operations = [];
  for (const file of readdirSync(BACKEND_API).filter((name) => name.endsWith('.py'))) {
    const source = readFileSync(join(BACKEND_API, file), 'utf8');
    const prefix = source.match(/APIRouter\(\s*[^)]*?prefix\s*=\s*["']([^"']*)["']/s);
    const base = prefix ? prefix[1] : '';
    for (const match of source.matchAll(
      /@router\.(get|post|put|patch|delete)\(\s*["']([^"']*)["']/g,
    )) {
      const [, method, path] = match;
      if (!METHODS.includes(method)) continue;
      operations.push({ method, path: normalize(`${base}${path}`), file });
    }
  }
  return operations;
}

function walk(dir, out = []) {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (EXCLUDED.test(full)) continue;
    const stat = statSync(full);
    if (stat.isDirectory()) walk(full, out);
    else if (/\.(ts|tsx|js|jsx|mjs)$/.test(entry)) out.push(full);
  }
  return out;
}

/** Un client référence-t-il cette route (littéral exact ou gabarit) ? */
function referenced(route, corpus) {
  const escaped = route.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const pattern = escaped.replace(/\\\{\\\}/g, '(?:\\$\\{[^}]*\\}|\\{[^}]*\\}|[^/\\s\'"`]+)');
  return new RegExp(`["'\`]${pattern}(?:[/?#][^"'\`]*)?["'\`]`).test(corpus);
}

/** Écrans du Backoffice : route codée = élément rendu autre que `<ComingSoon />`. */
function backofficeScreens() {
  const router = readFileSync(join(BACKOFFICE_SRC, 'app/router.tsx'), 'utf8');
  const navigation = readFileSync(join(BACKOFFICE_SRC, 'components/layout/navigation.ts'), 'utf8');
  const dashboardSource = readFileSync(join(BACKOFFICE_SRC, 'lib/navigation.ts'), 'utf8');
  const dashboardMatch = dashboardSource.match(/DASHBOARD_PATH\s*=\s*['"]([^'"]+)['"]/);
  const dashboardPath = dashboardMatch ? dashboardMatch[1] : '/tableau-de-bord';

  const coded = new Set();
  for (const match of router.matchAll(
    /<Route\s+path="([^"]+)"\s+element=\{([\s\S]*?)\}\s*\/>/g,
  )) {
    const routePath = match[1];
    // `/` redirige vers le tableau de bord et `*` rend le 404 : pas des écrans.
    if (!routePath.startsWith('/') || routePath === '/' || routePath.includes('*')) continue;
    if (!match[2].includes('<ComingSoon')) coded.add(routePath);
  }
  if (
    /path=\{DASHBOARD_PATH\}/.test(router) &&
    /<DashboardPage\b/.test(router)
  ) {
    coded.add(dashboardPath);
  }

  const extraMatch = router.match(/const EXTRA_ROUTES\s*=\s*\[([\s\S]*?)\];/);
  const comingSoon = new Set();
  if (extraMatch) {
    for (const path of extraMatch[1].matchAll(/['"](\/[^'"]*)['"]/g)) comingSoon.add(path[1]);
  }
  for (const item of navigation.matchAll(
    /\{\s*key:\s*['"][^'"]+['"],\s*path:\s*['"](\/[^'"]*)['"]/g,
  )) {
    if (!coded.has(item[1])) comingSoon.add(item[1]);
  }

  return {
    coded: [...coded].sort(),
    comingSoon: [...comingSoon].sort(),
  };
}

const yaml = readFileSync(CONTRACT, 'utf8');
const { operations: contract, routes } = contractOperations(yaml);
const implemented = implementedOperations();
const fields = schemaFields(yaml);
const screens = backofficeScreens();

const corpus = CLIENTS.flatMap((client) =>
  walk(client.dir).map((file) => readFileSync(file, 'utf8')),
).join('\n');

const key = (op) => `${op.method.toUpperCase()} ${op.path}`;
const implementedKeys = new Set(implemented.map(key));
const contractKeys = new Set(contract.map(key));

const withoutClient = routes.filter((route) => !referenced(route, corpus));
const declared = contract.filter((op) => implementedKeys.has(key(op)));
const implementedNotDeclared = implemented.filter((op) => !contractKeys.has(key(op)));

const unread = [];
for (const [schema, names] of fields) {
  for (const name of names) {
    const pattern = new RegExp(`\\b${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`);
    if (!pattern.test(corpus)) unread.push({ schema, field: name });
  }
}

const pct = (part, whole) => (whole === 0 ? '0 %' : `${Math.round((part / whole) * 100)} %`);
const report = {
  contract: { routes: routes.length, operations: contract.length },
  implemented: {
    operations: implementedKeys.size,
    declared: declared.length,
    notDeclared: implementedNotDeclared.map(key).sort(),
  },
  client: {
    routesWithClient: routes.length - withoutClient.length,
    routesWithoutClient: withoutClient.sort(),
  },
  fields: {
    schemas: fields.size,
    total: [...fields.values()].reduce((sum, names) => sum + names.size, 0),
    unread: unread.sort(
      (a, b) => a.schema.localeCompare(b.schema) || a.field.localeCompare(b.field),
    ),
  },
  screens: {
    coded: screens.coded,
    comingSoon: screens.comingSoon,
    total: screens.coded.length + screens.comingSoon.length,
  },
};

if (process.argv.includes('--json')) {
  console.log(JSON.stringify(report, null, 2));
} else {
  const { contract: c, implemented: i, client: cl, fields: f, screens: s } = report;
  console.log(
    [
      '# Couverture contrat ↔ implémentations ↔ clients',
      '',
      'Généré par `node scripts/content-coverage.mjs` (définitions dans l’en-tête du script).',
      '',
      '| Mesure | Valeur |',
      '|---|---|',
      `| Routes du contrat | ${c.routes} |`,
      `| Opérations du contrat | ${c.operations} |`,
      `| Opérations implémentées (exposées) | ${i.declared} / ${c.operations} (${pct(i.declared, c.operations)}) |`,
      `| Routes avec un client | ${cl.routesWithClient} / ${c.routes} (${pct(cl.routesWithClient, c.routes)}) |`,
      `| Routes sans client | ${cl.routesWithoutClient.length} |`,
      `| Opérations implémentées hors contrat | ${i.notDeclared.length} |`,
      `| Champs de schéma de premier niveau | ${f.total} |`,
      `| Champs non lus par un client | ${f.unread.length} |`,
      `| Écrans Backoffice codés (route hors ComingSoon) | ${s.coded.length} / ${s.total} |`,
      `| Écrans Backoffice à venir (ComingSoon) | ${s.comingSoon.length} |`,
      '',
      '## Routes sans client',
      '',
      ...cl.routesWithoutClient.map((route) => `- \`${route}\``),
      '',
      '## Opérations implémentées hors contrat',
      '',
      ...(i.notDeclared.length ? i.notDeclared.map((op) => `- \`${op}\``) : ['- (aucune)']),
      '',
      '## Champs non lus',
      '',
      '| Schéma | Champ |',
      '|---|---|',
      ...f.unread.map((item) => `| ${item.schema} | \`${item.field}\` |`),
      '',
      '## Écrans du Backoffice',
      '',
      '### Codés (la route rend autre chose que ComingSoon)',
      '',
      ...s.coded.map((route) => `- \`${route}\``),
      '',
      '### À venir (ComingSoon)',
      '',
      ...s.comingSoon.map((route) => `- \`${route}\``),
    ].join('\n'),
  );
  if (implementedNotDeclared.length) {
    console.error(
      `${implementedNotDeclared.length} opération(s) implémentée(s) absente(s) du contrat.`,
    );
  }
}

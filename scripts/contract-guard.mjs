#!/usr/bin/env node
/**
 * Garde du contrat — trois vérités doivent rester alignées.
 *
 * Usage : node scripts/contract-guard.mjs
 *
 * 1. **Clients générés.** Les deux `schema.d.ts` sont régénérés depuis
 *    `Analyse/modelisation/docs/openapi.yaml` dans un dossier temporaire et
 *    comparés aux fichiers versionnés : un type qui a bougé sans régénération
 *    fait échouer la garde.
 * 2. **Routes servies.** Chaque opération du contrat doit être exposée par un
 *    routeur FastAPI (`Backend/app/api/*.py`) ou porter `x-status: a-venir`
 *    sur l'opération : une route décrite n'est jamais silencieusement absente.
 * 3. **Aucune sortie de contrat.** Une opération exposée par un routeur mais
 *    absente du contrat est signalée : le contrat reste la référence.
 *
 * Sortie 0 si tout est aligné, 1 sinon (noms des écarts imprimés).
 */

import { execFileSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const ROOT = resolve(new URL('..', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1'));
const CONTRACT = join(ROOT, 'Analyse/modelisation/docs/openapi.yaml');
const BACKEND_API = join(ROOT, 'Backend/app/api');
const METHODS = ['get', 'post', 'put', 'patch', 'delete'];
const CLIENTS = [
  {
    name: 'Frontend',
    dir: join(ROOT, 'Frontend'),
    generated: join(ROOT, 'Frontend/src/services/api/generated/schema.d.ts'),
  },
  {
    name: 'Backoffice',
    dir: join(ROOT, 'Backoffice'),
    generated: join(ROOT, 'Backoffice/src/services/api/generated/schema.d.ts'),
  },
];

const normalize = (path) =>
  path
    .replace(/\$\{[^}]*\}/g, '{}')
    .replace(/\{[^}]*\}/g, '{}')
    .replace(/[?#].*$/, '')
    .replace(/\/+$/, '') || '/';

const key = (op) => `${op.method.toUpperCase()} ${op.path}`;

/** Opérations du contrat avec le bloc YAML qui les décrit. */
function contractOperations(yaml) {
  const lines = yaml.split(/\r?\n/);
  const operations = [];
  let path = '';
  let current = null;
  const close = (end) => {
    if (current) {
      operations.push({
        method: current.method,
        path: current.path,
        block: lines.slice(current.start, end).join('\n'),
      });
    }
  };
  lines.forEach((line, index) => {
    const pathMatch = line.match(/^ {2}(\/[^:]*):\s*$/);
    if (pathMatch) {
      close(index);
      current = null;
      path = normalize(pathMatch[1]);
      return;
    }
    const methodMatch = line.match(/^ {4}(get|post|put|patch|delete):\s*$/);
    if (methodMatch && path) {
      close(index);
      current = { method: methodMatch[1], path, start: index };
    }
  });
  close(lines.length);
  return operations;
}

/** Opérations exposées par les routeurs FastAPI. */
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
      if (METHODS.includes(method)) {
        operations.push({ method, path: normalize(`${base}${path}`), file });
      }
    }
  }
  return operations;
}

/** Régénère un client dans un dossier temporaire et en renvoie le texte. */
function regenerated(client, workdir) {
  const cli = join(client.dir, 'node_modules/openapi-typescript/bin/cli.js');
  if (!existsSync(cli)) {
    throw new Error(
      `${client.name} : openapi-typescript absent (npm ci --prefix ${client.dir.replace(ROOT, '.')})`,
    );
  }
  const out = join(workdir, `${client.name}.d.ts`);
  execFileSync(process.execPath, [cli, CONTRACT, '-o', out], { stdio: 'pipe' });
  return readFileSync(out, 'utf8');
}

const yaml = readFileSync(CONTRACT, 'utf8');
const contract = contractOperations(yaml);
const implemented = implementedOperations();
const implementedKeys = new Set(implemented.map(key));
const contractKeys = new Set(contract.map(key));

const problems = [];

// 1. Clients générés à jour.
const workdir = mkdtempSync(join(tmpdir(), 'exauce-contract-'));
try {
  for (const client of CLIENTS) {
    if (!existsSync(client.generated)) {
      problems.push(`${client.name} : ${client.generated} introuvable`);
      continue;
    }
    const fresh = regenerated(client, workdir).replace(/\r\n/g, '\n');
    const committed = readFileSync(client.generated, 'utf8').replace(/\r\n/g, '\n');
    if (fresh !== committed) {
      problems.push(
        `${client.name} : types générés différents du contrat — lancer « npm run api:types »`,
      );
    }
  }
} catch (error) {
  problems.push(`Génération des types impossible : ${error.message}`);
} finally {
  rmSync(workdir, { recursive: true, force: true });
}

// 2. Opérations du contrat sans implémentation ni mention « à venir ».
for (const op of contract) {
  if (implementedKeys.has(key(op))) continue;
  if (/^\s{6}x-status:\s*a-venir\s*$/m.test(op.block)) continue;
  problems.push(`Sans implémentation ni « x-status: a-venir » : ${key(op)}`);
}

// 3. Opérations exposées hors contrat.
for (const op of implemented) {
  if (!contractKeys.has(key(op))) {
    problems.push(`Implémentée hors contrat : ${key(op)} (${op.file})`);
  }
}

if (problems.length > 0) {
  console.error(`Garde du contrat : ${problems.length} écart(s)`);
  for (const problem of problems) console.error(`  - ${problem}`);
  process.exit(1);
}

const pending = contract.length - implementedKeys.size;
console.log(
  `Garde du contrat : ${contract.length} opérations alignées ` +
    `(${implementedKeys.size} servies, ${pending} marquées « à venir »), 2 clients à jour.`,
);

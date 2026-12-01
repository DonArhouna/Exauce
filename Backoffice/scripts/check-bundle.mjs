import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('..', import.meta.url));
const dist = join(root, 'dist');
const source = readFileSync(join(root, 'src/services/api/mock/db.ts'), 'utf8');
const passwords = [...source.matchAll(/password:\s*'([^']+)'/g)].map((match) => match[1]);

if (passwords.length === 0) {
  throw new Error('Aucun mot de passe de démonstration trouvé dans le mock.');
}

function filesUnder(directory) {
  return readdirSync(directory).flatMap((name) => {
    const path = join(directory, name);
    return statSync(path).isDirectory() ? filesUnder(path) : [path];
  });
}

const bundle = filesUnder(dist)
  .filter((path) => path.endsWith('.js'))
  .map((path) => readFileSync(path, 'utf8'))
  .join('\n');

const leaked = passwords.filter((password) => bundle.includes(password));
if (leaked.length > 0) {
  throw new Error(
    `Bundle de production : ${leaked.length} mot(s) de passe de démonstration présent(s).`,
  );
}

console.log(`Bundle de production vérifié : ${passwords.length} secrets de démo absents.`);

import { readFileSync, readdirSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

/**
 * Garde-fou du gel média.
 *
 * Tant que la note `Analyse/modelisation/notes/conception-medias-images-videos.md`
 * ne porte pas la mention « note validée », aucun écran, aucune page, aucun
 * endpoint ni aucun composant hors du design system ne peut importer l'UI média
 * (`@/components/media`, `@/features/mediatheque`).
 *
 * Les composants du design system et leurs propres tests restent autorisés :
 * ils sont présentationnels, sans appel d'API ni stockage (décision du 2026-11-24).
 */
const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '../../..');
const SRC = path.resolve(HERE, '..');
const NOTE = path.join(
  ROOT,
  'Analyse/modelisation/notes/conception-medias-images-videos.md',
);
const VALIDATED = /note\s+valid[ée]e/i;
const FORBIDDEN = [/['"]@\/components\/media(\/[^'"]*)?['"]/, /['"]@\/features\/mediatheque/];

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    const rel = path.relative(SRC, full).replaceAll('\\', '/');
    if (statSync(full).isDirectory()) {
      if (rel === 'components/media' || rel === '__tests__' || rel === 'node_modules') return [];
      return sourceFiles(full);
    }
    return /\.(ts|tsx)$/.test(name) ? [full] : [];
  });
}

describe('gel média', () => {
  it('la note de conception média est présente', () => {
    expect(readFileSync(NOTE, 'utf8').length).toBeGreaterThan(0);
  });

  it('aucun écran, page, endpoint ni composant hors design system n’importe l’UI média', () => {
    const note = readFileSync(NOTE, 'utf8');
    // Gel levé : la mention « note validée » autorise le câblage de l'UI média.
    if (VALIDATED.test(note)) return;

    const offenders = sourceFiles(SRC).flatMap((file) => {
      const rel = path.relative(SRC, file).replaceAll('\\', '/');
      const lines = readFileSync(file, 'utf8').split(/\r?\n/);
      return lines.flatMap((line, index) =>
        FORBIDDEN.some((pattern) => pattern.test(line))
          ? [`${rel}:${index + 1} → ${line.trim()}`]
          : [],
      );
    });

    expect(
      offenders,
      'UI média importée hors du design system alors que la note média n’est pas validée',
    ).toEqual([]);
  });
});

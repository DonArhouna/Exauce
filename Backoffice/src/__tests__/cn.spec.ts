import { describe, expect, it } from 'vitest';
import { cn } from '../lib/utils';

/**
 * Même configuration Tailwind et même fonction `cn` que le Frontend : le défaut
 * des titres à 16 px guettait le Backoffice. Ces tests échouent si un jeton
 * personnalisé du thème est supprimé par la fusion de classes.
 */
describe('cn — jetons personnalisés du thème', () => {
  it('conserve les tailles de titre display face à une couleur de texte', () => {
    for (const size of ['text-display-xl', 'text-display-lg', 'text-display-md']) {
      expect(cn(size, 'text-ink')).toContain(size);
      expect(cn('font-display', size, 'text-ivory')).toContain(size);
    }
  });

  it('conserve les ombres et rayons personnalisés', () => {
    const result = cn('rounded-card shadow-card', 'border border-line bg-surface p-5');
    expect(result).toContain('rounded-card');
    expect(result).toContain('shadow-card');
  });

  it('conserve les couleurs de marque', () => {
    const result = cn('text-turquoise-800 bg-turquoise-500/10', 'text-champagne-700');
    expect(result).toContain('text-champagne-700');
    expect(result).toContain('bg-turquoise-500/10');
  });

  it('conserve une classe personnalisée même quand la surcharge ne la concerne pas', () => {
    expect(cn('rounded-card shadow-card text-display-md', 'mt-4 flex')).toBe(
      'rounded-card shadow-card text-display-md mt-4 flex',
    );
  });
});

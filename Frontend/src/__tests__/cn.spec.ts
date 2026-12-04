import { describe, expect, it } from 'vitest';
import { cn } from '@/lib/utils';

/**
 * Verrou de `cn()` : tailwind-merge ne connaît pas les jetons du thème EXAUCE
 * (tailles `text-display-*`, `shadow-card`, `rounded-card`, couleurs de marque).
 * Une classe inconnue peut être rangée dans le mauvais groupe et disparaître dès
 * qu'une classe d'apparence voisine suit — c'est ce qui ramenait les titres à
 * 16 px. Ces tests échouent si un jeton personnalisé est supprimé.
 */
describe('cn — jetons personnalisés du thème', () => {
  it('conserve les tailles de titre display face à une couleur de texte', () => {
    for (const size of ['text-display-xl', 'text-display-lg', 'text-display-md']) {
      expect(cn(size, 'text-ivory')).toContain(size);
      expect(cn('font-display', size, 'text-ink')).toContain(size);
    }
  });

  it('conserve les ombres et rayons personnalisés', () => {
    const result = cn('rounded-card shadow-card', 'border border-ink/8 bg-white p-6');
    expect(result).toContain('rounded-card');
    expect(result).toContain('shadow-card');
    expect(cn('rounded-card shadow-cardHover', 'text-ink')).toContain('shadow-cardHover');
  });

  it('conserve les couleurs de marque', () => {
    const result = cn('text-turquoise-800 bg-turquoise-500/10 border-ink/8', 'shadow-card p-6');
    expect(result).toContain('text-turquoise-800');
    expect(result).toContain('bg-turquoise-500/10');
    expect(result).toContain('border-ink/8');
    expect(cn('text-champagne-700', 'p-6')).toContain('text-champagne-700');
    expect(cn('bg-abyss-gradient', 'p-6')).toContain('bg-abyss-gradient');
  });

  it('laisse la dernière couleur l’emporter sur une couleur concurrente', () => {
    expect(cn('text-turquoise-800', 'text-champagne-700')).toBe('text-champagne-700');
  });

  it('conserve une classe personnalisée même quand la surcharge ne la concerne pas', () => {
    const result = cn('rounded-card shadow-card text-display-md', 'mt-4 flex');
    expect(result).toBe('rounded-card shadow-card text-display-md mt-4 flex');
  });

  it('résout toujours les conflits réels de taille de texte', () => {
    const result = cn('text-lg', 'text-display-xl');
    expect(result).toContain('text-display-xl');
    expect(result).not.toContain('text-lg');
  });
});

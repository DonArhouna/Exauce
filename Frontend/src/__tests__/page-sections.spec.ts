import { describe, expect, it } from 'vitest';
import { readItemText } from '@/services/api/pageSections';

describe('readItemText — listes de sections', () => {
  it('lit une liste d’objets par leur champ `key`', () => {
    const section = { items: [{ key: 'onecca', text: 'Inscrite à l’ONECCA' }] };
    expect(readItemText(section, 'onecca')).toBe('Inscrite à l’ONECCA');
  });

  it('lit encore l’ancienne forme objet (réponses non migrées)', () => {
    const section = { items: { onecca: { text: 'Ancien format' } } };
    expect(readItemText(section, 'onecca')).toBe('Ancien format');
  });

  it('ignore une clé absente ou un texte vide', () => {
    const section = { items: [{ key: 'onecca', text: '   ' }] };
    expect(readItemText(section, 'onecca')).toBeUndefined();
    expect(readItemText(section, 'uemoa')).toBeUndefined();
    expect(readItemText(undefined, 'onecca')).toBeUndefined();
  });
});

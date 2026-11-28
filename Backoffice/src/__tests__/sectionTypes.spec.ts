import { describe, expect, it } from 'vitest';
import { findSectionType, listSectionTypes } from '@/services/api/mock/sectionTypes';

/**
 * Le catalogue mock doit rester superposable au seed Backend
 * (`Backend/app/seed/data/section_types.json`) : 23 types, 21 éditables,
 * seuls `page_header` et `coming_soon` en lecture seule.
 */
describe('catalogue des types de section (mock)', () => {
  it('expose les 23 types du seed dont 21 éditables', () => {
    const types = listSectionTypes();
    expect(types).toHaveLength(23);
    expect(types.filter((type) => type.editable)).toHaveLength(21);
    expect(types.filter((type) => !type.editable).map((type) => type.code).sort()).toEqual([
      'coming_soon',
      'page_header',
    ]);
  });

  it('rend les blocs partenaires éditables avec les champs du seed', () => {
    expect(findSectionType('partners_marquee')).toMatchObject({
      editable: true,
      usage: 'partenaires',
      fields: [{ key: 'title', kind: 'text', required: true }, { key: 'intro', kind: 'textarea' }],
    });
    expect(findSectionType('partners_grid')?.fields.map((field) => field.key)).toEqual([
      'title',
      'intro',
      'notice',
    ]);
  });
});

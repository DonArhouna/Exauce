import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { PublicationCover } from '@/components/ui/PublicationCover';
import type { Publication } from '@/types/content';

/** Publication minimale : aucune image, un média n'est pas fourni. */
function pub(overrides: Partial<Publication> = {}): Publication {
  return {
    id: 'pub-test',
    slug: { fr: 'exemple', en: 'sample' },
    title: { fr: 'Exemple', en: 'Sample' },
    excerpt: { fr: 'Résumé', en: 'Summary' },
    category: 'audit',
    date: '2025-01-15',
    status: 'published',
    media: [],
    ...overrides,
  };
}

describe('PublicationCover — couverture de production', () => {
  it('sans média : motif graphique de catégorie, aucune image', () => {
    render(<PublicationCover pub={pub()} lang="fr" />);
    expect(screen.getByTestId('publication-cover-graphic')).toBeTruthy();
    expect(screen.queryByRole('img')).toBeNull();
  });

  it('catégorie inconnue : motif neutre, toujours sans image', () => {
    render(<PublicationCover pub={pub({ category: null })} lang="en" />);
    expect(screen.getByTestId('publication-cover-graphic')).toBeTruthy();
    expect(screen.queryByRole('img')).toBeNull();
  });

  it('avec un média (développement) : le média reste prioritaire', () => {
    render(
      <PublicationCover
        pub={pub({
          media: [
            {
              id: 'm1',
              type: 'image',
              source: 'upload',
              src: '/publications/pub-img-1.svg',
              alt: { fr: 'Visuel', en: 'Visual' },
            },
          ],
        })}
        lang="fr"
      />,
    );
    expect(screen.getByRole('img')).toHaveAttribute('src', '/publications/pub-img-1.svg');
    expect(screen.queryByTestId('publication-cover-graphic')).toBeNull();
  });
});

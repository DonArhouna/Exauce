import { cn } from '@/lib/utils';
import { pubCover } from '@/lib/media';
import type { Lang, Publication, PublicationCategory } from '@/types/content';

/**
 * Couverture d'une publication.
 *
 * Une publication **sans média** reçoit une couverture graphique sobre et
 * neutre : un motif géométrique teinté aux couleurs de sa catégorie, jamais une
 * image de banque ni une image de démonstration. Les médias restent la seule
 * source d'image : la démo (développement uniquement) peut en fournir, la
 * production n'en a aucun (note média gelée) et affiche donc le motif.
 *
 * Le rendu est décoratif (`aria-hidden`) : le titre voisin porte l'information.
 */

type Tone = { panel: string; motif: string; mark: string };

const TONES: Record<PublicationCategory | 'unknown', Tone> = {
  governance: { panel: 'bg-turquoise-500/10', motif: 'text-turquoise-600/35', mark: 'text-turquoise-800' },
  audit: { panel: 'bg-abyss/[0.06]', motif: 'text-abyss/30', mark: 'text-abyss' },
  finance: { panel: 'bg-champagne/15', motif: 'text-champagne-700/40', mark: 'text-champagne-700' },
  hr: { panel: 'bg-slate-400/12', motif: 'text-slate-500/35', mark: 'text-slate-600' },
  it: { panel: 'bg-turquoise-600/10', motif: 'text-turquoise-700/30', mark: 'text-turquoise-800' },
  legal: { panel: 'bg-ink/[0.06]', motif: 'text-ink/25', mark: 'text-ink' },
  unknown: { panel: 'bg-slate-400/10', motif: 'text-slate-500/30', mark: 'text-slate-600' },
};

export function PublicationCover({
  pub,
  lang,
  className,
  size = 'card',
}: {
  pub: Publication;
  lang: Lang;
  className?: string;
  /** `thumb` : vignette compacte (publications liées, listes). */
  size?: 'card' | 'thumb';
}) {
  const cover = pubCover(pub);
  const tone = TONES[pub.category ?? 'unknown'];
  const coverSrc = cover ? (cover.type === 'image' ? cover.src : (cover.poster ?? cover.src)) : null;

  if (coverSrc) {
    return (
      <div className={cn('relative overflow-hidden bg-slate-900', className)}>
        <img
          src={coverSrc}
          alt={cover?.alt[lang] ?? ''}
          className="h-full w-full object-cover"
          loading="lazy"
        />
      </div>
    );
  }

  const thumb = size === 'thumb';

  return (
    <div
      aria-hidden="true"
      data-testid="publication-cover-graphic"
      className={cn(
        'relative flex items-center justify-center overflow-hidden',
        tone.panel,
        className,
      )}
    >
      <svg
        viewBox="0 0 400 225"
        preserveAspectRatio="xMidYMid slice"
        fill="none"
        stroke="currentColor"
        strokeWidth="1"
        className={cn('absolute inset-0 h-full w-full', tone.motif)}
      >
        {/* Motif : arcs concentriques décentrés + règle verticale. */}
        <circle cx="320" cy="40" r="70" />
        <circle cx="320" cy="40" r="108" />
        <circle cx="320" cy="40" r="146" />
        <circle cx="320" cy="40" r="184" />
        <line x1="48" y1="24" x2="48" y2="201" strokeWidth="2" />
        <line x1="60" y1="24" x2="60" y2="201" opacity="0.45" />
        <line x1="48" y1="201" x2="132" y2="201" strokeWidth="2" />
      </svg>
      {!thumb && (
        <svg
          viewBox="0 0 48 48"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          className={cn('relative h-12 w-12', tone.mark)}
        >
          <rect x="1" y="1" width="46" height="46" rx="12" />
          <path d="M12 33 24 14l12 19" opacity="0.55" />
          <line x1="17" y1="33" x2="31" y2="33" />
        </svg>
      )}
      {thumb && (
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          className={cn('relative h-5 w-5', tone.mark)}
        >
          <path d="M5 17 12 7l7 10" opacity="0.7" />
          <line x1="8" y1="17" x2="16" y2="17" />
        </svg>
      )}
    </div>
  );
}

import { clsx, type ClassValue } from 'clsx';
import { extendTailwindMerge } from 'tailwind-merge';

/**
 * Les tailles `text-display-*` (tailwind.config, identiques au Frontend) sont
 * des tailles de police personnalisées : sans cette déclaration, tailwind-merge
 * les range parmi les couleurs et les supprime dès qu'une classe `text-ink` ou
 * `text-ivory` suit — laissant les titres à 16 px. Le défaut était latent ici
 * (aucun écran n'utilisait encore `text-display-*` avec `cn`), il est corrigé
 * avant la première utilisation.
 */
const twMerge = extendTailwindMerge({
  extend: {
    classGroups: {
      'font-size': ['text-display-xl', 'text-display-lg', 'text-display-md'],
    },
  },
});

/** Fusionne des classes Tailwind proprement. */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

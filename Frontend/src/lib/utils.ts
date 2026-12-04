import { clsx, type ClassValue } from 'clsx';
import { extendTailwindMerge } from 'tailwind-merge';

/**
 * Les tailles `text-display-*` (tailwind.config) sont des tailles de police
 * personnalisées : sans cette déclaration, tailwind-merge les classe comme des
 * couleurs et les supprime dès qu'une classe `text-ivory`/`text-ink` suit,
 * laissant les titres à 16 px.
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

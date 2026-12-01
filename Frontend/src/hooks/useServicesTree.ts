import { useEffect, useState } from 'react';
import { SERVICES } from '@/data/content.data';
import { fetchServicesTree } from '@/services/api/api';
import type { ServiceFamily } from '@/types/content';

/**
 * Arbre des services : les données statiques servent immédiatement de repli,
 * puis la réponse publique les remplace si elle est disponible. Une erreur
 * réseau laisse le repli en place (aucun écran vide).
 */
export function useServicesTree(): ServiceFamily[] {
  const [families, setFamilies] = useState<ServiceFamily[]>(SERVICES);

  useEffect(() => {
    let active = true;
    fetchServicesTree()
      .then((tree) => {
        if (active && tree) setFamilies(tree);
      })
      .catch(() => {
        /* repli local conservé */
      });
    return () => {
      active = false;
    };
  }, []);

  return families;
}

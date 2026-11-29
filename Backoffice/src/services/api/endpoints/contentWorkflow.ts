import { apiRequest } from '../client';

/** Transitions du workflow éditorial partagées par les référentiels. */
export type ContentWorkflowAction = 'submit-review' | 'approve' | 'reject' | 'publish';

export interface ContentTransitionBody {
  revision: number;
  comment?: string;
}

/**
 * `POST /admin/{referentiel}/{id}/{action}` — renvoie l'entité mise à jour.
 *
 * Le serveur applique la matrice `pages` (edit → review → publish) et le
 * verrou optimiste `revision` (`409 CONFLICT` si périmé).
 */
export async function transitionContent<T>(
  basePath: string,
  id: string,
  action: ContentWorkflowAction,
  body: ContentTransitionBody,
): Promise<T> {
  return apiRequest<T>(
    `${basePath}/${encodeURIComponent(id)}/${action}`,
    { method: 'POST', body },
  );
}

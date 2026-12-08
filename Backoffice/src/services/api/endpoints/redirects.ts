import { apiRequest } from '../client';
import type { AdminRedirect, RedirectWrite } from '../types';

/** `GET /admin/redirects` - liste triée par date de création. */
export async function listRedirects(): Promise<AdminRedirect[]> {
  return apiRequest<AdminRedirect[]>('/admin/redirects');
}

/** `POST /admin/redirects` - création manuelle (boucle et chaîne refusées). */
export async function createRedirect(input: RedirectWrite): Promise<AdminRedirect> {
  return apiRequest<AdminRedirect>('/admin/redirects', { method: 'POST', body: input });
}

/** `DELETE /admin/redirects/{id}` - suppression d'une correspondance. */
export async function deleteRedirect(id: string): Promise<void> {
  await apiRequest<void>(`/admin/redirects/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

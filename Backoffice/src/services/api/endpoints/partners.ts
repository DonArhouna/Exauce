import { apiRequest } from '../client';
import type { AdminPartner, PartnerList, PartnerWrite } from '../types';

/** `GET /admin/partners` — tous les partenaires, brouillons compris. */
export async function listPartners(): Promise<PartnerList> {
  return apiRequest<PartnerList>('/admin/partners');
}

/** `POST /admin/partners` — crée un brouillon (`pages:edit`). */
export async function createPartner(input: PartnerWrite): Promise<AdminPartner> {
  return apiRequest<AdminPartner>('/admin/partners', { method: 'POST', body: input });
}

/** `PATCH /admin/partners/{id}` — met à jour le brouillon. */
export async function updatePartner(
  id: string,
  input: PartnerWrite,
): Promise<AdminPartner> {
  return apiRequest<AdminPartner>(`/admin/partners/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: input,
  });
}

/** `DELETE /admin/partners/{id}` — réservée à `pages:delete`. */
export async function deletePartner(id: string): Promise<void> {
  await apiRequest<void>(`/admin/partners/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

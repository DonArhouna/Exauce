import { apiRequest } from '../client';
import type {
  AdminIntervention,
  AdminSector,
  InterventionWrite,
  SectorWrite,
} from '../types';

/** `GET /admin/sectors` — secteurs et sous-catégories, brouillons compris. */
export async function listSectors(): Promise<AdminSector[]> {
  return apiRequest<AdminSector[]>('/admin/sectors');
}

/** `POST /admin/sectors` — crée un brouillon (`pages:create`). */
export async function createSector(input: SectorWrite): Promise<AdminSector> {
  return apiRequest<AdminSector>('/admin/sectors', { method: 'POST', body: input });
}

/** `PATCH /admin/sectors/{id}` — brouillon ; `approved=true` exige `pages:publish`. */
export async function updateSector(id: string, input: SectorWrite): Promise<AdminSector> {
  return apiRequest<AdminSector>(`/admin/sectors/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: input,
  });
}

/** `DELETE /admin/sectors/{id}` — refusée tant que des enfants subsistent. */
export async function deleteSector(id: string): Promise<void> {
  await apiRequest<void>(`/admin/sectors/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

/** `GET /admin/intervention-types` — liste fermée, brouillons compris. */
export async function listInterventions(): Promise<AdminIntervention[]> {
  return apiRequest<AdminIntervention[]>('/admin/intervention-types');
}

/** `PATCH /admin/intervention-types/{id}` — ordre et textes bilingues (brouillon). */
export async function updateIntervention(
  id: string,
  input: InterventionWrite,
): Promise<AdminIntervention> {
  return apiRequest<AdminIntervention>(
    `/admin/intervention-types/${encodeURIComponent(id)}`,
    { method: 'PATCH', body: input },
  );
}

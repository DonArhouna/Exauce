import { apiRequest } from '../client';
import type { AdminTeamMember, TeamMemberWrite } from '../types';

/** `GET /admin/team` — fiches triées, fondateur en premier. */
export async function listTeam(): Promise<AdminTeamMember[]> {
  return apiRequest<AdminTeamMember[]>('/admin/team');
}

/** `POST /admin/team` — ajout publié immédiatement. */
export async function createTeamMember(input: TeamMemberWrite): Promise<AdminTeamMember> {
  return apiRequest<AdminTeamMember>('/admin/team', { method: 'POST', body: input });
}

/** `PATCH /admin/team/{id}` — profil et statut, publiés immédiatement. */
export async function updateTeamMember(
  id: string,
  input: TeamMemberWrite,
): Promise<AdminTeamMember> {
  return apiRequest<AdminTeamMember>(`/admin/team/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: input,
  });
}

/** `DELETE /admin/team/{id}` — refusée pour le fondateur (409). */
export async function deleteTeamMember(id: string): Promise<void> {
  await apiRequest<void>(`/admin/team/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

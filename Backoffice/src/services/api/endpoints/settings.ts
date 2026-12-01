import { apiRequest } from '../client';

/** Groupe de paramètres tel que servi par `/admin/settings`. */
export interface SiteSettingGroup {
  group_key: string;
  settings: Record<string, unknown>;
}

/** `GET /admin/settings` — groupes existants, triés par clé. */
export async function listSettings(): Promise<SiteSettingGroup[]> {
  return apiRequest<SiteSettingGroup[]>('/admin/settings');
}

/** `GET /admin/settings/{group_key}`. */
export async function getSettingsGroup(groupKey: string): Promise<SiteSettingGroup> {
  return apiRequest<SiteSettingGroup>(`/admin/settings/${encodeURIComponent(groupKey)}`);
}

/** `PUT /admin/settings/{group_key}` — clés absentes conservées côté serveur. */
export async function updateSettingsGroup(
  groupKey: string,
  values: Record<string, unknown>,
): Promise<SiteSettingGroup> {
  return apiRequest<SiteSettingGroup>(`/admin/settings/${encodeURIComponent(groupKey)}`, {
    method: 'PUT',
    body: values,
  });
}

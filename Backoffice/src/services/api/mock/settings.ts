/**
 * Paramètres du site (mock) — mêmes groupes et valeurs que le seed backend.
 * Le mock ne conserve que la session courante : `resetMockBackend` rétablit
 * ces valeurs entre deux tests.
 */

export interface MockSettingGroup {
  group_key: string;
  settings: Record<string, unknown>;
}

const DEFAULTS: Record<string, Record<string, unknown>> = {
  identity: {
    legal_name: 'EXAUCE Audit & Conseils SAS',
  },
  contact: {
    email: 'contact@exauceac.com',
    phone_fixed: '+221 33 814 51 24',
    phone_mobile: '+221 77 099 31 83',
    lead_alert_recipients: [],
  },
  ui_copy: {
    cta_services: 'Nos services',
    cta_contact: 'Contactez-nous',
    cta_learn_more: 'En savoir plus',
    cta_discover: 'Découvrir',
    cta_back_home: 'Retour à l’accueil',
  },
  cookies: {
    accept_label: 'Accepter',
    refuse_label: 'Continuer sans accepter',
    custom_label: 'Personnaliser',
    custom_text:
      "Le site ne dépose aucun traceur tant que le cabinet n'aura pas choisi ses mesures d'audience.",
  },
};

let groups: Record<string, Record<string, unknown>> = structuredClone(DEFAULTS);

export function resetMockSettings(): void {
  groups = structuredClone(DEFAULTS);
}

export function listMockSettings(): MockSettingGroup[] {
  return Object.keys(groups)
    .sort()
    .map((group_key) => ({ group_key, settings: { ...groups[group_key] } }));
}

export function getMockSettings(groupKey: string): MockSettingGroup | null {
  const settings = groups[groupKey];
  return settings ? { group_key: groupKey, settings: { ...settings } } : null;
}

export function updateMockSettings(
  groupKey: string,
  payload: Record<string, unknown>,
): MockSettingGroup {
  groups[groupKey] = { ...groups[groupKey], ...payload };
  return { group_key: groupKey, settings: { ...groups[groupKey] } };
}

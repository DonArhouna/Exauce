import { describe, expect, it } from 'vitest';
import i18n from '../i18n';

/**
 * Comportement i18next après la montée 23 → 26 : une clé absente doit rester
 * visible (clé brute, jamais chaîne vide ni `null`) et le repli de langue doit
 * continuer de pointer vers le français.
 */
describe('i18n — clés manquantes et repli de langue', () => {
  it('renvoie la clé elle-même quand la traduction manque', () => {
    expect(i18n.t('nav.cleAbsenteIntrouvable')).toBe('nav.cleAbsenteIntrouvable');
    expect(i18n.t('section.inexistante', { lng: 'en' })).toBe('section.inexistante');
  });

  it('replie sur le français quand la clé manque dans la langue demandée', () => {
    // Clé ajoutée à la volée : présente en français, absente en anglais.
    i18n.addResource('fr', 'translation', 'nav.cleFrSeulement', 'Valeur française');
    expect(i18n.t('nav.cleFrSeulement', { lng: 'fr' })).toBe('Valeur française');
    expect(i18n.t('nav.cleFrSeulement', { lng: 'en' })).toBe('Valeur française');
  });

  it('sert les deux langues supportées et replie une langue inconnue sur le français', () => {
    expect(i18n.t('nav.home', { lng: 'fr' })).toBe('Accueil');
    expect(i18n.t('nav.home', { lng: 'en' })).toBe('Home');
    expect(i18n.t('nav.home', { lng: 'de' })).toBe('Accueil');
  });
});

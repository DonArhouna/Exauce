import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { resetMockBackend } from '@/services/api/mock/db';
import { getMockSettings } from '@/services/api/mock/settings';
import { renderApp, signIn } from './harness';

async function openSettings(email = 'admin@exauceac.com', password = 'exauce-admin-2026') {
  renderApp('/parametres');
  await signIn(email, password);
  const main = await screen.findByRole('main');
  await within(main).findByRole('heading', { name: 'Paramètres du site' });
  return main;
}

describe('paramètres du site', () => {
  beforeEach(() => {
    resetMockBackend();
  });

  it('affiche les groupes et enregistre identité, contact/CTA et cookies', async () => {
    const user = userEvent.setup();
    const main = await openSettings();

    const identity = within(main).getByLabelText('Raison sociale');
    expect(identity).toHaveValue('EXAUCE Audit & Conseils SAS');
    await user.clear(identity);
    await user.type(identity, 'EXAUCE Audit & Conseils SARL');
    await user.click(within(main).getByRole('button', { name: /^enregistrer$/i }));
    await waitFor(() =>
      expect(getMockSettings('identity')?.settings.legal_name).toBe('EXAUCE Audit & Conseils SARL'),
    );

    await user.click(within(main).getByRole('tab', { name: 'Contact et CTA' }));
    expect(within(main).getByLabelText('E-mail affiché')).toHaveValue('contact@exauceac.com');
    expect(within(main).getByLabelText('Téléphone fixe')).toHaveValue('+221 33 814 51 24');
    expect(within(main).getByLabelText('Téléphone mobile')).toHaveValue('+221 77 099 31 83');

    const recipients = within(main).getByLabelText('Destinataires des alertes');
    await user.click(recipients);
    await user.paste('crm@exauceac.com\ndirection@exauceac.com');
    await user.click(within(main).getByRole('button', { name: /^enregistrer$/i }));
    await waitFor(() =>
      expect(getMockSettings('contact')?.settings.lead_alert_recipients).toEqual([
        'crm@exauceac.com',
        'direction@exauceac.com',
      ]),
    );

    await user.click(within(main).getByRole('tab', { name: 'Cookies' }));
    expect(within(main).getByLabelText('Bouton « Accepter »')).toHaveValue('Accepter');
    expect(within(main).getByLabelText('Texte de personnalisation')).toBeInTheDocument();
  });

  it('affiche les libellés communs et le retour 404', async () => {
    const user = userEvent.setup();
    const main = await openSettings();

    await user.click(within(main).getByRole('tab', { name: 'Libellés communs et 404' }));
    expect(within(main).getByLabelText('CTA « Nos services »')).toHaveValue('Nos services');
    expect(within(main).getByLabelText('404 — retour à l’accueil')).toHaveValue('Retour à l’accueil');
  });

  it('lecture seule sans settings:edit : aucun bouton d’enregistrement', async () => {
    const main = await openSettings('editeur@exauceac.com', 'exauce-editeur-2026');

    expect(within(main).queryByRole('button', { name: /^enregistrer$/i })).toBeNull();
    expect(within(main).getByText(/accès en lecture seule/i)).toBeInTheDocument();
  });
});

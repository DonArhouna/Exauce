import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { resetMockBackend } from '@/services/api/mock/db';
import { deleteMockRedirect, listMockRedirects } from '@/services/api/mock/redirects';
import { renderApp, signIn } from './harness';

async function openRedirects(
  email = 'admin@exauceac.com',
  password = 'exauce-admin-2026',
) {
  renderApp('/redirections');
  await signIn(email, password);
  const main = await screen.findByRole('main');
  await within(main).findByRole('heading', { name: 'Redirections', level: 1 });
  return main;
}

async function fillForm(oldPath: string, targetPath: string) {
  const user = userEvent.setup();
  const dialog = await screen.findByRole('dialog');
  const oldField = within(dialog).getByLabelText(/Ancienne URL/);
  const targetField = within(dialog).getByLabelText(/^Cible/);
  await user.clear(oldField);
  await user.type(oldField, oldPath);
  await user.clear(targetField);
  await user.type(targetField, targetPath);
  return { user, dialog };
}

describe('redirections', () => {
  beforeEach(() => {
    resetMockBackend();
  });

  it('liste les correspondances semées avec leur origine', async () => {
    const main = await openRedirects();
    const table = await within(main).findByRole('table');

    // En-tête + les 4 redirections du seed Backend.
    expect(within(table).getAllByRole('row')).toHaveLength(5);
    expect(within(table).getByText('/fr/localisations')).toBeInTheDocument();
    expect(within(table).getByText('/en/locations')).toBeInTheDocument();
    expect(within(table).getAllByText('Manuelle')).toHaveLength(4);
    expect(within(table).getAllByText('301')).toHaveLength(4);
  });

  it('crée une redirection valide et l’affiche', async () => {
    const main = await openRedirects();
    await within(main).findByRole('table');

    const opener = userEvent.setup();
    await opener.click(within(main).getByRole('button', { name: 'Nouvelle redirection' }));
    const { user, dialog } = await fillForm('/fr/ancienne-page', '/fr/a-propos');
    await user.click(within(dialog).getByRole('button', { name: 'Enregistrer' }));

    const table = within(main).getByRole('table');
    expect(await within(table).findByText('/fr/ancienne-page')).toBeInTheDocument();
    expect(within(table).getByText('/fr/a-propos')).toBeInTheDocument();
  });

  it('refuse une boucle vers le même chemin', async () => {
    const main = await openRedirects();
    await within(main).findByRole('table');

    const opener = userEvent.setup();
    await opener.click(within(main).getByRole('button', { name: 'Nouvelle redirection' }));
    const { user, dialog } = await fillForm('/fr/meme-page', '/fr/meme-page');
    await user.click(within(dialog).getByRole('button', { name: 'Enregistrer' }));

    expect(
      await within(dialog).findByText('Une redirection ne peut pas pointer vers elle-même.'),
    ).toBeInTheDocument();
    // Aucune ligne ajoutée : le tableau garde son en-tête et les 4 semées.
    expect(within(main).getAllByRole('row')).toHaveLength(5);
  });

  it('refuse une chaîne dont la cible est déjà source', async () => {
    const main = await openRedirects();
    await within(main).findByRole('table');

    const opener = userEvent.setup();
    await opener.click(within(main).getByRole('button', { name: 'Nouvelle redirection' }));
    const { user, dialog } = await fillForm('/fr/autre-page', '/fr/localisations');
    await user.click(within(dialog).getByRole('button', { name: 'Enregistrer' }));

    expect(
      await within(dialog).findByText(
        "La cible est déjà l'ancienne URL d'une autre redirection (chaîne interdite).",
      ),
    ).toBeInTheDocument();
  });

  it('supprime après confirmation', async () => {
    const main = await openRedirects();
    const table = await within(main).findByRole('table');

    const row = within(table).getByText('/fr/localisations').closest('tr');
    expect(row).not.toBeNull();
    const user = userEvent.setup();
    await user.click(
      within(row as HTMLElement).getByRole('button', {
        name: 'Supprimer la redirection /fr/localisations',
      }),
    );

    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Supprimer' }));

    await waitFor(() => {
      expect(screen.queryByText('/fr/localisations')).not.toBeInTheDocument();
    });
    expect(within(main).getAllByRole('row')).toHaveLength(4);
  });

  it('affiche l’état vide quand aucune redirection n’existe', async () => {
    for (const row of listMockRedirects()) void deleteMockRedirect(row.id);

    renderApp('/redirections');
    await signIn('admin@exauceac.com', 'exauce-admin-2026');
    const main = await screen.findByRole('main');

    expect(
      await within(main).findByText('Créez la première correspondance pour les anciennes URL.'),
    ).toBeInTheDocument();
    expect(within(main).queryByRole('table')).toBeNull();
  });

  it('donne un accès en lecture seule à un compte sans seo:create', async () => {
    const main = await openRedirects('editeur@exauceac.com', 'exauce-editeur-2026');
    await within(main).findByRole('table');

    expect(
      within(main).queryByRole('button', { name: 'Nouvelle redirection' }),
    ).toBeNull();
    const suppressions = within(main).getAllByRole('button', {
      name: /Supprimer la redirection/,
    });
    expect(suppressions).toHaveLength(4);
    for (const button of suppressions) expect(button).toBeDisabled();
  });
});

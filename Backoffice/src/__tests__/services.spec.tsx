import { screen, waitFor, within } from '@testing-library/react';
import { resetMockBackend } from '@/services/api/mock/db';
import { listTreeNodes } from '@/services/api/mock/tree';
import { renderApp, signIn } from './harness';

const FOUNDER = ['fondateur@exauceac.com', 'exauce-fondateur-2026'] as const;
const EDITOR = ['editeur@exauceac.com', 'exauce-editeur-2026'] as const;

async function openServices([email, password]: readonly [string, string]) {
  renderApp('/connexion');
  const user = await signIn(email, password);
  const nav = await screen.findByRole('navigation', { name: /navigation principale/i });
  await user.click(within(nav).getByRole('link', { name: /^services$/i }));
  await screen.findByText(/arbre des services/i);
  return user;
}

// Borne locale à 20 s : ce fichier tourne à 3–5 s par test seul, mais dépasse
// 5 s (défaut Vitest) quand les 90 tests du backoffice tournent ensemble.
describe('écran Services (arbre des services)', () => {
  beforeEach(() => {
    resetMockBackend();
  });

  it('affiche l’arbre semé : familles, domaines, groupes et prestations', { timeout: 20000 }, async () => {
    await openServices(FOUNDER);

    expect(await screen.findByText('Accompagnement')).toBeInTheDocument();
    expect(screen.getByText('Audit externe')).toBeInTheDocument();
    expect(screen.getByText('Gouvernance')).toBeInTheDocument();
    expect(screen.getByText('Niveau Associés')).toBeInTheDocument();
    expect(screen.getByText('Formation des associés')).toBeInTheDocument();
    // Badges de niveau présents pour chaque profondeur.
    expect(screen.getAllByText('Famille').length).toBe(2);
    expect(screen.getAllByText('Domaine').length).toBeGreaterThanOrEqual(10);
    expect(screen.getAllByText('Groupe').length).toBeGreaterThanOrEqual(20);
    expect(screen.getAllByText('Prestation').length).toBeGreaterThanOrEqual(90);
  });

  it('basculer l’activation d’un domaine persiste côté mock', { timeout: 20000 }, async () => {
    const user = await openServices(FOUNDER);

    await user.click(await screen.findByRole('button', { name: /désactiver « gouvernance »/i }));

    await screen.findByText(/nœud mis à jour/i);
    await waitFor(() => {
      const node = listTreeNodes().find((entry) => entry.source_key === 'gouvernance');
      expect(node?.is_active).toBe(false);
    });
  });

  it('renomme un nœud dans les deux langues', { timeout: 30000 }, async () => {
    const user = await openServices(FOUNDER);

    await user.click(await screen.findByRole('button', { name: /renommer « gouvernance »/i }));
    const modal = await screen.findByRole('dialog');
    expect(await within(modal).findByLabelText(/titre \(français\)/i)).toHaveValue('Gouvernance');

    await user.clear(within(modal).getByLabelText(/titre \(english\)/i));
    await user.type(within(modal).getByLabelText(/titre \(english\)/i), 'Governance updated');
    await user.click(within(modal).getByRole('button', { name: /^enregistrer$/i }));

    await screen.findByText(/nœud mis à jour/i);
    await waitFor(() => {
      const node = listTreeNodes().find((entry) => entry.source_key === 'gouvernance');
      expect(node?.translations?.en.title).toBe('Governance updated');
      expect(node?.translations?.fr.title).toBe('Gouvernance');
    });
  });

  // Saisie bilingue + deux requêtes mock : 5,1 s mesurées ici, borne locale à 20 s.
  it('crée un groupe sous un domaine et l’affiche', { timeout: 20000 }, async () => {
    const user = await openServices(FOUNDER);

    await user.click(await screen.findByRole('button', { name: /ajouter sous « gouvernance »/i }));
    const modal = await screen.findByRole('dialog');
    await user.type(await within(modal).findByLabelText(/titre \(français\)/i), 'Groupe de test');
    await user.click(within(modal).getByRole('button', { name: /^enregistrer$/i }));

    await screen.findByText(/nœud créé/i);
    expect(await screen.findByText('Groupe de test')).toBeInTheDocument();
    await waitFor(() => {
      const created = listTreeNodes().find((entry) => entry.translations?.fr.title === 'Groupe de test');
      expect(created?.node_type).toBe('group');
      const parent = listTreeNodes().find((entry) => entry.id === created?.parent_id);
      expect(parent?.source_key).toBe('gouvernance');
    });
  });

  it('déplace un domaine vers le bas (positions renormalisées)', { timeout: 20000 }, async () => {
    const user = await openServices(FOUNDER);

    await user.click(
      await screen.findByRole('button', { name: /déplacer « gouvernance » vers le bas/i }),
    );

    await screen.findByText(/nœud déplacé/i);
    await waitFor(() => {
      const gouvernance = listTreeNodes().find((entry) => entry.source_key === 'gouvernance');
      const organisation = listTreeNodes().find(
        (entry) => entry.source_key === 'organisation-strategie',
      );
      expect(gouvernance?.position).toBe(2);
      expect(organisation?.position).toBe(1);
    });
  });

  it('éditeur (tree:view) : lecture seule, aucune action d’écriture', { timeout: 20000 }, async () => {
    await openServices(EDITOR);

    expect(await screen.findByText('Accompagnement')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /nouvelle famille/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /désactiver «/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /renommer «/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /déplacer «/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /ajouter sous «/i })).not.toBeInTheDocument();
  });

  it('supprime une prestation après confirmation', { timeout: 20000 }, async () => {
    const user = await openServices(FOUNDER);

    await user.click(
      await screen.findByRole('button', { name: /supprimer « formation des associés »/i }),
    );
    const modal = await screen.findByRole('dialog');
    // Une prestation est une feuille : aucune cascade à confirmer.
    expect(within(modal).queryByRole('checkbox')).not.toBeInTheDocument();
    await user.click(within(modal).getByRole('button', { name: /^supprimer$/i }));

    await screen.findByText(/nœud supprimé/i);
    await waitFor(() => {
      expect(
        listTreeNodes().find((entry) => entry.translations?.fr.title === 'Formation des associés'),
      ).toBeUndefined();
    });
  });

  it('restaure un nœud archivé depuis « Afficher les archivés »', { timeout: 20000 }, async () => {
    const user = await openServices(FOUNDER);

    await user.click(
      await screen.findByRole('button', { name: /supprimer « formation des associés »/i }),
    );
    const modal = await screen.findByRole('dialog');
    await user.click(within(modal).getByRole('button', { name: /^supprimer$/i }));
    await screen.findByText(/nœud supprimé/i);
    // Masqué par défaut : l'arbre ne montre que les nœuds vivants.
    await waitFor(() => {
      expect(screen.queryByText('Formation des associés')).not.toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /afficher les archivés/i }));
    expect(await screen.findByText('Formation des associés')).toBeInTheDocument();
    expect(screen.getAllByText(/^archivé$/i).length).toBeGreaterThan(0);

    await user.click(screen.getByRole('button', { name: /restaurer « formation des associés »/i }));
    await screen.findByText(/nœud restauré/i);
    await waitFor(() => {
      const node = listTreeNodes().find(
        (entry) => entry.translations?.fr.title === 'Formation des associés',
      );
      expect(node).toBeDefined();
      expect(node?.is_active).toBe(true);
    });
  });
});

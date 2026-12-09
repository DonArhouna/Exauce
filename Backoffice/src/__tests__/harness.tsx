import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { AppProviders } from '@/app/providers';
import { AppRoutes } from '@/app/router';

/** Rend l'application complète sur un chemin donné (routeur mémoire). */
export function renderApp(path = '/connexion') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppProviders>
        <AppRoutes />
      </AppProviders>
    </MemoryRouter>,
  );
}

/** Se connecte avec les champs du formulaire de connexion. */
export async function signIn(email: string, password: string) {
  const user = userEvent.setup();
  // Route lazy : le délai par défaut (1 s) ne suffit pas sous charge.
  const emailField = await screen.findByLabelText(/adresse e-mail/i, {}, { timeout: 5000 });
  // Coller remplace une frappe caractère par caractère : chaque frappe
  // re-rendait tout le formulaire et faisait dépasser le délai de 5 s.
  await user.click(emailField);
  await user.paste(email);
  const passwordField = screen.getByLabelText(/^mot de passe/i);
  await user.click(passwordField);
  await user.paste(password);
  await user.click(screen.getByRole('button', { name: /se connecter/i }));
  return user;
}

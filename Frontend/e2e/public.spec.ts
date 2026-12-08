import { expect, test } from '@playwright/test';

test.describe('site public', () => {
  test('accueil FR : titre, h1 et aucune erreur JavaScript', async ({ page }) => {
    const errors: string[] = [];
    page.on('pageerror', (error) => errors.push(error.message));

    const response = await page.goto('/fr');
    expect(response?.status()).toBeLessThan(400);
    await expect(page).toHaveTitle(/EXAUCE/i);
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('bureaux FR et équipe EN sont rendus depuis les routes dédiées', async ({
    page,
  }) => {
    await page.goto('/fr/bureaux');
    await expect(page).toHaveURL(/\/fr\/bureaux$/);
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();

    await page.goto('/en/team');
    await expect(page).toHaveURL(/\/en\/team$/);
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  });

  test('une URL inconnue affiche la page 404', async ({ page }) => {
    await page.goto('/fr/route-inexistante-e2e');
    await expect(page).toHaveURL(/\/fr\/route-inexistante-e2e$/);
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  });
});

import { execFileSync } from 'node:child_process';
import { createHmac } from 'node:crypto';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  expect,
  request as playwrightRequest,
  test,
  type APIRequestContext,
} from '@playwright/test';

/**
 * Parcours complet contre la pile Compose.
 *
 * Preuves **dans le DOM** :
 * - connexion du fondateur avec son second facteur (formulaire TOTP) ;
 * - affichage du texte publié sur le site public en FR puis en EN ;
 * - envoi du formulaire de contact et message de succès ;
 * - demande visible dans la liste du Backoffice.
 *
 * Preuves **par l'API seulement** (aucun écran ne les expose encore) :
 * - invitation lue dans MailHog par une commande gardée, puis activation du
 *   mot de passe ;
 * - enrôlement MFA du fondateur (secret/QR) ;
 * - édition de la section d'accueil, soumission, approbation par un second
 *   compte, publication (statuts et révisions vérifiés à chaque étape).
 *
 * La pile doit tourner : `docker compose up -d --build`.
 * Les ports sont lus dans EXAUCE_API_PORT, EXAUCE_FRONTEND_PORT et
 * EXAUCE_BACKOFFICE_PORT (défauts 8000, 5173, 5174) : la même valeur doit
 * être passée à `docker compose up` et à `npm run test:e2e:full`.
 */

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const API_PORT = process.env.EXAUCE_API_PORT ?? '8000';
const ADMIN_PORT = process.env.EXAUCE_BACKOFFICE_PORT ?? '5174';
const PUBLIC_PORT = process.env.EXAUCE_FRONTEND_PORT ?? '5173';
const API = `http://localhost:${API_PORT}/api/v1`;
const ADMIN = `http://localhost:${ADMIN_PORT}`;
const PUBLIC = `http://localhost:${PUBLIC_PORT}`;

const RUN = Date.now().toString(36);
const PASSWORD = `E2e-${RUN}-Password!`;
const MARKER = `E2E-${RUN}`;
const LEAD_NAME = `E2E Contact ${RUN}`;
const LEAD_EMAIL = `e2e-${RUN}@example.com`;

const FOUNDER = 'fondateur@exauceac.com';
const EDITOR = 'demo-editor@exauceac.com';

//: L'API ne crée rien sous 3 s de rédaction (`MIN_ELAPSED_MS`, anti-bot) :
//: on attend ce seuil plus une demi-seconde de marge.
const CONTACT_ANTI_BOT_MS = 3_000;
const CONTACT_MARGIN_MS = 500;
const CONTACT_WAIT_MS = CONTACT_ANTI_BOT_MS + CONTACT_MARGIN_MS;

interface ApiSession {
  ctx: APIRequestContext;
  csrf: string | null;
}

interface PageSummary {
  id: string;
  page_key: string;
}

interface Section {
  id: string;
  section_type: string;
  data: Record<'fr' | 'en', Record<string, unknown>>;
}

interface PageDetail {
  id: string;
  status: string;
  revision: number;
  sections: Section[];
}

interface LoginResponse {
  status: string;
  csrf_token?: string;
  mfa_enrollment?: { totp_secret: string };
}

function compose(...args: string[]): string {
  return execFileSync('docker', ['compose', ...args], {
    cwd: ROOT,
    encoding: 'utf8',
    stdio: ['ignore', 'pipe', 'pipe'],
  });
}

/**
 * Vérifie la garde dev dans le conteneur API avant toute opération destructive
 * du parcours : EXAUCE_ENV dans dev/test, base locale ou service Compose et
 * nom de base attendu (exauce, exauce_test). Sinon la commande refuse et le
 * parcours s'arrête sans rien modifier.
 */
function assertDestructiveAllowed(): void {
  compose(
    'exec',
    '-T',
    'api',
    'python',
    '-c',
    'from app.core.dev_guard import ensure_dev_command; ensure_dev_command()',
  );
}

/**
 * Remet le fondateur sans MFA : le parcours d'enrôlement est rejouable.
 * La commande est soumise à la garde dev (env dev/test + base locale + nom
 * de base attendu) : hors de ce cadre elle refuse sans rien modifier.
 */
function resetFounderMfa(): void {
  compose('exec', '-T', 'api', 'python', '-m', 'app.cli.dev_reset_mfa', FOUNDER);
}

function invite(email: string): void {
  compose('exec', '-T', 'api', 'python', '-m', 'app.cli.invite', email);
}

/** Vide MailHog par la commande gardée (pas d'appel HTTP direct). */
function clearMailhog(): void {
  compose('exec', '-T', 'api', 'python', '-m', 'app.cli.dev_clear_mail');
}

/**
 * Lit le jeton d'activation reçu par MailHog via une commande gardée : la
 * commande attend l'e-mail (30 s) puis imprime le jeton, sans appel HTTP direct.
 */
function mailToken(email: string): string {
  return compose('exec', '-T', 'api', 'python', '-m', 'app.cli.dev_mail_token', email).trim();
}

/** TOTP standard (SHA-1, 30 s, 6 chiffres), comme `pyotp` côté Backend. */
function totp(secret: string, at = Date.now()): string {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  let bits = '';
  for (const char of secret.replace(/=+$/, '').toUpperCase()) {
    bits += alphabet.indexOf(char).toString(2).padStart(5, '0');
  }
  const bytes: number[] = [];
  for (let index = 0; index + 8 <= bits.length; index += 8) {
    bytes.push(parseInt(bits.slice(index, index + 8), 2));
  }
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(at / 1000 / 30)));
  const digest = createHmac('sha1', Buffer.from(bytes)).update(counter).digest();
  const offset = digest[digest.length - 1] & 0x0f;
  const value = (digest.readUInt32BE(offset) & 0x7fffffff) % 1_000_000;
  return String(value).padStart(6, '0');
}

async function newSession(): Promise<ApiSession> {
  return { ctx: await playwrightRequest.newContext(), csrf: null };
}

async function apiSend<T>(
  session: ApiSession,
  method: 'GET' | 'POST' | 'PUT',
  route: string,
  data?: unknown,
): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (data !== undefined) headers['Content-Type'] = 'application/json';
  if (session.csrf) headers['X-CSRF-Token'] = session.csrf;

  const response = await session.ctx.fetch(`${API}${route}`, { method, headers, data });
  const text = await response.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }
  if (!response.ok()) {
    throw new Error(`${method} ${route} -> ${response.status()} ${text}`);
  }
  if (body && typeof body === 'object' && 'csrf_token' in body) {
    session.csrf = String((body as { csrf_token: unknown }).csrf_token);
  }
  return body as T;
}

async function apiGet<T>(session: ApiSession, route: string): Promise<T> {
  return apiSend<T>(session, 'GET', route);
}

async function activate(email: string, token: string): Promise<void> {
  const disposable = await newSession();
  try {
    await apiSend(disposable, 'POST', '/admin/auth/activate', { token, password: PASSWORD });
  } finally {
    await disposable.ctx.dispose();
  }
}

/** Connexion API, enrôlement MFA inclus pour les rôles qui l'exigent. */
async function apiLogin(
  email: string,
  password: string,
): Promise<{ session: ApiSession; secret: string | null }> {
  const session = await newSession();
  let response = await apiSend<LoginResponse>(session, 'POST', '/admin/auth/login', {
    email,
    password,
  });

  if (response.status === 'mfa_enrollment_required') {
    const secret = response.mfa_enrollment?.totp_secret;
    if (!secret) throw new Error(`Enrôlement MFA sans secret pour ${email}`);
    response = await apiSend<LoginResponse>(session, 'POST', '/admin/auth/login', {
      email,
      password,
      totp_code: totp(secret),
    });
    return { session, secret };
  }
  if (response.status === 'mfa_required') {
    throw new Error(`MFA déjà actif sans secret connu pour ${email}`);
  }
  return { session, secret: null };
}

/** Remet la section d'accueil dans son état d'origine, quel que soit le statut. */
async function restoreHome(
  editor: ApiSession,
  founder: ApiSession,
  pageId: string,
  sectionId: string,
  originalFr: Record<string, unknown>,
  originalEn: Record<string, unknown>,
): Promise<void> {
  let detail = await apiGet<PageDetail>(founder, `/admin/pages/${pageId}`);
  if (detail.status === 'in_review') {
    detail = await apiSend<PageDetail>(founder, 'POST', `/admin/pages/${pageId}/reject`, {
      revision: detail.revision,
    });
  }
  if (detail.status === 'approved') {
    detail = await apiSend<PageDetail>(founder, 'POST', `/admin/pages/${pageId}/publish`, {
      revision: detail.revision,
    });
  }

  detail = (
    await apiSend<{ page: PageDetail }>(editor, 'PUT', `/admin/sections/${sectionId}/content/fr`, {
      revision: detail.revision,
      data: originalFr,
    })
  ).page;
  detail = (
    await apiSend<{ page: PageDetail }>(editor, 'PUT', `/admin/sections/${sectionId}/content/en`, {
      revision: detail.revision,
      data: originalEn,
    })
  ).page;
  detail = await apiSend<PageDetail>(editor, 'POST', `/admin/pages/${pageId}/submit-review`, {
    revision: detail.revision,
  });
  detail = await apiGet<PageDetail>(founder, `/admin/pages/${pageId}`);
  detail = await apiSend<PageDetail>(founder, 'POST', `/admin/pages/${pageId}/approve`, {
    revision: detail.revision,
  });
  await apiSend<PageDetail>(founder, 'POST', `/admin/pages/${pageId}/publish`, {
    revision: detail.revision,
  });
}

test.describe('parcours complet de la pile Compose', () => {
  test('invitation + MFA, édition publiée FR/EN, contact et demande Backoffice', async ({
    page,
  }) => {
    let editor: ApiSession | null = null;
    let founder: ApiSession | null = null;
    let founderSecret = '';
    let homeId = '';
    let heroId = '';
    let originalFr: Record<string, unknown> | null = null;
    let originalEn: Record<string, unknown> | null = null;

    try {
      assertDestructiveAllowed();
      await test.step('API — invitation MailHog, activation et enrôlement MFA', async () => {
        resetFounderMfa();
        clearMailhog();
        invite(FOUNDER);
        invite(EDITOR);

        const founderToken = mailToken(FOUNDER);
        const editorToken = mailToken(EDITOR);
        expect(founderToken.length).toBeGreaterThan(20);
        expect(editorToken.length).toBeGreaterThan(20);

        await activate(FOUNDER, founderToken);
        await activate(EDITOR, editorToken);

        const founderLogin = await apiLogin(FOUNDER, PASSWORD);
        expect(founderLogin.secret).toBeTruthy();
        founder = founderLogin.session;
        founderSecret = founderLogin.secret ?? '';

        editor = (await apiLogin(EDITOR, PASSWORD)).session;
      });

      await test.step('DOM — connexion du fondateur avec le code TOTP', async () => {
        await page.goto(`${ADMIN}/connexion`);
        await page.locator('#email').fill(FOUNDER);
        await page.locator('#password').fill(PASSWORD);
        await page.getByRole('button', { name: 'Se connecter' }).click();

        await expect(
          page.getByRole('heading', { name: 'Vérification en deux étapes' }),
        ).toBeVisible();
        await page.locator('#totp').fill(totp(founderSecret));
        await page.getByRole('button', { name: 'Vérifier' }).click();
        await expect(
          page.getByRole('heading', { name: 'Tableau de bord', level: 1 }),
        ).toBeVisible();
      });

      await test.step('API — édition, soumission, approbation par un second compte, publication', async () => {
        if (!editor || !founder) throw new Error('sessions API absentes');

        const pages = await apiGet<PageSummary[]>(editor, '/admin/pages');
        const home = pages.find((item) => item.page_key === 'home');
        if (!home) throw new Error('page home absente');
        homeId = home.id;

        let detail = await apiGet<PageDetail>(editor, `/admin/pages/${homeId}`);
        const hero = detail.sections.find((item) => item.section_type === 'hero');
        if (!hero) throw new Error('section hero absente');
        heroId = hero.id;
        originalFr = hero.data.fr;
        originalEn = hero.data.en;

        const markerFr = `${MARKER} texte francais publie`;
        const markerEn = `${MARKER} english text published`;

        detail = (
          await apiSend<{ page: PageDetail }>(
            editor,
            'PUT',
            `/admin/sections/${heroId}/content/fr`,
            { revision: detail.revision, data: { ...hero.data.fr, subtitle: markerFr } },
          )
        ).page;
        detail = (
          await apiSend<{ page: PageDetail }>(
            editor,
            'PUT',
            `/admin/sections/${heroId}/content/en`,
            { revision: detail.revision, data: { ...hero.data.en, subtitle: markerEn } },
          )
        ).page;

        detail = await apiSend<PageDetail>(editor, 'POST', `/admin/pages/${homeId}/submit-review`, {
          revision: detail.revision,
        });
        expect(detail.status).toBe('in_review');

        detail = await apiGet<PageDetail>(founder, `/admin/pages/${homeId}`);
        detail = await apiSend<PageDetail>(founder, 'POST', `/admin/pages/${homeId}/approve`, {
          revision: detail.revision,
        });
        expect(detail.status).toBe('approved');

        detail = await apiSend<PageDetail>(founder, 'POST', `/admin/pages/${homeId}/publish`, {
          revision: detail.revision,
        });
        expect(detail.status).toBe('published');
      });

      await test.step('DOM — le texte publié apparaît en FR puis en EN', async () => {
        await page.goto(`${PUBLIC}/fr`);
        await expect(page.getByText(`${MARKER} texte francais publie`)).toBeVisible();
        await page.goto(`${PUBLIC}/en`);
        await expect(page.getByText(`${MARKER} english text published`)).toBeVisible();
      });

      await test.step('DOM — formulaire de contact', async () => {
        await page.goto(`${PUBLIC}/fr/contact`);
        // L'API ignore silencieusement (202, sans création) toute soumission
        // arrivée moins de 3 s après l'affichage du formulaire (anti-bot) :
        // seuil + 0,5 s de marge, constantes nommées ci-dessus.
        await page.waitForTimeout(CONTACT_WAIT_MS);
        await page.locator('#name').fill(LEAD_NAME);
        await page.locator('#email').fill(LEAD_EMAIL);
        await page.locator('#phone').fill('+221 77 000 00 00');
        await page.locator('#subject').fill(`Demande ${MARKER}`);
        await page
          .locator('#message')
          .fill(`Message de bout en bout ${MARKER} : merci de nous recontacter.`);
        await page.getByRole('button', { name: 'Envoyer le message' }).click();
        await expect(
          page.getByText('Votre message a bien été envoyé. Nous vous répondrons dans les meilleurs délais.'),
        ).toBeVisible();
      });

      await test.step('DOM — la demande apparaît dans le Backoffice', async () => {
        await page.goto(`${ADMIN}/demandes`);
        await expect(
          page.getByRole('heading', { name: 'Demandes de contact', level: 1 }),
        ).toBeVisible();
        await expect(page.getByText(LEAD_EMAIL)).toBeVisible();
      });
    } finally {
      if (editor && founder && homeId && heroId && originalFr && originalEn) {
        try {
          await restoreHome(editor, founder, homeId, heroId, originalFr, originalEn);
        } catch (error) {
          console.error('Restauration de la page d’accueil impossible :', error);
        }
      }
      await editor?.ctx.dispose();
      await founder?.ctx.dispose();
    }
  });
});

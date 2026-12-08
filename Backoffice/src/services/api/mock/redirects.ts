import type { AdminRedirect, RedirectWrite } from '../types';

/**
 * Mock des redirections : mêmes règles que `Backend/app/api/admin_redirects.py`
 * (chemins absolus, pas de boucle ni de chaîne, `old_path` unique).
 * Graines identiques au seed Backend (`payload.REDIRECTS`, non auto-générées).
 */

interface SeedRow {
  id: string;
  old_path: string;
  target_path: string;
  status_code: 301 | 302;
  auto_generated: boolean;
  created_at: string;
}

const SEED: SeedRow[] = [
  {
    id: 'a1000000-0000-4000-8000-000000000001',
    old_path: '/fr/localisations',
    target_path: '/fr/contact#implantations',
    status_code: 301,
    auto_generated: false,
    created_at: '2026-11-20T09:00:00.000Z',
  },
  {
    id: 'a1000000-0000-4000-8000-000000000002',
    old_path: '/en/locations',
    target_path: '/en/contact#implantations',
    status_code: 301,
    auto_generated: false,
    created_at: '2026-11-20T09:00:01.000Z',
  },
  {
    id: 'a1000000-0000-4000-8000-000000000003',
    old_path: '/fr/locations',
    target_path: '/fr/contact#implantations',
    status_code: 301,
    auto_generated: false,
    created_at: '2026-11-20T09:00:02.000Z',
  },
  {
    id: 'a1000000-0000-4000-8000-000000000004',
    old_path: '/en/localisations',
    target_path: '/en/contact#implantations',
    status_code: 301,
    auto_generated: false,
    created_at: '2026-11-20T09:00:03.000Z',
  },
];

let rows: SeedRow[] = cloneSeed();
let counter = 0;

function cloneSeed(): SeedRow[] {
  return SEED.map((row) => ({ ...row }));
}

/** Rétablit les redirections de démonstration (appelé par `resetMockBackend`). */
export function resetMockRedirects(): void {
  rows = cloneSeed();
  counter = 0;
}

/** Liste triée par date de création, comme le Backend. */
export function listMockRedirects(): AdminRedirect[] {
  return [...rows]
    .sort((a, b) => a.created_at.localeCompare(b.created_at))
    .map((row) => ({ ...row }));
}

export type RedirectFailure =
  | 'invalid_path'
  | 'same_path'
  | 'reverse_loop'
  | 'chain'
  | 'duplicate'
  | 'not_found';

export type RedirectResult<T> =
  | { ok: true; value: T }
  | { ok: false; code: RedirectFailure };

function nextId(): string {
  counter += 1;
  return `b2000000-0000-4000-8000-${String(counter).padStart(12, '0')}`;
}

/** Applique les mêmes refus que le Backend ; renvoie le code d'échec sinon. */
export function createMockRedirect(input: RedirectWrite): RedirectResult<AdminRedirect> {
  const oldPath = input.old_path;
  const targetPath = input.target_path;

  if (!oldPath.startsWith('/') || !targetPath.startsWith('/')) {
    return { ok: false, code: 'invalid_path' };
  }
  if (oldPath === targetPath) return { ok: false, code: 'same_path' };
  if (rows.some((row) => row.old_path === targetPath && row.target_path === oldPath)) {
    return { ok: false, code: 'reverse_loop' };
  }
  if (rows.some((row) => row.old_path === targetPath)) {
    return { ok: false, code: 'chain' };
  }
  if (rows.some((row) => row.old_path === oldPath)) {
    return { ok: false, code: 'duplicate' };
  }

  const row: SeedRow = {
    id: nextId(),
    old_path: oldPath,
    target_path: targetPath,
    status_code: input.status_code === 302 ? 302 : 301,
    auto_generated: false,
    created_at: new Date().toISOString(),
  };
  rows.push(row);
  return { ok: true, value: { ...row } };
}

export function deleteMockRedirect(id: string): RedirectResult<void> {
  const index = rows.findIndex((row) => row.id === id);
  if (index === -1) return { ok: false, code: 'not_found' };
  rows.splice(index, 1);
  return { ok: true, value: undefined };
}

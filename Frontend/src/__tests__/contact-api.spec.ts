import { afterEach, describe, expect, it, vi } from 'vitest';
import { sendContactMessage } from '@/services/api/api';

const payload = {
  name: 'Awa Ndiaye',
  email: 'awa@example.com',
  subject: 'Audit externe',
  message: 'Nous souhaitons un accompagnement.',
  lang: 'fr',
  honeypot: '',
  elapsed_ms: 5000,
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('sendContactMessage — POST /contact réel', () => {
  it('envoie le contrat attendu et accepte le 202', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      status: 202,
      json: () => Promise.resolve({ id: 'lead-1', status: 'new' }),
    });
    vi.stubGlobal('fetch', fetchMock);

    await expect(sendContactMessage(payload, { idempotencyKey: 'key-1' })).resolves.toEqual({
      id: 'lead-1',
      status: 'new',
    });

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('http://localhost:8000/api/v1/contact');
    expect(init.method).toBe('POST');
    expect((init.headers as Record<string, string>)['Idempotency-Key']).toBe('key-1');
    expect(JSON.parse(String(init.body))).toMatchObject(payload);
  });

  it('lève sur une réponse non 202, sans faux succès', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ status: 500, json: () => Promise.resolve({}) }));
    await expect(sendContactMessage(payload, { idempotencyKey: 'key-2' })).rejects.toThrow(
      'HTTP 500',
    );
  });
});

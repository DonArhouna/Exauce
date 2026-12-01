import { describe, expect, it } from 'vitest';
import { defaultApiMode } from '@/services/api/client';

describe('mode API par défaut', () => {
  it('utilise le mock en développement et HTTP en production', () => {
    expect(defaultApiMode(true)).toBe('mock');
    expect(defaultApiMode(false)).toBe('http');
  });
});

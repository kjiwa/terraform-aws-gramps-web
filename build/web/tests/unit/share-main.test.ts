import { afterEach, describe, expect, it, vi } from 'vitest';

const reload = vi.fn();
afterEach(() => vi.unstubAllGlobals());

describe('the share page', () => {
  it('reloads, to check the sign-in again, only when restored from the cache', async () => {
    vi.stubGlobal('location', { hash: '', reload });
    vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => {} }));
    document.body.innerHTML =
      '<h1></h1>' +
      [
        'empty',
        'photo',
        'image',
        'post',
        'share',
        'copy-photo',
        'copy-text',
        'save',
        'paste-hint',
        'save-hint',
        'signed-out',
        'unconfirmed',
        'failed',
      ]
        .map((id) => `<div id="${id}"></div>`)
        .join('');
    await import('../../src/share/main.ts');
    document.dispatchEvent(new Event('DOMContentLoaded'));
    const shown = (persisted: boolean) =>
      window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted }));
    shown(false);
    expect(reload).not.toHaveBeenCalled();
    shown(true);
    expect(reload).toHaveBeenCalledTimes(1);
  });
});

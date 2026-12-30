import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { loadPhoto } from '../../src/share/photo.ts';

const PHOTO = '/api/media/abc/thumbnail/1600';
const REFRESH = '/api/token/refresh/';
const LIMIT_MS = 30_000;

/** jsdom draws nothing, so the canvas and the decoder are stubbed. */
function canvas(images: boolean): void {
  vi.stubGlobal('createImageBitmap', () =>
    Promise.resolve({ width: 48, height: 64, close: () => {} }),
  );
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
    fillRect: () => {},
    drawImage: () => {},
  } as unknown as CanvasRenderingContext2D);
  vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((done, type) =>
    done(new Blob(['x'], { type })),
  );
  vi.stubGlobal('ClipboardItem', images ? class {} : undefined);
  vi.stubGlobal('navigator', { clipboard: { write: () => Promise.resolve() } });
}

const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>();
const calls = (url: string) => fetchMock.mock.calls.filter(([called]) => called === url);

/** A request the server never answers, which ends only when its signal aborts. */
const hang = (init?: RequestInit) =>
  new Promise<Response>((_, reject) =>
    init?.signal?.addEventListener('abort', () => reject(init.signal?.reason as Error)),
  );

/** The load's rejection, or 'pending' while it has none. */
function watch(load: Promise<unknown>): () => unknown {
  let outcome: unknown = 'pending';
  load.catch((error: unknown) => (outcome = error));
  return () => outcome;
}

beforeEach(() => {
  vi.useFakeTimers();
  localStorage.clear();
  localStorage.setItem('access_token', 'old');
  localStorage.setItem('refresh_token', 'again');
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('loadPhoto', () => {
  it.each<[string, (url: string, init?: RequestInit) => Promise<Response>]>([
    ['photo request', (_url, init) => hang(init)],
    [
      'refresh',
      (url, init) =>
        url === REFRESH ? hang(init) : Promise.resolve(new Response('', { status: 401 })),
    ],
    [
      'retry after a refresh',
      (url, init) => {
        if (url === REFRESH) return Promise.resolve(Response.json({ access_token: 'new' }));
        const bearer = new Headers(init?.headers).get('Authorization');
        return bearer === 'Bearer new'
          ? hang(init)
          : Promise.resolve(new Response('', { status: 401 }));
      },
    ],
  ])('fails after 30 seconds of a hung %s, not as signed out', async (_name, server) => {
    fetchMock.mockImplementation(server);
    const outcome = watch(loadPhoto(PHOTO));
    await vi.advanceTimersByTimeAsync(LIMIT_MS - 1);
    expect(outcome()).toBe('pending');
    await vi.advanceTimersByTimeAsync(1);
    expect(outcome()).toHaveProperty('name', 'AbortError');
  });

  it('gives the refresh and the retry what is left of one limit', async () => {
    fetchMock.mockImplementation((url, init) => {
      if (url !== REFRESH) {
        const bearer = new Headers(init?.headers).get('Authorization');
        if (bearer === 'Bearer new') return hang(init);
        return Promise.resolve(new Response('', { status: 401 }));
      }
      return new Promise((resolve) =>
        setTimeout(() => resolve(Response.json({ access_token: 'new' })), LIMIT_MS - 1000),
      );
    });
    const outcome = watch(loadPhoto(PHOTO));
    await vi.advanceTimersByTimeAsync(LIMIT_MS);
    expect(outcome()).toHaveProperty('name', 'AbortError');
  });

  it('starts another attempt with its own limit and its own refresh', async () => {
    fetchMock.mockImplementation((url, init) =>
      url === REFRESH ? hang(init) : Promise.resolve(new Response('', { status: 401 })),
    );
    const first = watch(loadPhoto(PHOTO));
    await vi.advanceTimersByTimeAsync(LIMIT_MS);
    expect(first()).not.toBe('pending');
    const second = watch(loadPhoto(PHOTO));
    await vi.advanceTimersByTimeAsync(LIMIT_MS - 1);
    expect(second()).toBe('pending');
    expect(calls(REFRESH)).toHaveLength(2);
    await vi.advanceTimersByTimeAsync(1);
    expect(second()).not.toBe('pending');
  });

  it('leaves no timer behind once the server answers', async () => {
    fetchMock.mockResolvedValue(new Response('', { status: 500 }));
    await expect(loadPhoto(PHOTO)).rejects.toThrow('HTTP 500');
    expect(vi.getTimerCount()).toBe(0);
  });
});

describe('the loaded photo', () => {
  it.each([
    ['with a PNG where images can be copied', true, 'image/png'],
    ['with no PNG where they cannot', false, undefined],
  ])('is a JPEG file %s', async (_name, images, type) => {
    canvas(images);
    fetchMock.mockResolvedValue(new Response('avif'));
    const { jpeg, png } = await loadPhoto(PHOTO);
    expect([jpeg.name, jpeg.type]).toEqual(['photo.jpg', 'image/jpeg']);
    expect(png?.type).toBe(type);
  });

  it('keeps the JPEG when the PNG cannot be encoded', async () => {
    canvas(true);
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((done, type) =>
      done(type === 'image/png' ? null : new Blob(['x'], { type })),
    );
    fetchMock.mockResolvedValue(new Response('avif'));
    const { jpeg, png } = await loadPhoto(PHOTO);
    expect([jpeg.type, png]).toEqual(['image/jpeg', null]);
  });
});

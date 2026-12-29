import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { authorizedFetch, SignedOut } from '../../src/share/session.ts';

const PHOTO = '/api/media/abc/thumbnail/1600';
const REFRESH = '/api/token/refresh/';

const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>();

const bearer = (init?: RequestInit) => new Headers(init?.headers).get('Authorization');
const calls = (url: string) => fetchMock.mock.calls.filter(([called]) => called === url);
const refreshed = () => Promise.resolve(Response.json({ access_token: 'new' }));

/** A server that takes only the refreshed token. */
function expired(status = 401, refresh: () => Promise<Response> = refreshed): void {
  fetchMock.mockImplementation((url, init) => {
    if (url === REFRESH) return refresh();
    return Promise.resolve(
      new Response('', { status: bearer(init) === 'Bearer new' ? 200 : status }),
    );
  });
}

function signIn(access: string | null = 'old', refresh: string | null = 'again'): void {
  if (access) localStorage.setItem('access_token', access);
  if (refresh) localStorage.setItem('refresh_token', refresh);
}

beforeEach(() => {
  localStorage.clear();
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

describe('authorizedFetch', () => {
  it('sends the stored access token', async () => {
    signIn();
    fetchMock.mockResolvedValue(new Response(''));
    await authorizedFetch(PHOTO);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(bearer(fetchMock.mock.calls[0]?.[1])).toBe('Bearer old');
  });

  it('is signed out with no token at all, without a request', async () => {
    await expect(authorizedFetch(PHOTO)).rejects.toThrow(SignedOut);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it.each([401, 422])('refreshes once on %i and retries', async (status) => {
    signIn();
    expired(status);
    expect((await authorizedFetch(PHOTO)).status).toBe(200);
    expect(calls(REFRESH)).toHaveLength(1);
    expect(calls(REFRESH)[0]?.[1]?.method).toBe('POST');
    expect(bearer(calls(REFRESH)[0]?.[1])).toBe('Bearer again');
    expect(localStorage.getItem('access_token')).toBe('new');
  });

  it('refreshes first when only the refresh token is left', async () => {
    signIn(null);
    expired();
    expect((await authorizedFetch(PHOTO)).status).toBe(200);
    expect(calls(PHOTO)).toHaveLength(1);
  });

  it('shares one refresh between concurrent callers, then allows another', async () => {
    signIn();
    expired();
    await Promise.all([authorizedFetch(PHOTO), authorizedFetch(PHOTO)]);
    expect(calls(REFRESH)).toHaveLength(1);
    localStorage.setItem('access_token', 'old');
    await authorizedFetch(PHOTO);
    expect(calls(REFRESH)).toHaveLength(2);
  });

  it('returns the second refusal and does not refresh again', async () => {
    signIn();
    fetchMock.mockImplementation((url) =>
      url === REFRESH ? refreshed() : Promise.resolve(new Response('', { status: 401 })),
    );
    expect((await authorizedFetch(PHOTO)).status).toBe(401);
    expect(calls(REFRESH)).toHaveLength(1);
  });

  it.each([
    ['refused', () => Promise.resolve(new Response('', { status: 401 }))],
    ['without a token', () => Promise.resolve(Response.json({}))],
    ['not JSON', () => Promise.resolve(new Response('<html>'))],
    ['unreachable', () => Promise.reject(new TypeError('offline'))],
  ])('is signed out when the refresh is %s', async (_name, refresh) => {
    signIn();
    expired(401, refresh);
    await expect(authorizedFetch(PHOTO)).rejects.toThrow(SignedOut);
  });

  it('is signed out on 401 with no refresh token', async () => {
    signIn('old', null);
    expired();
    await expect(authorizedFetch(PHOTO)).rejects.toThrow(SignedOut);
    expect(calls(REFRESH)).toHaveLength(0);
  });

  it('passes other failures through without refreshing', async () => {
    signIn();
    fetchMock.mockResolvedValue(new Response('', { status: 500 }));
    expect((await authorizedFetch(PHOTO)).status).toBe(500);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

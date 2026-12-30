/** Requests made with the sign-in the Gramps Web app keeps in localStorage. */

export class SignedOut extends Error {}

const LIMIT_MS = 30_000;

// gramps-web-api's answers to a refresh token it will not take: expired or of a deleted
// user (401), revoked by a password change or a disabled account (403), malformed (422).
const REFUSED = [401, 403, 422];
// Its rate limit's window: a reload soon after a load is refused until it passes.
const RETRY_MS = 1_000;

async function postRefresh(refresh: string, signal?: AbortSignal): Promise<Response> {
  const send = () =>
    fetch('/api/token/refresh/', {
      method: 'POST',
      headers: { Authorization: `Bearer ${refresh}`, Accept: 'application/json' },
      signal,
    });
  const response = await send();
  if (response.status !== 429) return response;
  await new Promise((done) => setTimeout(done, RETRY_MS));
  return send();
}

async function requestAccessToken(signal?: AbortSignal): Promise<string> {
  const refresh = localStorage.getItem('refresh_token');
  if (!refresh) throw new SignedOut();
  const response = await postRefresh(refresh, signal);
  if (REFUSED.includes(response.status)) throw new SignedOut();
  if (!response.ok) throw new Error(`Refresh: HTTP ${response.status}`);
  const { access_token: access } = (await response.json()) as { access_token?: string };
  if (!access) throw new Error('Refresh: no access token');
  localStorage.setItem('access_token', access);
  return access;
}

// The token endpoint is rate limited to one request per second, so concurrent callers share
// one in-flight refresh.
let inFlight: Promise<string> | null = null;

function refreshAccessToken(signal?: AbortSignal): Promise<string> {
  inFlight ??= requestAccessToken(signal).finally(() => {
    inFlight = null;
  });
  return inFlight;
}

/** Runs the requests with a signal that aborts once the limit passes. */
export async function withLimit<T>(
  run: (signal: AbortSignal) => Promise<T>,
  limitMs = LIMIT_MS,
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), limitMs);
  try {
    return await run(controller.signal);
  } finally {
    clearTimeout(timer);
  }
}

/** Resolves once the server has taken the stored sign-in. */
export async function confirmSession(limitMs?: number): Promise<void> {
  await withLimit(refreshAccessToken, limitMs);
}

const get = (url: string, token: string, signal?: AbortSignal) =>
  fetch(url, { headers: { Authorization: `Bearer ${token}` }, signal });

/** Fetches with the access token, refreshing it once if it is missing or refused. */
export async function authorizedFetch(url: string, signal?: AbortSignal): Promise<Response> {
  const access = localStorage.getItem('access_token');
  if (!access) return get(url, await refreshAccessToken(signal), signal);
  const response = await get(url, access, signal);
  if (response.status !== 401 && response.status !== 422) return response;
  return get(url, await refreshAccessToken(signal), signal);
}

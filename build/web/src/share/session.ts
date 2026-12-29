/** Requests made with the sign-in the Gramps Web app keeps in localStorage. */

export class SignedOut extends Error {}

async function requestAccessToken(): Promise<string> {
  const refresh = localStorage.getItem('refresh_token');
  if (!refresh) throw new SignedOut();
  const response = await fetch('/api/token/refresh/', {
    method: 'POST',
    headers: { Authorization: `Bearer ${refresh}`, Accept: 'application/json' },
  });
  if (!response.ok) throw new SignedOut();
  const { access_token: access } = (await response.json()) as { access_token?: string };
  if (!access) throw new SignedOut();
  localStorage.setItem('access_token', access);
  return access;
}

// The token endpoint is rate limited to one request per second, so concurrent callers share
// one in-flight refresh.
let inFlight: Promise<string> | null = null;

function refreshAccessToken(): Promise<string> {
  inFlight ??= requestAccessToken()
    .catch(() => {
      throw new SignedOut();
    })
    .finally(() => {
      inFlight = null;
    });
  return inFlight;
}

const get = (url: string, token: string) =>
  fetch(url, { headers: { Authorization: `Bearer ${token}` } });

/** Fetches with the access token, refreshing it once if it is missing or refused. */
export async function authorizedFetch(url: string): Promise<Response> {
  const access = localStorage.getItem('access_token');
  if (!access) return get(url, await refreshAccessToken());
  const response = await get(url, access);
  if (response.status !== 401 && response.status !== 422) return response;
  return get(url, await refreshAccessToken());
}

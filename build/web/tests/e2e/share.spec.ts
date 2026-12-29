/**
 * The built share page (dist/e2e-share), served through page.route on a fake origin with the
 * API stubbed beside it. The browser's share sheet and clipboard are stubbed per platform;
 * the AVIF decode and the JPEG re-encode are Chromium's own.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, test, type Page, type Route } from '@playwright/test';

const ORIGIN = 'http://share.test';
const HTML = readFileSync(
  resolve(import.meta.dirname, '../../dist/e2e-share/pages/share/generated/index.html'),
  'utf-8',
);
const AVIF = readFileSync(resolve(import.meta.dirname, 'fixtures/photo.avif'));
const TEXT = 'Birthdays, 3 to 9 January\nMon 4 Jan: Amina <Velji> & family';
const COPIED = 'Caption copied. Paste it under the photo.';
const PHOTO_PATH = '/api/media/abc123/cropped/10/5/60/90/thumbnail/1600';
const LINK = `${ORIGIN}/_share/#m=abc123&r=10,5,60,90&t=${encodeURIComponent(TEXT)}`;
const IPHONE =
  'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1';

interface Shared {
  keys: string[];
  text?: string;
  file?: { name: string; type: string; size: number; width: number; height: number };
}
declare global {
  interface Window {
    shared: Shared[];
    copied: string[];
  }
}

const photo = (route: Route) => route.fulfill({ contentType: 'image/avif', body: AVIF });

async function serve(page: Page, handler: (route: Route) => unknown = photo): Promise<string[]> {
  const requests: string[] = [];
  await page.route(`${ORIGIN}/_share/`, (route) =>
    route.fulfill({ contentType: 'text/html', body: HTML }),
  );
  await page.route(`${ORIGIN}/api/**`, async (route) => {
    requests.push(new URL(route.request().url()).pathname);
    await handler(route);
  });
  return requests;
}

/** A signed-in browser whose share sheet takes files or not. */
async function device(page: Page, { files = true, sheet = true, signedIn = true } = {}) {
  await page.addInitScript(
    ({ files, sheet, signedIn }) => {
      if (signedIn) {
        localStorage.setItem('access_token', 'old');
        localStorage.setItem('refresh_token', 'again');
      }
      window.shared = [];
      window.copied = [];
      const stub = (name: string, value: unknown) =>
        Object.defineProperty(navigator, name, { value, configurable: true });
      stub('clipboard', {
        writeText: (text: string) => Promise.resolve(void window.copied.push(text)),
      });
      stub('canShare', sheet ? (data: ShareData) => files || !data.files : undefined);
      stub(
        'share',
        sheet
          ? async (data: ShareData) => {
              const shared: Shared = { keys: Object.keys(data).sort(), text: data.text };
              const file = data.files?.[0];
              if (file) {
                const { width, height } = await createImageBitmap(file);
                const { name, type, size } = file;
                shared.file = { name, type, size, width, height };
              }
              window.shared.push(shared);
            }
          : undefined,
      );
    },
    { files, sheet, signedIn },
  );
}

const share = (page: Page) => page.getByRole('button', { name: 'Share', exact: true });
const textOnly = (page: Page) => page.getByRole('link', { name: 'Share text only on WhatsApp' });
const image = (page: Page) => page.getByRole('img', { name: 'Photo for this post' });
const shared = (page: Page) => page.evaluate(() => window.shared);
const JPEG = expect.objectContaining({
  name: 'photo.jpg',
  type: 'image/jpeg',
  width: 48,
  height: 64,
}) as unknown;

test('shows the cropped photo and the post, and shares a JPEG with the text', async ({ page }) => {
  await device(page);
  const requests = await serve(page);
  await page.goto(LINK);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Family post');
  await expect(image(page)).toBeVisible();
  await expect(page.locator('#post')).toHaveText(TEXT, { useInnerText: true });
  await expect(textOnly(page)).toHaveAttribute(
    'href',
    `https://wa.me/?text=${encodeURIComponent(TEXT)}`,
  );
  await share(page).click();
  await expect
    .poll(() => shared(page))
    .toEqual([{ keys: ['files', 'text'], text: TEXT, file: JPEG }]);
  expect((await shared(page))[0]?.file?.size).toBeGreaterThan(0);
  expect(await page.evaluate(() => window.copied)).toEqual([TEXT]);
  await expect(page.getByRole('status')).toHaveText('');
  expect(requests).toEqual([PHOTO_PATH]);
});

test.describe('on iOS', () => {
  test.use({ userAgent: IPHONE });

  test('shares the photo alone and says the caption is copied', async ({ page }) => {
    await device(page);
    await serve(page);
    await page.goto(LINK);
    await share(page).click();
    await expect(page.getByRole('status')).toHaveText(COPIED);
    expect(await shared(page)).toEqual([{ keys: ['files'], file: JPEG }]);
    expect(await page.evaluate(() => window.copied)).toEqual([TEXT]);
  });
});

test('offers the photo to save where files cannot be shared', async ({ page }) => {
  await device(page, { files: false });
  await serve(page);
  await page.goto(LINK);
  await expect(page.getByText('This browser cannot share photos.')).toBeVisible();
  await expect(share(page)).toBeHidden();
  await expect(textOnly(page)).toBeVisible();
  const download = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Save photo' }).click();
  const saved = await download;
  expect(saved.suggestedFilename()).toBe('photo.jpg');
  expect(readFileSync(await saved.path()).subarray(0, 2)).toEqual(Buffer.from([0xff, 0xd8]));
});

test('asks for a sign-in without a stored token', async ({ page }) => {
  await device(page, { signedIn: false });
  const requests = await serve(page);
  await page.goto(LINK);
  await expect(
    page.getByText('Sign in to load the photo, then open the emailed link again.'),
  ).toBeVisible();
  await expect(page.getByRole('link', { name: 'Sign in' })).toHaveAttribute('href', '/');
  await expect(page.locator('#post')).toBeVisible();
  await expect(textOnly(page)).toBeVisible();
  await expect(share(page)).toBeHidden();
  expect(requests).toEqual([]);
});

test('refreshes an expired token once and loads the photo', async ({ page }) => {
  await device(page);
  const requests = await serve(page, (route) => {
    const request = route.request();
    const authorization = request.headers()['authorization'];
    if (request.url().endsWith('/api/token/refresh/')) {
      expect(request.method()).toBe('POST');
      expect(authorization).toBe('Bearer again');
      return route.fulfill({ json: { access_token: 'new' } });
    }
    return authorization === 'Bearer new' ? photo(route) : route.fulfill({ status: 401 });
  });
  await page.goto(LINK);
  await expect(image(page)).toBeVisible();
  expect(requests).toEqual([PHOTO_PATH, '/api/token/refresh/', PHOTO_PATH]);
  expect(await page.evaluate(() => localStorage.getItem('access_token'))).toBe('new');
});

for (const [name, first] of [
  ['a server error', (route: Route) => route.fulfill({ status: 500 })],
  ['a lost connection', (route: Route) => route.abort()],
  [
    'a photo that cannot be decoded',
    (route: Route) => route.fulfill({ contentType: 'image/avif', body: 'not a photo' }),
  ],
] as const) {
  test(`retries after ${name}, keeping the text`, async ({ page }) => {
    await device(page);
    let failed = false;
    await serve(page, (route) => {
      if (failed) return photo(route);
      failed = true;
      return first(route);
    });
    await page.goto(LINK);
    await expect(page.getByText('The photo did not load.')).toBeVisible();
    await expect(textOnly(page)).toBeVisible();
    await page.getByRole('button', { name: 'Try again' }).click();
    await expect(page.getByRole('heading', { level: 1 })).toBeFocused();
    await expect(image(page)).toBeVisible();
    await expect(page.locator('#post')).toHaveText(TEXT, { useInnerText: true });
    await share(page).click();
    await expect.poll(() => shared(page)).toHaveLength(1);
  });
}

test('keeps the sign-in when a refresh fails, and tries again', async ({ page }) => {
  await device(page);
  let restarted = false;
  await serve(page, (route) => {
    const request = route.request();
    if (request.url().endsWith('/api/token/refresh/')) {
      if (restarted) return route.fulfill({ json: { access_token: 'new' } });
      restarted = true;
      return route.fulfill({ status: 502 });
    }
    const authorization = request.headers()['authorization'];
    return authorization === 'Bearer new' ? photo(route) : route.fulfill({ status: 401 });
  });
  await page.goto(LINK);
  await expect(page.getByText('The photo did not load.')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Sign in' })).toBeHidden();
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(image(page)).toBeVisible();
});

test('gives up on a photo that never arrives, and tries again', async ({ page }) => {
  await device(page);
  await page.clock.install();
  let answered = false;
  const requests = await serve(page, (route) => (answered ? photo(route) : undefined));
  await page.goto(LINK);
  await expect.poll(() => requests).toEqual([PHOTO_PATH]);
  await page.clock.fastForward(30_000);
  await expect(page.getByText('The photo did not load.')).toBeVisible();
  answered = true;
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(image(page)).toBeVisible();
});

test('renders the next link opened in the same tab', async ({ page }) => {
  await device(page);
  const requests = await serve(page);
  await page.goto(`${ORIGIN}/_share/#m=abc123`);
  await expect(page.locator('#empty')).toBeVisible();
  await page.goto(LINK);
  await expect(image(page)).toBeVisible();
  const next = 'Birthdays, 10 to 16 January';
  await page.goto(`${ORIGIN}/_share/#m=def456&t=${encodeURIComponent(next)}`);
  await expect(page.locator('#post')).toHaveText(next);
  await expect(image(page)).toBeVisible();
  await share(page).click();
  await expect
    .poll(() => shared(page))
    .toEqual([{ keys: ['files', 'text'], text: next, file: JPEG }]);
  expect(requests).toEqual([PHOTO_PATH, '/api/media/def456/thumbnail/1600']);
});

test('keeps everything in place while the photo arrives', async ({ page }) => {
  await device(page);
  let release = () => {};
  const held = new Promise<void>((done) => (release = done));
  await serve(page, async (route) => {
    await held;
    await photo(route);
  });
  await page.goto(LINK);
  await expect(share(page)).toBeDisabled();
  await expect(page.locator('#photo')).toHaveAttribute('aria-busy', 'true');
  const layout = () =>
    Promise.all(
      ['#photo', '#post', '#share', '#text-only'].map((s) => page.locator(s).boundingBox()),
    );
  const loading = await layout();
  release();
  await expect(share(page)).toBeEnabled();
  expect(await layout()).toEqual(loading);
});

test('says when the link holds no post', async ({ page }) => {
  await device(page);
  const requests = await serve(page);
  await page.goto(`${ORIGIN}/_share/#m=abc123`);
  await expect(
    page.getByText('This link holds no post. Open the link in the latest email.'),
  ).toBeVisible();
  await expect(share(page)).toBeHidden();
  await expect(textOnly(page)).toBeHidden();
  expect(requests).toEqual([]);
});

for (const fragment of ['', 'm=..%2Fusers&']) {
  test(`shares the text of a link with no photo (${fragment || 'no m'})`, async ({ page }) => {
    await device(page);
    const requests = await serve(page);
    await page.goto(`${ORIGIN}/_share/#${fragment}t=${encodeURIComponent(TEXT)}`);
    await expect(image(page)).toBeHidden();
    await share(page).click();
    await expect.poll(() => shared(page)).toEqual([{ keys: ['text'], text: TEXT }]);
    expect(requests).toEqual([]);
  });
}

test('offers only the text link with no photo and no share sheet', async ({ page }) => {
  await device(page, { sheet: false });
  await serve(page);
  await page.goto(`${ORIGIN}/_share/#t=${encodeURIComponent(TEXT)}`);
  await expect(textOnly(page)).toBeVisible();
  await expect(share(page)).toBeHidden();
});

test('shows markup in the post as text', async ({ page }) => {
  await device(page);
  await serve(page);
  const hostile = '<img src=x onerror="window.copied.push(1)">';
  await page.goto(`${ORIGIN}/_share/#t=${encodeURIComponent(hostile)}`);
  await expect(page.locator('#post')).toHaveText(hostile);
  await expect(page.locator('#post img')).toHaveCount(0);
});

test('takes the dark theme from the stored settings', async ({ page }) => {
  await device(page);
  await page.addInitScript(() =>
    localStorage.setItem('grampsjs_settings', JSON.stringify({ theme: 'dark' })),
  );
  await serve(page);
  await page.goto(LINK);
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await expect(page.locator('meta[name="theme-color"]')).toHaveAttribute(
    'content',
    'rgb(35, 31, 30)',
  );
});

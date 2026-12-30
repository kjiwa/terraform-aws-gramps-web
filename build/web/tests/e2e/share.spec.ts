/**
 * The built share page (dist/e2e-share), served through page.route on a fake origin with the
 * API stubbed beside it. The browser's share sheet and text clipboard are stubbed per
 * platform; the AVIF decode and the re-encodes are Chromium's own, as is the image
 * clipboard except where a test refuses it.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, test, type Page, type Route } from '@playwright/test';

// https: the image clipboard exists only on a secure origin, as the site is.
const ORIGIN = 'https://share.test';
const HTML = readFileSync(
  resolve(import.meta.dirname, '../../dist/e2e-share/pages/share/generated/index.html'),
  'utf-8',
);
const AVIF = readFileSync(resolve(import.meta.dirname, 'fixtures/photo.avif'));
const TEXT = '*Birthdays, 3 to 9 January*\nMon 4 Jan: Amina <Velji> & family';
const SHOWN_TEXT = TEXT.replaceAll('*', '');
const CAPTION_COPIED = 'Caption copied. Paste it under the photo.';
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
    nativeClipboard: Clipboard;
  }
}

const REFRESH = '/api/token/refresh/';

const photo = (route: Route) => route.fulfill({ contentType: 'image/avif', body: AVIF });
const token = (route: Route) => route.fulfill({ json: { access_token: 'new' } });
const isRefresh = (route: Route) => route.request().url().endsWith(REFRESH);
const signedInApi = (route: Route) => (isRefresh(route) ? token(route) : photo(route));

async function serve(
  page: Page,
  handler: (route: Route) => unknown = signedInApi,
): Promise<string[]> {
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
async function device(
  page: Page,
  { files = true, sheet = true, signedIn = true, images = true } = {},
) {
  await page.addInitScript(
    ({ files, sheet, signedIn, images }) => {
      if (signedIn) {
        localStorage.setItem('access_token', 'old');
        localStorage.setItem('refresh_token', 'again');
      }
      window.shared = [];
      window.copied = [];
      const stub = (name: string, value: unknown) =>
        Object.defineProperty(navigator, name, { value, configurable: true });
      const clipboard = navigator.clipboard;
      window.nativeClipboard = clipboard;
      const writeText = (text: string) => Promise.resolve(void window.copied.push(text));
      stub('clipboard', { writeText, write: clipboard.write.bind(clipboard) });
      if (!images) Object.defineProperty(window, 'ClipboardItem', { value: undefined });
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
    { files, sheet, signedIn, images },
  );
}

const share = (page: Page) => page.getByRole('button', { name: 'Share', exact: true });
const copyText = (page: Page) => page.getByRole('button', { name: 'Copy text' });
const copyPhoto = (page: Page) => page.getByRole('button', { name: 'Copy photo' });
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
  await expect(page.locator('#post')).toHaveText(SHOWN_TEXT, { useInnerText: true });
  await expect(page.locator('#post strong')).toHaveText(['Birthdays, 3 to 9 January']);
  const links = await page
    .locator('a')
    .evaluateAll((all) => all.map((a) => a.getAttribute('href')));
  expect(links.filter((href) => /^https?:/.test(href ?? ''))).toEqual([]);
  await share(page).click();
  await expect
    .poll(() => shared(page))
    .toEqual([{ keys: ['files', 'text'], text: TEXT, file: JPEG }]);
  expect((await shared(page))[0]?.file?.size).toBeGreaterThan(0);
  expect(await page.evaluate(() => window.copied)).toEqual([TEXT]);
  await expect(page.getByRole('status')).toHaveText('');
  expect(requests).toEqual([REFRESH, PHOTO_PATH]);
});

test.describe('on iOS', () => {
  test.use({ userAgent: IPHONE });

  test('shares the photo alone and says the caption is copied', async ({ page }) => {
    await device(page);
    await serve(page);
    await page.goto(LINK);
    await share(page).click();
    await expect(page.getByRole('status')).toHaveText(CAPTION_COPIED);
    expect(await shared(page)).toEqual([{ keys: ['files'], file: JPEG }]);
    expect(await page.evaluate(() => window.copied)).toEqual([TEXT]);
  });
});

test('offers the photo to save where files cannot be shared', async ({ page }) => {
  await device(page, { files: false });
  await serve(page);
  await page.goto(LINK);
  await expect(
    page.getByText('Paste the photo into the chat, then the text under it.'),
  ).toBeVisible();
  await expect(share(page)).toBeHidden();
  await expect(copyText(page)).toBeVisible();
  const download = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Save photo' }).click();
  const saved = await download;
  expect(saved.suggestedFilename()).toBe('photo.jpg');
  expect(readFileSync(await saved.path()).subarray(0, 2)).toEqual(Buffer.from([0xff, 0xd8]));
});

const SIGN_IN = 'Sign in to see this post, then open the emailed link again.';
const UNCONFIRMED = 'Your sign-in could not be checked.';
const TEXT_LINK = `${ORIGIN}/_share/#t=${encodeURIComponent(TEXT)}`;
/** Everything the document holds, hidden parts and attributes included. */
const markup = (page: Page) => page.evaluate(() => document.documentElement.outerHTML);

for (const [name, link] of [
  ['with a photo', LINK],
  ['without a photo', TEXT_LINK],
] as const) {
  test(`shows a signed-out reader no post, ${name}`, async ({ page }) => {
    await device(page, { signedIn: false });
    const requests = await serve(page);
    await page.goto(link);
    await expect(page.getByText(SIGN_IN)).toBeVisible();
    await expect(page.getByRole('link', { name: 'Sign in' })).toHaveAttribute('href', '/');
    expect(await markup(page)).not.toContain('Amina');
    await expect(page.getByRole('button')).toHaveCount(0);
    expect(requests).toEqual([]);
  });

  test(`shows no post until a failed sign-in check recovers, ${name}`, async ({ page }) => {
    await device(page);
    let restarted = false;
    await serve(page, (route) => {
      if (!route.request().url().endsWith(REFRESH)) return photo(route);
      if (restarted) return route.fulfill({ json: { access_token: 'new' } });
      restarted = true;
      return route.fulfill({ status: 502 });
    });
    await page.goto(link);
    await expect(page.getByText(UNCONFIRMED)).toBeVisible();
    await expect(page.getByRole('link', { name: 'Sign in' })).toBeHidden();
    expect(await markup(page)).not.toContain('Amina');
    await page.getByRole('button', { name: 'Try again' }).click();
    await expect(page.locator('#post')).toHaveText(SHOWN_TEXT, { useInnerText: true });
    await expect(page.getByRole('heading', { level: 1 })).toBeFocused();
  });
}

test('checks the sign-in with one refresh and loads the photo with its token', async ({ page }) => {
  await device(page);
  const requests = await serve(page, (route) => {
    const request = route.request();
    const authorization = request.headers()['authorization'];
    if (isRefresh(route)) {
      expect(request.method()).toBe('POST');
      expect(authorization).toBe('Bearer again');
      return token(route);
    }
    return authorization === 'Bearer new' ? photo(route) : route.fulfill({ status: 401 });
  });
  await page.goto(LINK);
  await expect(image(page)).toBeVisible();
  expect(requests).toEqual([REFRESH, PHOTO_PATH]);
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
      if (isRefresh(route) || failed) return signedInApi(route);
      failed = true;
      return first(route);
    });
    await page.goto(LINK);
    await expect(page.getByText('The photo did not load.')).toBeVisible();
    await expect(copyText(page)).toBeEnabled();
    await page.getByRole('button', { name: 'Try again' }).click();
    await expect(page.getByRole('heading', { level: 1 })).toBeFocused();
    await expect(image(page)).toBeVisible();
    await expect(page.locator('#post')).toHaveText(SHOWN_TEXT, { useInnerText: true });
    await share(page).click();
    await expect.poll(() => shared(page)).toHaveLength(1);
  });
}

test('takes the post off the page when the photo request finds the reader signed out', async ({
  page,
}) => {
  await device(page);
  let refreshed = false;
  await serve(page, (route) => {
    if (!isRefresh(route) || refreshed) return route.fulfill({ status: 401 });
    refreshed = true;
    return token(route);
  });
  await page.goto(LINK);
  await expect(page.getByText(SIGN_IN)).toBeVisible();
  expect(await markup(page)).not.toContain('Amina');
});

test('gives up on a photo that never arrives, and tries again', async ({ page }) => {
  await device(page);
  await page.clock.install();
  let answered = false;
  const requests = await serve(page, (route) =>
    isRefresh(route) || answered ? signedInApi(route) : undefined,
  );
  await page.goto(LINK);
  await expect.poll(() => requests).toEqual([REFRESH, PHOTO_PATH]);
  await page.clock.fastForward(30_000);
  await expect(page.getByText('The photo did not load.')).toBeVisible();
  answered = true;
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(image(page)).toBeVisible();
});

test('gives up on a sign-in check that never answers', async ({ page }) => {
  await device(page);
  await page.clock.install();
  const requests = await serve(page, () => undefined);
  await page.goto(LINK);
  await expect.poll(() => requests).toEqual([REFRESH]);
  await page.clock.fastForward(30_000);
  await expect(page.getByText(UNCONFIRMED)).toBeVisible();
});

test('copies the photo as a PNG and the text as the post', async ({ browser }) => {
  // Reading the image back needs the permission to.
  const context = await browser.newContext({
    permissions: ['clipboard-read', 'clipboard-write'],
  });
  const page = await context.newPage();
  await device(page);
  await serve(page);
  await page.goto(LINK);
  await copyPhoto(page).click();
  await expect(page.getByRole('status')).toHaveText('Photo copied. Paste it into the chat.');
  const copied = await page.evaluate(async () => {
    // The stub replaced navigator.clipboard, not the native read on its prototype.
    const items = await Clipboard.prototype.read.call(window.nativeClipboard);
    const blob = await items[0]!.getType('image/png');
    const { width, height } = await createImageBitmap(blob);
    return { types: items.flatMap((item) => item.types), width, height };
  });
  expect(copied).toEqual({ types: ['image/png'], width: 48, height: 64 });
  await copyText(page).click();
  await expect(page.getByRole('status')).toHaveText('Text copied.');
  expect(await page.evaluate(() => window.copied)).toEqual([TEXT]);
  await context.close();
});

test('says when the photo is not copied', async ({ page }) => {
  await device(page);
  await page.addInitScript(() => {
    window.ClipboardItem = class {} as unknown as typeof ClipboardItem;
    navigator.clipboard.write = () => Promise.reject(new DOMException('no', 'NotAllowedError'));
  });
  await serve(page);
  await page.goto(LINK);
  await copyPhoto(page).click();
  await expect(page.getByRole('status')).toHaveText('The photo was not copied. Save it instead.');
});

test('leaves only saving the photo where images cannot be copied', async ({ page }) => {
  await device(page, { images: false });
  await serve(page);
  await page.goto(LINK);
  await expect(image(page)).toBeVisible();
  await expect(copyPhoto(page)).toBeHidden();
  await expect(page.getByRole('link', { name: 'Save photo' })).toBeVisible();
});

test('asks for the saved photo where it can be neither shared nor copied', async ({ page }) => {
  await device(page, { files: false, images: false });
  await serve(page);
  await page.goto(LINK);
  await expect(
    page.getByText('Save the photo and send it in the chat, then paste the text under it.'),
  ).toBeVisible();
  await expect(page.getByText('Paste the photo into the chat')).toBeHidden();
});

/** The lines each visible button's label takes. */
const labelLines = (page: Page) =>
  page.locator('.button:visible').evaluateAll((buttons) =>
    buttons.map((button) => {
      const range = document.createRange();
      range.selectNodeContents(button);
      const lines = new Set([...range.getClientRects()].map((rect) => Math.round(rect.top)));
      return [button.textContent?.trim(), lines.size];
    }),
  );
const oneLine = (...names: string[]) => names.map((name) => [name, 1]);
const COPIES = ['Copy photo', 'Copy text'];

for (const [state, options, names] of [
  ['ready', {}, ['Share', ...COPIES]],
  ['unsupported', { files: false }, COPIES],
] as const) {
  test(`keeps every button label on one line at 320 px, ${state}`, async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 720 });
    await device(page, options);
    await serve(page);
    await page.goto(LINK);
    await expect(copyPhoto(page)).toBeEnabled();
    expect(await labelLines(page)).toEqual(oneLine(...names));
    const [photoBox, textBox] = await Promise.all(
      [copyPhoto(page), copyText(page)].map((b) => b.boundingBox()),
    );
    expect(textBox?.y).toBe(photoBox?.y);
  });
}

test('wraps a whole copy button where the two do not fit a row', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 720 });
  await device(page);
  await serve(page);
  await page.goto(LINK);
  await expect(copyPhoto(page)).toBeEnabled();
  await page.addStyleTag({ content: 'html { font-size: 150% }' });
  expect(await labelLines(page)).toEqual(oneLine('Share', ...COPIES));
  const [row, photoBox, textBox] = await Promise.all(
    [page.locator('.copies'), copyPhoto(page), copyText(page)].map((l) => l.boundingBox()),
  );
  expect(textBox!.y).toBeGreaterThan(photoBox!.y);
  expect([photoBox!.width, textBox!.width]).toEqual([row!.width, row!.width]);
});

for (const [name, options, hint] of [
  ['paste', { files: false }, 'Paste the photo into the chat'],
  ['save', { files: false, images: false }, 'Save the photo and send it'],
] as const) {
  test(`sets the ${name} hint with the actions, apart from the post`, async ({ page }) => {
    await device(page, options);
    await serve(page);
    await page.goto(LINK);
    const line = page.locator('.actions > p', { hasText: hint });
    await expect(line).toBeVisible();
    const colour = (l: ReturnType<Page['locator']>) =>
      l.evaluate((node) => getComputedStyle(node).color);
    expect(await colour(line)).toBe(await colour(page.locator('footer a')));
    expect(await colour(line)).not.toBe(await colour(page.locator('#post')));
  });
}

test('checks the sign-in again on a page restored from the history', async ({ page }) => {
  await device(page);
  await serve(page);
  await page.goto(LINK);
  await expect(image(page)).toBeVisible();
  // Playwright's Chromium has no back/forward cache: the event it fires is sent by hand, to
  // a page whose reader has signed out since.
  await page.evaluate(() => localStorage.clear());
  await page.addInitScript(() => localStorage.clear());
  await page.evaluate(() =>
    window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true })),
  );
  await expect(page.getByText(SIGN_IN)).toBeVisible();
  expect(await markup(page)).not.toContain('Amina');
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
  expect(requests).toEqual([REFRESH, PHOTO_PATH, REFRESH, '/api/media/def456/thumbnail/1600']);
});

test('keeps everything in place from the sign-in check to ready', async ({ page }) => {
  await device(page);
  const gate = () => {
    let release = () => {};
    const held = new Promise<void>((done) => (release = done));
    return { held, release: () => release() };
  };
  const signIn = gate();
  const picture = gate();
  await serve(page, async (route) => {
    await (isRefresh(route) ? signIn : picture).held;
    await signedInApi(route);
  });
  await page.goto(LINK);
  const layout = () =>
    Promise.all(
      ['#photo', '#post', '#share', '#copy-photo', '#copy-text', '#save', 'footer'].map((s) =>
        page.locator(s).boundingBox(),
      ),
    );
  await expect(page.locator('#post')).toBeHidden();
  await expect(page.locator('#post')).toHaveAttribute('aria-hidden', 'true');
  await expect(share(page)).toBeDisabled();
  await expect(copyText(page)).toBeDisabled();
  await expect(page.locator('#photo')).toHaveAttribute('aria-busy', 'true');
  // #post and #save are invisible here, and a box is still measured.
  const checking = await layout();
  signIn.release();
  await expect(page.locator('#post')).toBeVisible();
  await expect(share(page)).toBeDisabled();
  expect(await layout()).toEqual(checking);
  picture.release();
  await expect(share(page)).toBeEnabled();
  expect(await layout()).toEqual(checking);
});

test('says when the link holds no post', async ({ page }) => {
  await device(page);
  const requests = await serve(page);
  await page.goto(`${ORIGIN}/_share/#m=abc123`);
  await expect(
    page.getByText('This link holds no post. Open the link in the latest email.'),
  ).toBeVisible();
  await expect(share(page)).toBeHidden();
  await expect(copyText(page)).toBeHidden();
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
    await copyText(page).click();
    await expect(page.getByRole('status')).toHaveText('Text copied.');
    expect(requests).toEqual([REFRESH]);
  });
}

test('offers only the text copy with no photo and no share sheet', async ({ page }) => {
  await device(page, { sheet: false });
  await serve(page);
  await page.goto(`${ORIGIN}/_share/#t=${encodeURIComponent(TEXT)}`);
  await expect(copyText(page)).toBeEnabled();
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

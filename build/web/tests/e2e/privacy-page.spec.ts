/**
 * The built privacy page (dist/e2e-privacy), served through page.route on a
 * fake origin so it has a localStorage to read the stored theme from.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, test } from '@playwright/test';

const URL = 'http://privacy.test/_privacy/';
const HTML = readFileSync(
  resolve(import.meta.dirname, '../../dist/e2e-privacy/pages/privacy/generated/index.html'),
  'utf-8',
);

test.beforeEach(async ({ page }) => {
  await page.route(URL, (route) => route.fulfill({ contentType: 'text/html', body: HTML }));
});

test('shows the policy under its headings', async ({ page }) => {
  await page.goto(URL);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Privacy policy');
  await expect(page.getByRole('heading', { level: 2 })).toHaveText([
    'What the site receives when you sign in',
    'What the site keeps',
    'What it is used for',
    'Who it is shared with',
    'In your browser',
    'Removing your information',
    'Contact',
    'Changes',
  ]);
});

test('links the contact address and the site', async ({ page }) => {
  await page.goto(URL);
  await expect(page.getByRole('link', { name: 'privacy@example.org' }).first()).toHaveAttribute(
    'href',
    'mailto:privacy@example.org',
  );
  await expect(page.getByRole('link', { name: 'Back to the site' })).toHaveAttribute('href', '/');
});

test('a long site title stays inside the header on a narrow viewport', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto(URL);
  const header = await page.locator('header').boundingBox();
  const title = await page.locator('header .title').boundingBox();
  expect(title!.y).toBeGreaterThanOrEqual(header!.y);
  expect(title!.y + title!.height).toBeLessThanOrEqual(header!.y + header!.height);
});

test('takes the dark theme from the stored settings', async ({ page }) => {
  await page.addInitScript(() =>
    localStorage.setItem('grampsjs_settings', JSON.stringify({ theme: 'dark' })),
  );
  await page.goto(URL);
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await expect(page.locator('meta[name="theme-color"]')).toHaveAttribute(
    'content',
    'rgb(35, 31, 30)',
  );
});

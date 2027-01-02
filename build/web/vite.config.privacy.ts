import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { defineConfig } from 'vite';
import { makeConfig } from './vite.shared.ts';
import { TITLE } from './src/error/pages.ts';
import { parseProviders, renderPrivacyPage } from './src/privacy/render.ts';

/**
 * Builds the privacy page from pages/privacy/shell.html and the facts in the
 * build environment, materialized like the error pages (vite.config.error.ts).
 */
const contact = process.env.PRIVACY_CONTACT_EMAIL?.trim();
if (!contact) {
  throw new Error('vite.config.privacy.ts requires PRIVACY_CONTACT_EMAIL.');
}

const shellPath = resolve(import.meta.dirname, 'pages/privacy/shell.html');
const shell = readFileSync(shellPath, 'utf-8');
const generatedDir = resolve(import.meta.dirname, 'pages/privacy/generated');
mkdirSync(generatedDir, { recursive: true });

const html = renderPrivacyPage(shell, {
  title: TITLE,
  domain: process.env.PRIMARY_DOMAIN?.trim() ?? '',
  contact,
  providers: parseProviders(process.env.OIDC_PROVIDERS ?? ''),
  userActivity: process.env.USER_ACTIVITY === 'true',
  // Unset says on, as the frontend does without the key.
  plugins: process.env.PLUGINS_ENABLED !== 'false',
  assistant: process.env.ASSISTANT === 'true',
  updated: new Date().toISOString().slice(0, 10),
});

if (html.includes('__GW_')) {
  throw new Error('vite.config.privacy.ts: unsubstituted __GW_*__ token remains in the page.');
}

const entryPath = resolve(generatedDir, 'index.html');
writeFileSync(entryPath, html);

export default defineConfig(makeConfig(entryPath, ['href="mailto:']));

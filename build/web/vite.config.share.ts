import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { defineConfig } from 'vite';
import { makeConfig } from './vite.shared.ts';
import { TITLE } from './src/error/pages.ts';
import { HEADER } from './src/shared/chrome.ts';
import { escapeHtml } from './src/shared/html.ts';

/**
 * Builds the share page from pages/share/shell.html, materialized like the error pages
 * (vite.config.error.ts). The page holds no data: a post arrives in the link's fragment.
 */
const shellPath = resolve(import.meta.dirname, 'pages/share/shell.html');
const generatedDir = resolve(import.meta.dirname, 'pages/share/generated');
mkdirSync(generatedDir, { recursive: true });

// Values go in through functions so a `$` in one stays literal.
const html = readFileSync(shellPath, 'utf-8')
  .replaceAll('__GW_HEADER__', () => HEADER)
  .replaceAll('__GW_TITLE__', () => escapeHtml(TITLE));

const entryPath = resolve(generatedDir, 'index.html');
writeFileSync(entryPath, html);

export default defineConfig(makeConfig(entryPath, ['id="post"']));

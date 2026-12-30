import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { runInNewContext } from 'node:vm';
import { describe, expect, it } from 'vitest';

/**
 * The CloudFront function behind the static pages' behaviors (modules/edge). The
 * cloudfront-js runtime takes one script with a global handler and no exports,
 * so the test evaluates the file as that runtime would.
 */
const source = readFileSync(
  resolve(import.meta.dirname, '../../../../modules/edge/functions/index_rewrite.js'),
  'utf-8',
);
const handler = runInNewContext(`${source}; handler`) as (event: { request: { uri: string } }) => {
  uri: string;
};

const rewrite = (uri: string): string => handler({ request: { uri } }).uri;

describe('index_rewrite', () => {
  it.each(['privacy', 'share'])(
    'serves the %s page for the directory URL, with or without the slash',
    (name) => {
      expect(rewrite(`/_${name}`)).toBe(`/_${name}/index.html`);
      expect(rewrite(`/_${name}/`)).toBe(`/_${name}/index.html`);
    },
  );

  it.each([
    '/_privacy/index.html',
    '/_share/index.html',
    '/_share/x',
    '/_share//',
    '/_status/public',
    '/_Share',
    '/_share2',
    '/_share-x',
    '/_share.js',
    '/_',
    '/share',
    '/x/_share',
  ])('leaves %s alone', (uri) => {
    expect(rewrite(uri)).toBe(uri);
  });
});

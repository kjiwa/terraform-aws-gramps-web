import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { runInNewContext } from 'node:vm';
import { describe, expect, it } from 'vitest';

/**
 * The CloudFront function behind /_privacy* (modules/edge/privacy.tf). The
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
  it('serves the page for the directory URL, with or without the slash', () => {
    expect(rewrite('/_privacy')).toBe('/_privacy/index.html');
    expect(rewrite('/_privacy/')).toBe('/_privacy/index.html');
  });

  it('leaves every other path under the behavior alone', () => {
    expect(rewrite('/_privacy/index.html')).toBe('/_privacy/index.html');
    expect(rewrite('/_privacyfoo')).toBe('/_privacyfoo');
  });
});

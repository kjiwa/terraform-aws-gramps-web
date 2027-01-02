/**
 * Builds the pages the e2e specs serve, independent of how `npm run build` was
 * invoked: the 502 error page with and without STATUS_PUBLIC_PAGE into
 * dist/e2e-error/{on,off}, a privacy page into dist/e2e-privacy and the share page into
 * dist/e2e-share.
 */
import { execFileSync } from 'node:child_process';

function build(config: string, outDir: string, env: Record<string, string>): void {
  execFileSync('npx', ['--no-install', 'vite', 'build', '--config', config, '--outDir', outDir], {
    env: { ...process.env, ...env },
    stdio: 'pipe',
  });
}

export default function globalSetup(): void {
  for (const [dir, flag] of [
    ['on', 'true'],
    ['off', 'false'],
  ] as const) {
    build('vite.config.error.ts', `dist/e2e-error/${dir}`, {
      GW_ERROR_CODE: '502',
      STATUS_PUBLIC_PAGE: flag,
    });
  }
  build('vite.config.privacy.ts', 'dist/e2e-privacy', {
    SITE_TITLE: 'The Extended Example Family Genealogy and Local History Archive',
    PRIMARY_DOMAIN: 'example.org',
    PRIVACY_CONTACT_EMAIL: 'privacy@example.org',
    OIDC_PROVIDERS: 'google,microsoft',
    USER_ACTIVITY: 'true',
    PLUGINS_ENABLED: 'true',
    ASSISTANT: 'true',
  });
  build('vite.config.share.ts', 'dist/e2e-share', {
    SITE_TITLE: 'The Extended Example Family Genealogy and Local History Archive',
  });
}

import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { parseProviders, renderPrivacyPage, type PrivacyFacts } from '../../src/privacy/render.ts';

const SHELL = readFileSync(resolve(process.cwd(), 'pages/privacy/shell.html'), 'utf-8');

const FACTS: PrivacyFacts = {
  title: 'Example Family',
  domain: 'example.org',
  updated: '2026-12-28',
  contact: 'privacy@example.org',
  providers: ['google', 'microsoft'],
  userActivity: true,
  plugins: true,
  assistant: true,
};

function render(overrides: Partial<PrivacyFacts> = {}): Document {
  const html = renderPrivacyPage(SHELL, { ...FACTS, ...overrides });
  expect(html).not.toContain('__GW_');
  return new DOMParser().parseFromString(html, 'text/html');
}

const text = (doc: Document) => doc.querySelector('article')?.textContent ?? '';

describe('renderPrivacyPage', () => {
  it('names both providers', () => {
    const body = text(render());
    expect(body).toContain('or with your Google or Microsoft account.');
    expect(body).toContain('The identifier Google or Microsoft uses');
    expect(body).toContain('does not keep your profile picture');
  });

  it.each([
    ['google', 'Google', 'Microsoft'],
    ['microsoft', 'Microsoft', 'Google'],
  ] as const)('names only %s when it is the one provider', (provider, named, other) => {
    const body = text(render({ providers: [provider] }));
    expect(body).toContain(`or with your ${named} account.`);
    expect(body).not.toContain(other);
  });

  it('says password only with no provider', () => {
    const body = text(render({ providers: [] }));
    expect(body).toContain('You can sign in with a password.');
    expect(body).toContain('along with the name and email address stored with it.');
    expect(body).not.toMatch(/Google|Microsoft|profile picture/);
  });

  it('mentions activity records when activity is on', () => {
    const body = text(render());
    expect(body).toContain('when you last used the site, for 365 days.');
    expect(body).toContain(
      'The people who run the site can see your name, your email address and when you last used',
    );
    expect(body).toContain('Sign-in records carry an account number');
  });

  it('claims no activity records when activity is off', () => {
    const body = text(render({ userActivity: false }));
    expect(body).not.toMatch(/last used|Sign-in records|365/);
    expect(body).toContain('The people who run the site can see your name and your email address.');
  });

  it.each([true, false])('says what maps and place search see with plugins %s', (plugins) => {
    const body = text(render({ plugins }));
    expect(body).toContain('Maps and place search come from services outside the site.');
    expect(body).not.toContain('No one.');
    expect(body).not.toContain('given to anyone outside the site');
  });

  it('says what a plugin can do when plugins are on', () => {
    const body = text(render());
    expect(body).toContain('A plugin runs in your browser only if you agree to it.');
    expect(body).toContain('read and change whatever you can in the tree');
    expect(body).toContain('an owner runs can also see your name and email address');
    expect(body).toContain('Opening the plugin settings contacts that server too.');
  });

  it('says nothing of plugins when they are off', () => {
    expect(text(render({ plugins: false }))).not.toContain('plugin');
  });

  it('says what the assistant sends and keeps when it is on', () => {
    const body = text(render());
    expect(body).toContain('sent to an AI model on Amazon Web Services');
    expect(body).toContain("Another relative's question can bring up records about you.");
    expect(body).toContain('Your conversations with the assistant stay there too');
    expect(body).toContain('any picture they attach');
    expect(body).toContain('which person in the tree they are');
    expect(body).toContain('keep it for a time, and review it, to check for abuse');
    expect(body).toContain('the next person to use that browser can read them');
  });

  it('says nothing of the assistant when it is off', () => {
    expect(text(render({ assistant: false }))).not.toMatch(/assistant|AI model/);
  });

  it('dates the page and names the site', () => {
    expect(render().querySelector('.updated')?.textContent).toBe(
      'Example Family, example.org. Last updated 28 December 2026.',
    );
  });

  it('names the site once when the title is the domain', () => {
    expect(render({ title: 'example.org' }).querySelector('.updated')?.textContent).toBe(
      'example.org. Last updated 28 December 2026.',
    );
  });

  it('links every occurrence of the contact address', () => {
    const links = render().querySelectorAll('a[href="mailto:privacy@example.org"]');
    expect(links).toHaveLength(2);
  });

  it('escapes a title and keeps a dollar sign literal', () => {
    const title = `<img src=x> $& "Family"`;
    const doc = render({ title });
    expect(doc.querySelector('img')).toBeNull();
    expect(doc.querySelector('header .title')?.textContent).toBe(title);
  });
});

describe('parseProviders', () => {
  it('reads none, one and both in a fixed order', () => {
    expect(parseProviders('')).toEqual([]);
    expect(parseProviders('microsoft')).toEqual(['microsoft']);
    expect(parseProviders('microsoft, google')).toEqual(['google', 'microsoft']);
  });

  it('rejects a provider the text cannot name', () => {
    expect(() => parseProviders('google,github')).toThrow('github');
  });
});

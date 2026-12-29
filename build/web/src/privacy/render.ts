import { HEADER } from '../shared/chrome.ts';
import { escapeHtml } from '../shared/html.ts';
import { PROVIDERS, policy, type PolicyFacts, type Provider } from './copy.ts';

export interface PrivacyFacts extends PolicyFacts {
  domain: string;
  /** The day the page was built, YYYY-MM-DD: its text follows the deployment's config. */
  updated: string;
}

/** The providers named in a comma-separated list, in a fixed order. */
export function parseProviders(list: string): Provider[] {
  const names = list
    .split(',')
    .map((name) => name.trim())
    .filter(Boolean);
  const unknown = names.filter((name) => !(PROVIDERS as string[]).includes(name));
  if (unknown.length) throw new Error(`Unknown sign-in provider: ${unknown.join(', ')}`);
  return PROVIDERS.filter((provider) => names.includes(provider));
}

function byline({ title, domain, updated }: PrivacyFacts): string {
  const date = new Intl.DateTimeFormat('en-GB', { dateStyle: 'long', timeZone: 'UTC' }).format(
    new Date(updated),
  );
  // An unset site title falls back to the domain, so the two can be the same.
  const site = [...new Set([title, domain])].filter(Boolean).map(escapeHtml).join(', ');
  return `${site}. Last updated <time datetime="${escapeHtml(updated)}">${date}</time>.`;
}

/** Escaped text with every occurrence of the contact address turned into a mailto link. */
function linked(text: string, contact: string): string {
  const address = escapeHtml(contact);
  return escapeHtml(text).split(address).join(`<a href="mailto:${address}">${address}</a>`);
}

function article(facts: PrivacyFacts): string {
  const { intro, sections } = policy(facts);
  const line = (text: string) => linked(text, facts.contact);
  const block = (content: string | string[]) =>
    typeof content === 'string'
      ? `<p>${line(content)}</p>`
      : `<ul>${content.map((item) => `<li>${line(item)}</li>`).join('')}</ul>`;
  return [
    `<p>${line(intro)}</p>`,
    ...sections.map(
      ({ heading, blocks }) => `<h2>${escapeHtml(heading)}</h2>${blocks.map(block).join('')}`,
    ),
  ].join('\n');
}

/** Fills the shell. Values go in through functions so a `$` in one stays literal. */
export function renderPrivacyPage(shell: string, facts: PrivacyFacts): string {
  return shell
    .replaceAll('__GW_HEADER__', () => HEADER)
    .replaceAll('__GW_TITLE__', () => escapeHtml(facts.title))
    .replaceAll('__GW_BYLINE__', () => byline(facts))
    .replaceAll('__GW_POLICY__', () => article(facts));
}

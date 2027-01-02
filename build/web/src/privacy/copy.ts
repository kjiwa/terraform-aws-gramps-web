/**
 * Text of the privacy policy. Consumed only at build time by
 * vite.config.privacy.ts; never shipped to the browser.
 */

const PROVIDER_NAMES = { google: 'Google', microsoft: 'Microsoft' };

export type Provider = keyof typeof PROVIDER_NAMES;

export const PROVIDERS = Object.keys(PROVIDER_NAMES) as Provider[];

export interface PolicyFacts {
  title: string;
  contact: string;
  providers: readonly Provider[];
  userActivity: boolean;
  plugins: boolean;
  assistant: boolean;
}

export interface Section {
  heading: string;
  /** A string is a paragraph; an array is a bulleted list. */
  blocks: (string | string[])[];
}

export interface Policy {
  intro: string;
  sections: Section[];
}

/** 'Google', 'Microsoft', 'Google or Microsoft', or '' with no provider. */
function providerNames(providers: readonly Provider[]): string {
  return providers.map((p) => PROVIDER_NAMES[p]).join(' or ');
}

function sentences(...parts: (string | false)[]): string {
  return parts.filter(Boolean).join(' ');
}

function received(names: string): Section {
  return {
    heading: 'What the site receives when you sign in',
    blocks: [
      names
        ? sentences(
            `You can sign in with a password, or with your ${names} account.`,
            `If you choose ${names}, that company asks your permission and then shares your basic profile with the site: your name, your email address and, where your account has one, your profile picture.`,
            `The site never sees your ${names} password, and it cannot read your mail, contacts, calendar or files.`,
          )
        : 'You can sign in with a password.',
    ],
  };
}

function kept(names: string, userActivity: boolean): Section {
  const items = ['Your name and email address.'];
  if (names)
    items.push(
      `The identifier ${names} uses for your account, so the site recognises you next time.`,
    );
  if (userActivity) items.push('When you signed in and when you last used the site, for 365 days.');
  return {
    heading: 'What the site keeps',
    blocks: names ? [items, 'The site does not keep your profile picture.'] : [items],
  };
}

function used(userActivity: boolean): Section {
  const visible = userActivity
    ? 'your name, your email address and when you last used the site'
    : 'your name and your email address';
  return {
    heading: 'What it is used for',
    blocks: [
      [
        'To recognise you and sign you in.',
        `To let an owner of the site approve a new account. The people who run the site can see ${visible}.`,
        'To send you email about your account, such as a password reset.',
      ],
      'There is no advertising and no tracking by other companies.',
    ],
  };
}

function shared(plugins: boolean, assistant: boolean): Section {
  const blocks = [
    "Your information is not sold, and the people who run the site give it to no one. The site runs on Amazon Web Services, which stores the data and delivers the site's email on the site's behalf.",
    "Maps and place search come from services outside the site. They see your browser's internet address and the area or place name you look up, but not your name or your account.",
  ];
  if (assistant)
    blocks.push(
      "The site has an AI assistant. When someone asks it something, their question, any picture they attach, the conversation so far, which person in the tree they are and the family tree records it looks up to answer are sent to an AI model on Amazon Web Services, which may process them in another country. Another relative's question can bring up records about you. Amazon says it does not share this with the company that made the model, and may keep it for a time, and review it, to check for abuse.",
    );
  if (plugins)
    blocks.push(
      "An owner of the site can add plugins: small programs, written by others, that add features. A plugin runs in your browser only if you agree to it. It comes from a server outside the site, which sees your browser's internet address. Opening the plugin settings contacts that server too. Once running, it can read and change whatever you can in the tree, and the site cannot stop it sending that elsewhere, so agree only to a plugin you trust. A plugin an owner runs can also see your name and email address.",
    );
  return { heading: 'Who it is shared with', blocks };
}

function browser(assistant: boolean): Section {
  return {
    heading: 'In your browser',
    blocks: [
      sentences(
        "While you are signed in, the site keeps your sign-in and your display settings in your browser's storage.",
        assistant &&
          'Your conversations with the assistant stay there too, even after you sign out, and the next person to use that browser can read them.',
        'It sets no advertising or tracking cookies.',
      ),
    ],
  };
}

function removal(names: string, facts: PolicyFacts): Section {
  const stored = names ? `the name, email address and ${names} link` : 'the name and email address';
  return {
    heading: 'Removing your information',
    blocks: [
      sentences(
        `Write to ${facts.contact} and your account will be deleted, along with ${stored} stored with it.`,
        'Anything you added to the family tree stays in the tree.',
        'Backups made before the deletion keep a copy until they expire.',
        facts.userActivity &&
          'Sign-in records carry an account number, not your name, and expire after 365 days.',
        names !== '' &&
          `You can also withdraw the site's access at any time in your ${names} account settings.`,
      ),
    ],
  };
}

export function policy(facts: PolicyFacts): Policy {
  const names = providerNames(facts.providers);
  return {
    intro: `${facts.title} is a private family tree. Only relatives whose accounts an owner of the site has approved can sign in, and nothing in the tree is shown to anyone else.`,
    sections: [
      received(names),
      kept(names, facts.userActivity),
      used(facts.userActivity),
      shared(facts.plugins, facts.assistant),
      browser(facts.assistant),
      removal(names, facts),
      {
        heading: 'Contact',
        blocks: [
          `Questions and requests: ${facts.contact}. The site is run by a member of the family.`,
        ],
      },
      {
        heading: 'Changes',
        blocks: ['If this policy changes, the new version appears here with a new date.'],
      },
    ],
  };
}

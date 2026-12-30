import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { beforeEach, describe, expect, it } from 'vitest';
import { show, writePost, type State } from '../../src/share/view.ts';

const SHELL = readFileSync(resolve(process.cwd(), 'pages/share/shell.html'), 'utf-8');
const TEXT = 'Birthdays, 3 to 9 January\nMon 4 Jan: <b>Amina Velji</b>';
const LINK = 'Share text only on WhatsApp';

beforeEach(() => {
  document.body.innerHTML = new DOMParser().parseFromString(SHELL, 'text/html').body.innerHTML;
  writePost(TEXT);
});

const element = (id: string) => document.getElementById(id) as HTMLElement;
const visible = (selector: string) =>
  [...document.querySelectorAll<HTMLElement>(selector)].filter((e) => !e.closest('[hidden]'));
const texts = (selector: string) => visible(selector).map((e) => e.textContent?.trim());
/** The card's paragraphs, then its actions, as a reader meets them. */
const copy = () => ({
  paragraphs: texts('article p:not(#post, #status)'),
  actions: texts('article a, article button'),
});

describe('show', () => {
  it.each<[State, string[], string[]]>([
    ['loading', [], ['Share', LINK]],
    ['ready', [], ['Share', LINK]],
    ['unsupported', ['This browser cannot share photos.'], ['Save photo', LINK]],
    [
      'signed-out',
      ['Sign in to load the photo, then open the emailed link again.'],
      ['Sign in', LINK],
    ],
    ['failed', ['The photo did not load.'], ['Try again', LINK]],
    ['text-share', [], ['Share', LINK]],
    ['text-link', [], [LINK]],
  ])('words the %s state', (state, paragraphs, actions) => {
    show(state);
    expect(copy()).toEqual({ paragraphs, actions });
    expect(visible('#post')).toHaveLength(1);
  });

  it('holds only the message with no post', () => {
    show('no-post');
    expect(copy()).toEqual({
      paragraphs: ['This link holds no post. Open the link in the latest email.'],
      actions: [],
    });
    expect(visible('#post, #photo')).toHaveLength(0);
  });

  it('disables Share and marks the photo busy only while loading', () => {
    show('loading');
    expect((element('share') as HTMLButtonElement).disabled).toBe(true);
    expect(element('photo').getAttribute('aria-busy')).toBe('true');
    expect(visible('#image')).toHaveLength(0);
    show('ready');
    expect((element('share') as HTMLButtonElement).disabled).toBe(false);
    expect(element('photo').getAttribute('aria-busy')).toBe('false');
    expect(visible('#image')).toHaveLength(1);
    expect(element('image').getAttribute('alt')).toBe('Photo for this post');
  });

  it.each<State>(['text-share', 'text-link'])('has no photo box in %s', (state) => {
    show(state);
    expect(visible('#photo')).toHaveLength(0);
  });

  it('links Sign in to the site and names the download', () => {
    expect(document.querySelector('#signed-out a')?.getAttribute('href')).toBe('/');
    expect(element('save').getAttribute('download')).toBe('photo.jpg');
    expect(element('status').getAttribute('aria-live')).toBe('polite');
  });

  it('moves focus to the heading when the focused control goes', () => {
    show('failed');
    element('retry').focus();
    show('loading');
    expect(document.activeElement).toBe(document.querySelector('h1'));
  });

  it('leaves focus on a control that stays', () => {
    show('loading');
    element('text-only').focus();
    show('ready');
    expect(document.activeElement).toBe(element('text-only'));
  });
});

describe('writePost', () => {
  it('sets the text as text and links it for WhatsApp', () => {
    expect(element('post').textContent).toBe(TEXT);
    expect(element('post').children).toHaveLength(0);
    expect(element('text-only').getAttribute('href')).toBe(
      `https://wa.me/?text=${encodeURIComponent(TEXT)}`,
    );
  });
});

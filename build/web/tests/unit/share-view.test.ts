import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { check, show, showPhoto, writePost, type State } from '../../src/share/view.ts';

const SHELL = readFileSync(resolve(process.cwd(), 'pages/share/shell.html'), 'utf-8');
const TEXT = 'Birthdays, 3 to 9 January\nMon 4 Jan: <b>Amina Velji</b>';
const COPIES = ['Copy photo', 'Copy text'];

const clipboard = (images: boolean) => {
  vi.stubGlobal('ClipboardItem', images ? class {} : undefined);
  vi.stubGlobal('navigator', { clipboard: { write: () => Promise.resolve() } });
};
afterEach(() => vi.unstubAllGlobals());

beforeEach(() => {
  clipboard(true);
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
  actions: texts('article a:not(#save:not([href])), article button'),
});

describe('show', () => {
  it.each<[State, string[], string[], boolean]>([
    ['loading', [], ['Share', ...COPIES], true],
    ['ready', [], ['Share', ...COPIES], true],
    ['unsupported', ['Paste the photo into the chat, then the text under it.'], COPIES, true],
    [
      'signed-out',
      ['Sign in to see this post, then open the emailed link again.'],
      ['Sign in'],
      false,
    ],
    ['unconfirmed', ['Your sign-in could not be checked.'], ['Try again'], false],
    ['failed', ['The photo did not load.'], ['Try again', 'Copy text'], true],
    ['text-share', [], ['Share', 'Copy text'], true],
    ['text-copy', [], ['Copy text'], true],
  ])('words the %s state', (state, paragraphs, actions, post) => {
    show(state);
    expect(copy()).toEqual({ paragraphs, actions });
    expect(visible('#post')).toHaveLength(post ? 1 : 0);
  });

  it.each<State>(['ready', 'unsupported'])('offers the photo to save in %s', (state) => {
    element('save').setAttribute('href', 'blob:photo');
    show(state);
    expect(texts('#save')).toEqual(['Save photo']);
  });

  it('offers no photo copy where images cannot be copied', () => {
    clipboard(false);
    show('ready');
    expect(copy().actions).toEqual(['Share', 'Copy text']);
  });

  it('asks for the saved photo where it cannot be copied', () => {
    clipboard(false);
    show('unsupported');
    expect(copy()).toEqual({
      paragraphs: ['Save the photo and send it in the chat, then paste the text under it.'],
      actions: ['Copy text'],
    });
  });

  it.each<State>(['loading', 'text-share', 'text-copy'])(
    'holds the place of an unread post while checking for %s',
    (layout) => {
      check(layout);
      expect(visible('#post')).toHaveLength(1);
      expect(element('post').getAttribute('aria-hidden')).toBe('true');
      expect(visible('button').map((b) => (b as HTMLButtonElement).disabled)).not.toContain(false);
      show(layout);
      expect(element('post').getAttribute('aria-hidden')).toBe('false');
    },
  );

  it('offers no copy of a photo that has no PNG', () => {
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:photo');
    showPhoto({ jpeg: new File(['x'], 'photo.jpg'), png: null });
    show('ready');
    expect(copy().actions).toEqual(['Share', 'Copy text', 'Save photo']);
    show('unsupported');
    expect(copy().paragraphs).toEqual([
      'Save the photo and send it in the chat, then paste the text under it.',
    ]);
  });

  it('holds only the message with no post', () => {
    show('no-post');
    expect(copy()).toEqual({
      paragraphs: ['This link holds no post. Open the link in the latest email.'],
      actions: [],
    });
    expect(visible('#post, #photo')).toHaveLength(0);
  });

  it('disables the buttons and marks the photo busy only while loading', () => {
    show('loading');
    const disabled = () =>
      ['share', 'copy-photo', 'copy-text'].map((id) => (element(id) as HTMLButtonElement).disabled);
    expect(disabled()).toEqual([true, true, true]);
    expect(element('photo').getAttribute('aria-busy')).toBe('true');
    expect(visible('#image')).toHaveLength(0);
    show('ready');
    expect(disabled()).toEqual([false, false, false]);
    expect(element('photo').getAttribute('aria-busy')).toBe('false');
    expect(visible('#image')).toHaveLength(1);
    expect(element('image').getAttribute('alt')).toBe('Photo for this post');
  });

  it.each<State>(['text-share', 'text-copy'])('has no photo box in %s', (state) => {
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

  it.each([
    ['recheck', 'unconfirmed', () => check('loading')],
    ['copy-photo', 'ready', () => show('signed-out')],
    ['copy-text', 'text-copy', () => show('signed-out')],
  ] as const)('moves focus to the heading when %s goes', (id, state, next) => {
    show(state);
    element(id).focus();
    expect(document.activeElement).toBe(element(id));
    next();
    expect(document.activeElement).toBe(document.querySelector('h1'));
  });

  it('leaves focus on a control that stays', () => {
    show('failed');
    element('copy-text').focus();
    show('text-copy');
    expect(document.activeElement).toBe(element('copy-text'));
  });
});

describe('writePost', () => {
  it('sets the text as text', () => {
    expect(element('post').textContent).toBe(TEXT);
    expect(element('post').children).toHaveLength(0);
  });

  it('shows a wholly marked line bold without its asterisks', () => {
    writePost('*Remembering*\nMon 4 Jan: *one*\n*one* and *two*\n\n*<img src=x>*');
    expect(element('post').textContent).toBe(
      'Remembering\nMon 4 Jan: *one*\n*one* and *two*\n\n<img src=x>',
    );
    const bold = [...element('post').querySelectorAll('*')];
    expect(bold.map((e) => [e.tagName, e.textContent])).toEqual([
      ['STRONG', 'Remembering'],
      ['STRONG', '<img src=x>'],
    ]);
  });
});

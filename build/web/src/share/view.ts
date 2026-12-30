/** Which parts of pages/share/shell.html each state shows. */
import type { Photo } from './photo.ts';
import { copiesImages } from './share.ts';

export type State =
  | 'no-post'
  | 'loading'
  | 'ready'
  | 'unsupported'
  | 'signed-out'
  | 'unconfirmed'
  | 'failed'
  | 'text-share'
  | 'text-copy';

const COPIES = ['copy-photo', 'copy-text'];

const SHOWN: Record<State, readonly string[]> = {
  'no-post': ['empty'],
  loading: ['photo', 'post', 'share', ...COPIES, 'save'],
  ready: ['photo', 'image', 'post', 'share', ...COPIES, 'save'],
  unsupported: ['photo', 'image', 'post', 'paste-hint', 'save-hint', ...COPIES, 'save'],
  'signed-out': ['photo', 'signed-out'],
  unconfirmed: ['photo', 'unconfirmed'],
  failed: ['photo', 'failed', 'post', 'copy-text'],
  'text-share': ['post', 'share', 'copy-text'],
  'text-copy': ['post', 'copy-text'],
};
const PARTS = [...new Set(Object.values(SHOWN).flat())];
const BUTTONS = ['share', ...COPIES];

export function element<T extends HTMLElement = HTMLElement>(id: string): T {
  const found = document.getElementById(id);
  if (!found) throw new Error(`The page has no #${id}`);
  return found as T;
}

function keepFocus(): void {
  const focused = document.activeElement;
  if (!focused || focused === document.body) return;
  if (focused.closest('[hidden], :disabled')) document.querySelector('h1')?.focus();
}

/** False where the browser cannot copy images, or the loaded photo has no PNG to copy. */
const copiesPhoto = () => copiesImages() && element('image').dataset.png !== 'none';

/** Some parts depend on whether the photo can be copied. */
function offered(id: string): boolean {
  if (id === 'copy-photo' || id === 'paste-hint') return copiesPhoto();
  return id !== 'save-hint' || !copiesPhoto();
}

function render(state: State, checking: boolean): void {
  for (const id of PARTS) {
    element(id).hidden = !offered(id) || !SHOWN[state].includes(id);
  }
  const busy = checking || state === 'loading';
  for (const id of BUTTONS) element<HTMLButtonElement>(id).disabled = busy;
  element('photo').setAttribute('aria-busy', String(busy));
  element('post').setAttribute('aria-hidden', String(checking));
  keepFocus();
}

export function show(state: State): void {
  render(state, false);
}

/** Holds the layout's place, its post unread, while the sign-in is checked. */
export function check(layout: State): void {
  render(layout, true);
}

// A line marked as WhatsApp marks bold (modules/notifier/lambda/post.py).
const HEADING = /^\*([^*]+)\*$/;

function postLine(line: string): Node | string {
  const title = HEADING.exec(line)?.[1];
  if (!title) return line;
  const heading = document.createElement('strong');
  heading.textContent = title;
  return heading;
}

export function writePost(text: string): void {
  const lines = text.split('\n').map(postLine);
  element('post').replaceChildren(...lines.flatMap((line, i) => (i ? ['\n', line] : [line])));
}

export function showPhoto({ jpeg, png }: Photo): void {
  const image = element<HTMLImageElement>('image');
  if (image.src.startsWith('blob:')) URL.revokeObjectURL(image.src);
  image.src = URL.createObjectURL(jpeg);
  image.dataset.png = png ? 'ready' : 'none';
  element<HTMLAnchorElement>('save').href = image.src;
}

/** Which parts of pages/share/shell.html each state shows. */
import { textUrl } from './post.ts';

export type State =
  | 'no-post'
  | 'loading'
  | 'ready'
  | 'unsupported'
  | 'signed-out'
  | 'failed'
  | 'text-share'
  | 'text-link';

const SHOWN: Record<State, readonly string[]> = {
  'no-post': ['empty'],
  loading: ['photo', 'post', 'share', 'text-only'],
  ready: ['photo', 'image', 'post', 'share', 'text-only'],
  unsupported: ['photo', 'image', 'post', 'unsupported', 'save', 'text-only'],
  'signed-out': ['photo', 'signed-out', 'post', 'text-only'],
  failed: ['photo', 'failed', 'post', 'text-only'],
  'text-share': ['post', 'share', 'text-only'],
  'text-link': ['post', 'text-only'],
};
const PARTS = [...new Set(Object.values(SHOWN).flat())];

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

export function show(state: State): void {
  for (const id of PARTS) element(id).hidden = !SHOWN[state].includes(id);
  element<HTMLButtonElement>('share').disabled = state === 'loading';
  element('photo').setAttribute('aria-busy', String(state === 'loading'));
  keepFocus();
}

export function writePost(text: string): void {
  element('post').textContent = text;
  element<HTMLAnchorElement>('text-only').href = textUrl(text);
}

export function showPhoto(file: File): void {
  const image = element<HTMLImageElement>('image');
  if (image.src.startsWith('blob:')) URL.revokeObjectURL(image.src);
  image.src = URL.createObjectURL(file);
  element<HTMLAnchorElement>('save').href = image.src;
}

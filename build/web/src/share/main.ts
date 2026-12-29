/**
 * Share page client script, downgraded to a blocking <script> like the error page's (see
 * src/error/main.ts): it applies the theme before first paint and waits for the DOM.
 */
import { applyTheme } from '../shared/apply-theme';
import { matchThemeColorToHeader } from '../shared/theme-color';
import { loadPhoto } from './photo.ts';
import { parseFragment, photoUrl } from './post.ts';
import { SignedOut } from './session.ts';
import { sharePost, sharesFiles } from './share.ts';
import { element, show, showPhoto, writePost } from './view.ts';

async function announce(message: Promise<string>): Promise<void> {
  element('status').textContent = '';
  element('status').textContent = await message;
}

async function load(url: string): Promise<File | null> {
  show('loading');
  try {
    const file = await loadPhoto(url);
    showPhoto(file);
    show(sharesFiles(file) ? 'ready' : 'unsupported');
    return file;
  } catch (error) {
    show(error instanceof SignedOut ? 'signed-out' : 'failed');
    return null;
  }
}

function start(): void {
  // Another emailed link in this tab changes only the fragment; a reload drops the old post,
  // its photo and any load still in flight.
  window.addEventListener('hashchange', () => location.reload());
  const post = parseFragment(location.hash);
  if (!post.text) {
    show('no-post');
    return;
  }
  writePost(post.text);

  let photo: File | null = null;
  element('share').addEventListener('click', () => void announce(sharePost(post.text, photo)));

  if (!post.media) {
    show(typeof navigator.share === 'function' ? 'text-share' : 'text-link');
    return;
  }
  const url = photoUrl(post.media, post.rect);
  const attempt = async () => {
    photo = await load(url);
  };
  element('retry').addEventListener('click', () => void attempt());
  void attempt();
}

applyTheme();
matchThemeColorToHeader();
document.addEventListener('DOMContentLoaded', start);

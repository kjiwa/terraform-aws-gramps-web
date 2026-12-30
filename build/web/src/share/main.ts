/**
 * Share page client script, downgraded to a blocking <script> like the error page's (see
 * src/error/main.ts): it applies the theme before first paint and waits for the DOM.
 */
import { applyTheme } from '../shared/apply-theme';
import { matchThemeColorToHeader } from '../shared/theme-color';
import { loadPhoto, type Photo } from './photo.ts';
import { parseFragment, photoUrl } from './post.ts';
import { confirmSession, SignedOut } from './session.ts';
import { copyPhoto, copyText, sharePost, sharesFiles } from './share.ts';
import { check, element, show, showPhoto, writePost, type State } from './view.ts';

async function announce(message: Promise<string>): Promise<void> {
  element('status').textContent = '';
  element('status').textContent = await message;
}

/** Shows a state that keeps the post from the reader, taking it off the page. */
function withhold(state: State): void {
  writePost('');
  show(state);
}

/** Puts the post on the page unread, and leaves it there only for a signed-in reader. */
async function confirmReader(text: string, layout: State): Promise<boolean> {
  writePost(text);
  check(layout);
  try {
    await confirmSession();
    return true;
  } catch (error) {
    withhold(error instanceof SignedOut ? 'signed-out' : 'unconfirmed');
    return false;
  }
}

async function load(url: string): Promise<Photo | null> {
  show('loading');
  try {
    const photo = await loadPhoto(url);
    showPhoto(photo);
    show(sharesFiles(photo.jpeg) ? 'ready' : 'unsupported');
    return photo;
  } catch (error) {
    if (error instanceof SignedOut) withhold('signed-out');
    else show('failed');
    return null;
  }
}

function start(): void {
  // Another emailed link in this tab changes only the fragment; a reload drops the old post,
  // its photo and any load still in flight.
  window.addEventListener('hashchange', () => location.reload());
  // A page restored from the back/forward cache still shows what a since signed-out reader saw.
  window.addEventListener('pageshow', (event) => {
    if (event.persisted) location.reload();
  });
  const post = parseFragment(location.hash);
  if (!post.text) {
    show('no-post');
    return;
  }
  const url = post.media ? photoUrl(post.media, post.rect) : null;
  const textState: State = typeof navigator.share === 'function' ? 'text-share' : 'text-copy';

  let photo: Photo | null = null;
  const attempt = async (url: string) => {
    photo = await load(url);
  };
  const open = async () => {
    if (!(await confirmReader(post.text, url ? 'loading' : textState))) return;
    if (url) await attempt(url);
    else show(textState);
  };

  element('share').addEventListener(
    'click',
    () => void announce(sharePost(post.text, photo?.jpeg ?? null)),
  );
  element('copy-text').addEventListener('click', () => void announce(copyText(post.text)));
  element('copy-photo').addEventListener('click', () => {
    if (photo?.png) void announce(copyPhoto(photo.png));
  });
  element('retry').addEventListener('click', () => {
    if (url) void attempt(url);
  });
  element('recheck').addEventListener('click', () => void open());
  void open();
}

applyTheme();
matchThemeColorToHeader();
document.addEventListener('DOMContentLoaded', start);

/**
 * The emailed link's fragment (modules/notifier/lambda/post.py share_url) and the URLs made
 * from it. Anyone can write a fragment, so each field is checked before it is used.
 */

export type Rect = readonly [number, number, number, number];

export interface Post {
  /** Empty when the link holds no post. */
  text: string;
  media: string | null;
  /** The photo's crop in percent: x1, y1, x2, y2. */
  rect: Rect | null;
}

function parseMedia(value: string | null): string | null {
  return value && /^[A-Za-z0-9]+$/.test(value) ? value : null;
}

function parseRect(value: string | null): Rect | null {
  if (!value || !/^\d+,\d+,\d+,\d+$/.test(value)) return null;
  const [x1, y1, x2, y2] = value.split(',').map(Number) as [number, number, number, number];
  return x1 < x2 && x2 <= 100 && y1 < y2 && y2 <= 100 ? [x1, y1, x2, y2] : null;
}

export function parseFragment(hash: string): Post {
  const fields = new URLSearchParams(hash.replace(/^#/, ''));
  return {
    text: fields.get('t') ?? '',
    media: parseMedia(fields.get('m')),
    rect: parseRect(fields.get('r')),
  };
}

export function photoUrl(media: string, rect: Rect | null): string {
  const crop = rect ? `/cropped/${rect.join('/')}` : '';
  return `/api/media/${media}${crop}/thumbnail/1600`;
}

export function textUrl(text: string): string {
  return `https://wa.me/?text=${encodeURIComponent(text)}`;
}

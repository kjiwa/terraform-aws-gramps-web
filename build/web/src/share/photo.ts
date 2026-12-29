/** The post's photo as a JPEG file: the server sends AVIF, which chat apps do not all take. */
import { authorizedFetch } from './session.ts';

const QUALITY = 0.9;
const LIMIT_MS = 30_000;

async function toJpeg(image: Blob): Promise<Blob> {
  const bitmap = await createImageBitmap(image);
  const canvas = document.createElement('canvas');
  canvas.width = bitmap.width;
  canvas.height = bitmap.height;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('No 2D canvas');
  // JPEG has no transparency, which would otherwise turn black.
  context.fillStyle = 'white';
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(bitmap, 0, 0);
  bitmap.close();
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error('No JPEG'))),
      'image/jpeg',
      QUALITY,
    ),
  );
}

/** The photo's bytes, or a failure once the limit passes, a token refresh included. */
async function download(url: string, limitMs: number): Promise<Blob> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), limitMs);
  try {
    const response = await authorizedFetch(url, controller.signal);
    if (!response.ok) throw new Error(`Photo: HTTP ${response.status}`);
    return await response.blob();
  } finally {
    clearTimeout(timer);
  }
}

export async function loadPhoto(url: string, limitMs = LIMIT_MS): Promise<File> {
  const jpeg = await toJpeg(await download(url, limitMs));
  return new File([jpeg], 'photo.jpg', { type: 'image/jpeg' });
}

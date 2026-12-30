/** The post's photo as a JPEG file: the server sends AVIF, which chat apps do not all take. */
import { authorizedFetch, withLimit } from './session.ts';
import { copiesImages } from './share.ts';

const QUALITY = 0.9;

export interface Photo {
  jpeg: File;
  /** For the clipboard, which takes no JPEG; null where there is none to copy. */
  png: Blob | null;
}

async function draw(image: Blob): Promise<HTMLCanvasElement> {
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
  return canvas;
}

function encode(canvas: HTMLCanvasElement, type: string, quality?: number): Promise<Blob> {
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error(`No ${type}`))),
      type,
      quality,
    ),
  );
}

/** The photo's bytes, or a failure once the limit passes, a token refresh included. */
function download(url: string, limitMs?: number): Promise<Blob> {
  return withLimit(async (signal) => {
    const response = await authorizedFetch(url, signal);
    if (!response.ok) throw new Error(`Photo: HTTP ${response.status}`);
    return response.blob();
  }, limitMs);
}

export async function loadPhoto(url: string, limitMs?: number): Promise<Photo> {
  const canvas = await draw(await download(url, limitMs));
  const [jpeg, png] = await Promise.all([
    encode(canvas, 'image/jpeg', QUALITY),
    // Only copying needs it, so its failure costs only that.
    copiesImages() ? encode(canvas, 'image/png').catch(() => null) : null,
  ]);
  return { jpeg: new File([jpeg], 'photo.jpg', { type: 'image/jpeg' }), png };
}

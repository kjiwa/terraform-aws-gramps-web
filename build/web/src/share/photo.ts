/** The post's photo as a JPEG file: the server sends AVIF, which chat apps do not all take. */
import { authorizedFetch } from './session.ts';

const QUALITY = 0.9;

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

export async function loadPhoto(url: string): Promise<File> {
  const response = await authorizedFetch(url);
  if (!response.ok) throw new Error(`Photo: HTTP ${response.status}`);
  const jpeg = await toJpeg(await response.blob());
  return new File([jpeg], 'photo.jpg', { type: 'image/jpeg' });
}

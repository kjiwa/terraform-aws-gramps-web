/** What one tap on Share or on a copy button does on this device. */

const COPIED = 'Caption copied. Paste it under the photo.';
const NOT_COPIED = 'The caption was not copied. Select the post above and copy it.';
const NOT_SHARED = 'The share sheet did not open.';
const PHOTO_COPIED = 'Photo copied. Paste it into the chat.';
const PHOTO_NOT_COPIED = 'The photo was not copied. Save it instead.';
const TEXT_COPIED = 'Text copied.';
const TEXT_NOT_COPIED = 'The text was not copied. Select the post above and copy it.';

type Sheet = 'shared' | 'closed' | 'failed';

function isIos(): boolean {
  const { userAgent, platform, maxTouchPoints } = navigator;
  return /iPhone|iPad|iPod/.test(userAgent) || (platform === 'MacIntel' && maxTouchPoints > 1);
}

export function sharesFiles(file: File): boolean {
  return (
    typeof navigator.share === 'function' &&
    typeof navigator.canShare === 'function' &&
    navigator.canShare({ files: [file] })
  );
}

export function copiesImages(): boolean {
  return typeof ClipboardItem === 'function' && typeof navigator.clipboard?.write === 'function';
}

async function copy(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

export async function copyText(text: string): Promise<string> {
  return (await copy(text)) ? TEXT_COPIED : TEXT_NOT_COPIED;
}

/** The image must be ready: the write needs the tap's user activation. */
export async function copyPhoto(png: Blob): Promise<string> {
  try {
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': png })]);
    return PHOTO_COPIED;
  } catch {
    return PHOTO_NOT_COPIED;
  }
}

async function openSheet(data: ShareData): Promise<Sheet> {
  try {
    await navigator.share(data);
    return 'shared';
  } catch (error) {
    return (error as Error).name === 'AbortError' ? 'closed' : 'failed';
  }
}

/** Copies the text and opens the share sheet; resolves to what to announce, if anything. */
export async function sharePost(text: string, file: File | null): Promise<string> {
  // WhatsApp on iOS drops the image when text is shared with it.
  const photoAlone = file !== null && isIos();
  const data: ShareData = file ? { files: [file], ...(photoAlone ? {} : { text }) } : { text };
  // Both need the tap's user activation: neither may wait for the other.
  const copying = copy(text);
  const sharing = openSheet(data);
  const [copied, sheet] = await Promise.all([copying, sharing]);
  if (sheet === 'failed') return NOT_SHARED;
  if (sheet === 'closed' || !photoAlone) return '';
  return copied ? COPIED : NOT_COPIED;
}

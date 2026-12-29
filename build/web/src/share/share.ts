/** What one tap on Share does on this device. */

const COPIED = 'Caption copied. Paste it under the photo.';
const NOT_COPIED = 'The caption was not copied. Select the post above and copy it.';
const NOT_SHARED = 'The share sheet did not open.';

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

async function copy(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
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

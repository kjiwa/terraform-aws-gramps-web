import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  copiesImages,
  copyPhoto,
  copyText,
  sharePost,
  sharesFiles,
} from '../../src/share/share.ts';

const AGENTS = {
  android: 'Mozilla/5.0 (Linux; Android 14) Chrome/130 Mobile Safari/537.36',
  iphone: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/604.1',
  ipad: 'Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) Safari/604.1',
  ipod: 'Mozilla/5.0 (iPod touch; CPU iPhone OS 15_0 like Mac OS X) Safari/604.1',
  mac: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Safari/605.1',
};
const COPIED = 'Caption copied. Paste it under the photo.';
const FILE = new File(['jpeg'], 'photo.jpg', { type: 'image/jpeg' });

interface Browser {
  userAgent?: string;
  platform?: string;
  maxTouchPoints?: number;
  share?: (data?: ShareData) => Promise<void>;
  canShare?: (data?: ShareData) => boolean;
  clipboard?:
    | {
        writeText: (text: string) => Promise<void>;
        write?: (items: unknown[]) => Promise<void>;
      }
    | undefined;
}

function browser(overrides: Browser = {}) {
  const stub = {
    userAgent: AGENTS.android,
    platform: 'Linux armv81',
    maxTouchPoints: 5,
    share: vi.fn((_data?: ShareData) => Promise.resolve()),
    canShare: vi.fn((_data?: ShareData) => true),
    clipboard: { writeText: vi.fn((_text: string) => Promise.resolve()) },
    ...overrides,
  };
  vi.stubGlobal('navigator', stub);
  return stub;
}

const rejected = (name: string) => () => Promise.reject(new DOMException('no', name));

afterEach(() => vi.unstubAllGlobals());

describe('sharePost', () => {
  it('copies the text and shares the photo with it', async () => {
    const stub = browser();
    expect(await sharePost('hello', FILE)).toBe('');
    expect(stub.clipboard?.writeText).toHaveBeenCalledWith('hello');
    expect(stub.share).toHaveBeenCalledWith({ files: [FILE], text: 'hello' });
  });

  it('starts the copy and the share sheet within the tap', () => {
    const stub = browser({ clipboard: { writeText: vi.fn(() => new Promise<void>(() => {})) } });
    void sharePost('hello', FILE);
    expect(stub.share).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['iPhone', { userAgent: AGENTS.iphone }],
    ['iPad', { userAgent: AGENTS.ipad }],
    ['iPod', { userAgent: AGENTS.ipod }],
    ['iPad as a Mac', { userAgent: AGENTS.mac, platform: 'MacIntel', maxTouchPoints: 5 }],
  ])('shares the photo alone on %s and says the caption is copied', async (_name, device) => {
    const stub = browser(device);
    expect(await sharePost('hello', FILE)).toBe(COPIED);
    expect(stub.share).toHaveBeenCalledWith({ files: [FILE] });
  });

  it('shares the text too on a Mac without a touch screen', async () => {
    const stub = browser({ userAgent: AGENTS.mac, platform: 'MacIntel', maxTouchPoints: 0 });
    expect(await sharePost('hello', FILE)).toBe('');
    expect(stub.share).toHaveBeenCalledWith({ files: [FILE], text: 'hello' });
  });

  it('does not claim a copy that failed on iOS', async () => {
    const stub = browser({
      userAgent: AGENTS.iphone,
      clipboard: { writeText: rejected('NotAllowedError') },
    });
    expect(await sharePost('hello', FILE)).toBe(
      'The caption was not copied. Select the post above and copy it.',
    );
    expect(stub.share).toHaveBeenCalledTimes(1);
  });

  it('shares without a clipboard', async () => {
    const stub = browser({ clipboard: undefined });
    expect(await sharePost('hello', FILE)).toBe('');
    expect(stub.share).toHaveBeenCalledTimes(1);
  });

  it.each([AGENTS.android, AGENTS.iphone])('says nothing when the sheet is closed', async (ua) => {
    browser({ userAgent: ua, share: rejected('AbortError') });
    expect(await sharePost('hello', FILE)).toBe('');
  });

  it('says when the share sheet did not open', async () => {
    browser({ share: rejected('NotAllowedError') });
    expect(await sharePost('hello', FILE)).toBe('The share sheet did not open.');
  });

  it.each([AGENTS.android, AGENTS.iphone])('shares the text alone with no photo', async (ua) => {
    const stub = browser({ userAgent: ua });
    expect(await sharePost('hello', null)).toBe('');
    expect(stub.share).toHaveBeenCalledWith({ text: 'hello' });
  });
});

describe('sharesFiles', () => {
  it('asks the browser about the file', () => {
    const stub = browser();
    expect(sharesFiles(FILE)).toBe(true);
    expect(stub.canShare).toHaveBeenCalledWith({ files: [FILE] });
  });

  it.each([
    ['refuses files', { canShare: () => false }],
    ['has no canShare', { canShare: undefined }],
    ['has no share', { share: undefined }],
  ])('is false when the browser %s', (_name, lacking) => {
    browser(lacking);
    expect(sharesFiles(FILE)).toBe(false);
  });
});

describe('copyText', () => {
  it('copies the text and says so', async () => {
    const stub = browser();
    expect(await copyText('hello')).toBe('Text copied.');
    expect(stub.clipboard?.writeText).toHaveBeenCalledWith('hello');
  });

  it.each([
    ['is refused', { writeText: rejected('NotAllowedError') }],
    ['is missing', undefined],
  ])('says when the clipboard %s', async (_name, clipboard) => {
    browser({ clipboard });
    expect(await copyText('hello')).toBe(
      'The text was not copied. Select the post above and copy it.',
    );
  });
});

const PNG = new Blob(['png'], { type: 'image/png' });

class Item {
  constructor(readonly data: Record<string, Blob>) {}
}

function imageClipboard(write = vi.fn((_items: unknown[]) => Promise.resolve())) {
  vi.stubGlobal('ClipboardItem', Item);
  browser({ clipboard: { writeText: () => Promise.resolve(), write } });
  return write;
}

describe('copyPhoto', () => {
  it('writes one PNG within the tap and says so', async () => {
    const write = imageClipboard();
    const copying = copyPhoto(PNG);
    expect(write).toHaveBeenCalledWith([new Item({ 'image/png': PNG })]);
    expect(await copying).toBe('Photo copied. Paste it into the chat.');
  });

  it('says when the photo was not copied', async () => {
    imageClipboard(vi.fn(rejected('NotAllowedError')));
    expect(await copyPhoto(PNG)).toBe('The photo was not copied. Save it instead.');
  });
});

describe('copiesImages', () => {
  it('needs ClipboardItem and clipboard.write', () => {
    imageClipboard();
    expect(copiesImages()).toBe(true);
  });

  it.each([
    ['ClipboardItem', () => vi.stubGlobal('ClipboardItem', undefined)],
    ['clipboard.write', () => browser()],
    ['a clipboard', () => browser({ clipboard: undefined })],
  ])('is false without %s', (_name, remove) => {
    imageClipboard();
    remove();
    expect(copiesImages()).toBe(false);
  });
});

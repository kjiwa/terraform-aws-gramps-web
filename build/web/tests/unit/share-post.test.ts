import { describe, expect, it } from 'vitest';
import { parseFragment, photoUrl, textUrl } from '../../src/share/post.ts';

const parse = (fields: string) => parseFragment(`#${fields}`);

describe('parseFragment', () => {
  it('reads the link the notifier writes', () => {
    const post = parse('m=a1B2c3&r=10,5,60,90&t=Mon%204%20Jan%3A%20A%20%2B%20B%0A%26%23%3D%25');
    expect(post).toEqual({
      media: 'a1B2c3',
      rect: [10, 5, 60, 90],
      text: 'Mon 4 Jan: A + B\n&#=%',
    });
  });

  it.each(['', '#', '#m=abc', '#t=', '#m=abc&t='])('has no text in "%s"', (hash) => {
    expect(parseFragment(hash).text).toBe('');
  });

  it.each(['', '../x', 'a%2Fb', 'a-b', 'a%20b', 'a_b'])('has no photo for m="%s"', (media) => {
    expect(parse(`m=${media}&t=x`).media).toBeNull();
  });

  it.each([
    '',
    '1,2,3',
    '1,2,3,4,5',
    '-1,0,50,50',
    '0,0,101,50',
    '0,0,50,101',
    '50,0,50,60',
    '60,0,50,60',
    '0,60,50,60',
    '0,0,50.5,60',
    '0,0,5e1,60',
    '0, 0,50,60',
    'a,b,c,d',
    ',,,',
  ])('shows the whole photo for r="%s"', (rect) => {
    expect(parse(`m=abc&r=${rect}&t=x`)).toEqual({ media: 'abc', rect: null, text: 'x' });
  });

  it('accepts a rectangle covering everything', () => {
    expect(parse('m=abc&r=0,0,100,100&t=x').rect).toEqual([0, 0, 100, 100]);
  });
});

describe('photoUrl', () => {
  it('asks for the cropped thumbnail with a rectangle', () => {
    expect(photoUrl('abc', [10, 5, 60, 90])).toBe(
      '/api/media/abc/cropped/10/5/60/90/thumbnail/1600',
    );
  });

  it('asks for the whole thumbnail without one', () => {
    expect(photoUrl('abc', null)).toBe('/api/media/abc/thumbnail/1600');
  });
});

describe('textUrl', () => {
  it('has the form the notifier emails', () => {
    expect(textUrl('A b\n&c')).toBe('https://wa.me/?text=A%20b%0A%26c');
  });
});

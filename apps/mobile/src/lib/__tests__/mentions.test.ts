import { splitMentions } from '../mentions';

describe('splitMentions', () => {
  it('cuts the text at each @handle and loses nothing', () => {
    const text = 'Love this, @nova_chef! Also @mike_surf and @x';
    const segments = splitMentions(text);
    expect(segments.map((s) => s.text).join('')).toBe(text);
    expect(segments.filter((s) => s.handle).map((s) => s.handle)).toEqual([
      'nova_chef',
      'mike_surf',
    ]);
  });

  it('is plain text when there is no mention', () => {
    expect(splitMentions('no handles here')).toEqual([{ text: 'no handles here' }]);
    expect(splitMentions('')).toEqual([]);
  });

  it('ignores an @ inside an address or a longer word', () => {
    expect(splitMentions('mail me at sam@example.com').some((s) => s.handle)).toBe(false);
    expect(splitMentions('@@nova_chef').some((s) => s.handle)).toBe(false);
    expect(splitMentions('(@nova_chef)')[1]).toEqual({ text: '@nova_chef', handle: 'nova_chef' });
  });
});

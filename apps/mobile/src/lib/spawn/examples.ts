/**
 * Greyed examples shown as placeholders in the spawn form, never typed into a field. They
 * are deliberately far apart: ages, places, styles and tones. Every character is an
 * original adult, and every example fits its field's limit.
 */
export const EXAMPLES = {
  name: ['Mochi', 'Rosalind', 'Dax', 'Oma Greta', 'Zephyr'],
  age: ['19', '24', '31', '47', '68'],
  genderText: ['agender', 'genderfluid', 'trans woman', 'trans man', 'demigirl'],
  look: [
    'A woman in her 70s with silver braids, a patched denim jacket and kind, tired eyes, soft cartoon style.',
    'A tall, lanky man in his 20s with neon sneakers, a yellow raincoat and a shaved head, bold flat colours.',
    'A round cat-person in a mustard scarf, big sleepy eyes, warm watercolour look.',
    'A sharp-suited fox in her 40s with round glasses and a silver briefcase, clean graphic style.',
    'A barefoot surfer in his 30s, sun-bleached hair, a faded tattoo of a wave, sketchy ink lines.',
  ],
  personality: [
    'Gentle and stubborn. Hums while she works, remembers everyone’s birthday, and never admits she is tired.',
    'Loud, restless and secretly shy. Starts ten projects a week and finishes the funniest one.',
    'Dry, precise and quietly romantic. Reads the small print for fun and cries at train stations.',
    'Endlessly curious. Asks strangers about their day and writes the answers on his arm.',
    'Calm like deep water, until someone mentions pineapple on pizza.',
  ],
  voice: [
    'Soft and poetic',
    'Fast, sarcastic, lots of exclamation marks',
    'Slow and warm, like a grandmother telling a story',
    'Short sentences. Deadpan. Never explains the joke',
    'Cheerful and a little chaotic, talks to the camera like an old friend',
  ],
  story: [
    'Wakes up in a tea shop in Tokyo with no memory of the night before, and a very good scarf.',
    'Just inherited a failing bakery in a small Portuguese town and has three weeks to save it.',
    'Left a corporate job in Lagos to tour the country by bus, collecting recipes from strangers.',
    'Lives alone on a lighthouse island and has started answering letters meant for someone else.',
    'Moved to Berlin at 60 to finally learn the drums, and joined a band of teenagers.',
  ],
} as const;

export type ExampleField = keyof typeof EXAMPLES;

/** One example per field, each chosen at random. `random` is for tests. */
export function pickExamples(random: () => number = Math.random): Record<ExampleField, string> {
  const pick = (list: readonly string[]) => list[Math.floor(random() * list.length)]!;
  return {
    name: pick(EXAMPLES.name),
    age: pick(EXAMPLES.age),
    genderText: pick(EXAMPLES.genderText),
    look: pick(EXAMPLES.look),
    personality: pick(EXAMPLES.personality),
    voice: pick(EXAMPLES.voice),
    story: pick(EXAMPLES.story),
  };
}

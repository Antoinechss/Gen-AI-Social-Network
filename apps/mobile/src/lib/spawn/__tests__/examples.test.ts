import { LIMITS } from '../draft';
import { EXAMPLES, pickExamples, type ExampleField } from '../examples';

const FIELDS = Object.keys(EXAMPLES) as ExampleField[];

describe('the placeholder examples', () => {
  it('give each field about five different ones', () => {
    for (const field of FIELDS) {
      expect(EXAMPLES[field].length).toBeGreaterThanOrEqual(5);
      expect(new Set(EXAMPLES[field]).size).toBe(EXAMPLES[field].length);
    }
  });

  it('fit the limit of their field, so they could be sent as they are', () => {
    const limits: Record<ExampleField, number> = {
      name: LIMITS.nameMax,
      age: 2,
      genderText: LIMITS.genderMax,
      look: LIMITS.textMax,
      personality: LIMITS.personalityMax,
      voice: LIMITS.voiceMax,
      story: LIMITS.textMax,
    };
    for (const field of FIELDS) {
      for (const example of EXAMPLES[field]) {
        expect(example.length).toBeLessThanOrEqual(limits[field]);
      }
    }
  });

  it('pick one per field, at random', () => {
    const first = pickExamples(() => 0);
    const last = pickExamples(() => 0.999);
    for (const field of FIELDS) {
      expect(first[field]).toBe(EXAMPLES[field][0]);
      expect(last[field]).toBe(EXAMPLES[field][EXAMPLES[field].length - 1]);
    }
    const seen = new Set(Array.from({ length: 60 }, () => pickExamples().look));
    expect(seen.size).toBeGreaterThan(1);
  });
});

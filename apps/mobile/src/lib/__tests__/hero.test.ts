import { openFrom, useHero } from '../hero';

const press = (measure?: (done: (...box: number[]) => void) => void) =>
  ({ currentTarget: { measureInWindow: measure } }) as never;

beforeEach(() => useHero.getState().clear());

it('starts the hero from where the picture is, then navigates', () => {
  const order: string[] = [];
  const event = press((done) => {
    order.push('measured');
    done(30, 200, 120, 150);
  });
  openFrom(event, 'thumb.jpg', () => order.push(`go:${useHero.getState().hero?.uri}`), false);
  expect(order).toEqual(['measured', 'go:thumb.jpg']);
  expect(useHero.getState().hero).toMatchObject({ x: 30, y: 200, width: 120, height: 150 });
});

it('just navigates when motion is reduced', () => {
  const go = jest.fn();
  openFrom(
    press((done) => done(0, 0, 10, 10)),
    'thumb.jpg',
    go,
    true,
  );
  expect(go).toHaveBeenCalledTimes(1);
  expect(useHero.getState().hero).toBeNull();
});

it('just navigates when the picture cannot be measured, or has no size', () => {
  const go = jest.fn();
  openFrom(press(undefined), 'a.jpg', go, false);
  openFrom(undefined, 'a.jpg', go, false);
  openFrom(
    press((done) => done(0, 0, 0, 0)),
    'a.jpg',
    go,
    false,
  );
  expect(go).toHaveBeenCalledTimes(3);
  expect(useHero.getState().hero).toBeNull();
});

it('gives each hero its own key, so a second one restarts', () => {
  const box = { uri: 'a', x: 0, y: 0, width: 1, height: 1 };
  useHero.getState().start(box);
  const first = useHero.getState().hero?.key;
  useHero.getState().start(box);
  expect(useHero.getState().hero?.key).not.toBe(first);
});

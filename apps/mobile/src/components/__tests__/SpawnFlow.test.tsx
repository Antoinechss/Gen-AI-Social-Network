import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { router } from 'expo-router';

import SpawnFlowScreen from '@/app/spawn-flow';
import { useAuthStore } from '@/auth/store';
import { CONFIRMATION } from '@/lib/spawn/draft';
import { EXAMPLES } from '@/lib/spawn/examples';
import { clearDraft, loadDraft, saveDraft } from '@/lib/spawn/draftStore';
import { resetAuth, userSession } from '@/test/utils';
import { CREATE_DELAY_MS, MAX_TRIES, RETRY_DELAY_MS } from '@/lib/spawn/mock';
import { SAVE_DELAY_MS } from '@/components/spawn/SpawnForm';

jest.mock('expo-router', () => ({ router: { dismissAll: jest.fn() } }));

beforeEach(() => {
  jest.clearAllMocks();
  jest.useFakeTimers();
  resetAuth(userSession);
});
afterEach(() => jest.useRealTimers());

const press = (name: string) => fireEvent.press(screen.getByRole('button', { name }));
const type = (label: string, text: string) =>
  fireEvent.changeText(screen.getByLabelText(label), text);
const submit = () => screen.getByRole('button', { name: 'Create my genial' });

async function fillForm() {
  await type('Name', 'Mochi');
  await type('Age', '29');
  await fireEvent.press(screen.getByRole('radio', { name: 'Non-binary' }));
  await type('Look', 'A round cat in a yellow scarf');
  await type('Personality', 'Warm, calm and curious');
  await type('Voice', 'Soft and poetic');
  await type('Story start', 'Wakes up in a tea shop');
  await type('Home city', 'tok');
  await press('Tokyo, Japan');
  await fireEvent.press(screen.getByRole('checkbox', { name: CONFIRMATION }));
}

async function openForm() {
  await render(<SpawnFlowScreen />);
  await act(async () => void (await jest.advanceTimersByTimeAsync(0)));
}

const wait = (ms: number) => act(async () => void (await jest.advanceTimersByTimeAsync(ms)));

describe('the form', () => {
  it('has a "show my name" switch, on to begin with', async () => {
    await openForm();
    expect(screen.getByLabelText('Show my name on the genial').props.value).toBe(true);
  });

  it('keeps the switch in the saved draft', async () => {
    await openForm();
    await fireEvent(screen.getByLabelText('Show my name on the genial'), 'valueChange', false);
    await wait(SAVE_DELAY_MS);
    expect((await loadDraft()).showCredit).toBe(false);
  });

  it('starts empty and disabled, with counters, under the new headline', async () => {
    await openForm();
    expect(screen.getByRole('header', { name: 'Unleash your creative self' })).toBeTruthy();
    expect(submit()).toBeDisabled();
    expect(screen.getByLabelText('Look: 0/400 characters')).toBeTruthy();
    expect(screen.getByLabelText('Personality: 0/400 characters')).toBeTruthy();
    expect(screen.getByLabelText('Story start: 0/400 characters')).toBeTruthy();
    for (const label of ['Name', 'Age', 'Look', 'Personality', 'Voice', 'Story start']) {
      expect(screen.getByLabelText(label).props.value).toBe('');
    }
  });

  it('shows one greyed example in each text field, only as a placeholder', async () => {
    await openForm();
    const fields = {
      Name: EXAMPLES.name,
      Age: EXAMPLES.age,
      Look: EXAMPLES.look,
      Personality: EXAMPLES.personality,
      Voice: EXAMPLES.voice,
      'Story start': EXAMPLES.story,
    } as const;
    for (const [label, list] of Object.entries(fields)) {
      const field = screen.getByLabelText(label);
      expect(list as readonly string[]).toContain(field.props.placeholder);
      expect(field.props.value).toBe('');
    }
  });

  it('puts Age and Gender right after Name, both required', async () => {
    await openForm();
    const text = JSON.stringify(screen.toJSON());
    const at = (label: string) => text.indexOf(`"${label}"`);
    expect(at('Name')).toBeLessThan(at('Age'));
    expect(at('Age')).toBeLessThan(at('Gender'));
    expect(at('Gender')).toBeLessThan(at('Look'));
    await fillForm();
    await type('Age', '');
    expect(submit()).toBeDisabled();
    await type('Age', '29');
    await fireEvent.press(screen.getByRole('radio', { name: 'Non-binary' }));
    expect(submit()).not.toBeDisabled();
  });

  it('refuses an age under 18, and says why', async () => {
    await openForm();
    await fillForm();
    await type('Age', '17');
    expect(screen.getByText('Genials are adults: 18 or older')).toBeTruthy();
    expect(submit()).toBeDisabled();
    await type('Age', '18');
    expect(screen.queryByText('Genials are adults: 18 or older')).toBeNull();
    expect(submit()).not.toBeDisabled();
  });

  it('keeps only digits in the age', async () => {
    await openForm();
    await type('Age', '2a9.');
    expect(screen.getByLabelText('Age').props.value).toBe('29');
  });

  it('offers woman, man, non-binary or the person’s own words', async () => {
    await openForm();
    for (const name of ['Woman', 'Man', 'Non-binary', 'Other']) {
      expect(screen.getByRole('radio', { name })).toBeTruthy();
    }
    expect(screen.queryByLabelText('Gender, in your own words')).toBeNull();
    await fillForm();
    await fireEvent.press(screen.getByRole('radio', { name: 'Other' }));
    expect(submit()).toBeDisabled();
    const own = screen.getByLabelText('Gender, in your own words');
    expect(own.props.maxLength).toBe(30);
    expect(own.props.multiline).toBeFalsy();
    expect(screen.getByLabelText('Age').props.maxLength).toBe(2);
    await type('Gender, in your own words', 'agender');
    expect(submit()).not.toBeDisabled();
  });

  it('counts the look as it is typed', async () => {
    await openForm();
    await type('Look', 'A cat');
    expect(screen.getByLabelText('Look: 5/400 characters')).toBeTruthy();
  });

  it('takes the personality as one free-text block of up to 400 characters', async () => {
    await openForm();
    expect(screen.getByLabelText('Personality').props.maxLength).toBe(400);
    expect(screen.getByLabelText('Personality').props.multiline).toBe(true);
    expect(screen.queryByLabelText('Personality trait 1')).toBeNull();
    await type('Personality', 'Calm');
    expect(screen.getByLabelText('Personality: 4/400 characters')).toBeTruthy();
  });

  it('searches the cities, then shows the chosen one with a way to change it', async () => {
    await openForm();
    await type('Home city', 'zzz');
    expect(screen.getByText('No city found. Try another name.')).toBeTruthy();
    await type('Home city', 'lis');
    await press('Lisbon, Portugal');
    expect(screen.getByText('Lisbon, Portugal')).toBeTruthy();
    await press('Change home city');
    expect(screen.getByLabelText('Home city')).toBeTruthy();
  });

  it('enables the button only when everything is filled and confirmed', async () => {
    await openForm();
    await fillForm();
    expect(submit()).toBeEnabled();
    await fireEvent.press(screen.getByRole('checkbox', { name: CONFIRMATION }));
    expect(submit()).toBeDisabled();
    expect(screen.getByText('Confirm the character is original')).toBeTruthy();
  });
});

describe('signed out', () => {
  it('lets the form be filled, then asks to sign up and keeps what was typed', async () => {
    resetAuth(null);
    await openForm();
    await fillForm();
    await fireEvent.press(submit());
    expect(useAuthStore.getState().signInPrompt).toBe('spawn');
    expect(screen.queryByText('Creating your genial…')).toBeNull();
    expect(screen.getByLabelText('Name').props.value).toBe('Mochi');
    expect(screen.getByLabelText('Story start').props.value).toBe('Wakes up in a tea shop');
    expect(submit()).toBeEnabled();
  });

  it('goes on once the person is signed in', async () => {
    resetAuth(null);
    await openForm();
    await fillForm();
    await fireEvent.press(submit());
    await act(async () => resetAuth(userSession));
    await fireEvent.press(submit());
    expect(screen.getByText('Creating your genial…')).toBeTruthy();
  });
});

describe('the saved draft', () => {
  it('is written a moment after typing, without the confirmation', async () => {
    await openForm();
    await fillForm();
    await wait(SAVE_DELAY_MS);
    expect(await loadDraft()).toEqual({
      name: 'Mochi',
      age: '29',
      gender: 'non-binary',
      genderText: '',
      look: 'A round cat in a yellow scarf',
      personality: 'Warm, calm and curious',
      voice: 'Soft and poetic',
      story: 'Wakes up in a tea shop',
      city: 'Tokyo, Japan',
      showCredit: true,
      confirmed: false,
    });
  });

  it('comes back when the form opens again', async () => {
    await saveDraft({
      name: 'Mochi',
      age: '40',
      gender: 'other',
      genderText: 'agender',
      look: 'A cat',
      personality: 'Warm',
      voice: 'Calm',
      story: 'A tea shop',
      city: 'Tokyo, Japan',
      showCredit: false,
      confirmed: true,
    });
    await openForm();
    expect(screen.getByLabelText('Name').props.value).toBe('Mochi');
    expect(screen.getByLabelText('Age').props.value).toBe('40');
    expect(screen.getByLabelText('Gender, in your own words').props.value).toBe('agender');
    expect(screen.getByLabelText('Personality').props.value).toBe('Warm');
    expect(screen.getByText('Tokyo, Japan')).toBeTruthy();
    expect(screen.getByRole('checkbox', { name: CONFIRMATION })).not.toBeChecked();
    expect(screen.getByLabelText('Show my name on the genial').props.value).toBe(false);
  });

  it('is cleared once the genial is spawned, not before', async () => {
    await openForm();
    await fillForm();
    await wait(SAVE_DELAY_MS);
    await fireEvent.press(submit());
    await wait(CREATE_DELAY_MS);
    expect((await loadDraft()).name).toBe('Mochi');
    await press('Look 1A');
    await press('Use this look');
    expect(await loadDraft()).toEqual(expect.objectContaining({ name: '', look: '', city: null }));
    await clearDraft();
  });

  it('survives unreadable storage', async () => {
    const store = jest.requireMock('expo-secure-store') as { __store: Map<string, string> };
    store.__store.set('spawn.draft.v1.traits', 'not json');
    await openForm();
    expect(screen.getByLabelText('Personality').props.value).toBe('');
  });
});

describe('the flow', () => {
  async function toPick() {
    await openForm();
    await fillForm();
    await fireEvent.press(submit());
    expect(screen.getByText('Creating your genial…')).toBeTruthy();
    await wait(CREATE_DELAY_MS);
  }

  it('waits, then offers three looks and nothing is chosen yet', async () => {
    await toPick();
    expect(screen.getByRole('header', { name: 'Pick Mochi’s look' })).toBeTruthy();
    for (const label of ['Look 1A', 'Look 1B', 'Look 1C']) {
      expect(screen.getByRole('button', { name: label })).toBeTruthy();
    }
    expect(screen.getByRole('button', { name: 'Use this look' })).toBeDisabled();
  });

  it('allows three tries in all, then disables "Try again"', async () => {
    await toPick();
    expect(screen.getByText('2 tries left.')).toBeTruthy();
    await press('Try again');
    await wait(RETRY_DELAY_MS);
    expect(screen.getByRole('button', { name: 'Look 2A' })).toBeTruthy();
    expect(screen.getByText('1 try left.')).toBeTruthy();
    await press('Try again');
    await wait(RETRY_DELAY_MS);
    expect(screen.getByRole('button', { name: 'Look 3A' })).toBeTruthy();
    expect(MAX_TRIES).toBe(3);
    expect(screen.getByRole('button', { name: 'Try again' })).toBeDisabled();
    expect(screen.getByText('No tries left. Pick one of these.')).toBeTruthy();
  });

  it('finishes with the chosen look, the name and the video notice', async () => {
    await toPick();
    await press('Look 1B');
    expect(screen.getByRole('button', { name: 'Look 1B', selected: true })).toBeTruthy();
    await press('Use this look');
    expect(screen.getByText('Mochi')).toBeTruthy();
    expect(screen.getByText('Your genial’s intro video is on its way')).toBeTruthy();
    expect(screen.getByTestId('look-look-1-B')).toBeTruthy();
    await press('Done');
    expect(router.dismissAll).toHaveBeenCalled();
  });

  it('forgets a selection when new looks arrive', async () => {
    await toPick();
    await press('Look 1B');
    await press('Try again');
    await wait(RETRY_DELAY_MS);
    expect(screen.getByRole('button', { name: 'Use this look' })).toBeDisabled();
  });
});

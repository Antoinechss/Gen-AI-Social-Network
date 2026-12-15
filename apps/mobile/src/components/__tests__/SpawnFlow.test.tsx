import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { router } from 'expo-router';

import { POLL_MS } from '@/api/hooks/spawn';
import SpawnFlowScreen from '@/app/spawn-flow';
import { useAuthStore } from '@/auth/store';
import { SAVE_DELAY_MS } from '@/components/spawn/SpawnForm';
import { CONFIRMATION } from '@/lib/spawn/draft';
import { clearDraft, loadDraft, saveDraft } from '@/lib/spawn/draftStore';
import { EXAMPLES } from '@/lib/spawn/examples';
import { loadActiveSpawn, saveActiveSpawn } from '@/lib/spawn/activeSpawn';
import { setPushProvider } from '@/lib/push/provider';
import {
  createTestQueryClient,
  mockFetch,
  problem,
  resetAuth,
  route,
  userSession,
  wrapperFor,
  type RecordedRequest,
} from '@/test/utils';

jest.mock('expo-router', () => ({ router: { dismissAll: jest.fn() } }));
jest.mock('expo-video', () => ({
  useVideoPlayer: () => ({ play: jest.fn(), pause: jest.fn(), replay: jest.fn() }),
  VideoView: () => null,
}));
jest.mock('react-native-safe-area-context', () => ({
  SafeAreaProvider: ({ children }: { children: React.ReactNode }) => children,
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));
jest.mock('expo', () => ({ ...jest.requireActual('expo'), useEventListener: jest.fn() }));

const SPAWN = '2a4c6e80-1b3d-4f5a-9c7e-8d0f1a3b5c7e';
const LOOKS = [
  '5d6e7f80-9192-4a3b-8c4d-5e6f708192a3',
  '6e7f8091-a2b3-4c4d-8e5f-607182939495',
  '7f8091a2-b3c4-4d5e-9f60-718293a4b5c6',
];
const VOICES = [
  '8091a2b3-c4d5-4e6f-8071-8293a4b5c6d7',
  '91a2b3c4-d5e6-4f70-8182-93a4b5c6d7e8',
  'a2b3c4d5-e6f7-4081-9293-a4b5c6d7e8f9',
];

const SPAWNER = {
  id: '3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718',
  username: 'sam_eats',
  created_at: '2026-11-02T09:14:00Z',
  is_spawner: true,
  spawns_left: 1,
};

const base = {
  id: SPAWN,
  status: 'creating',
  step: 'drawing_looks',
  failure_reason: null,
  expires_at: null,
  name: 'Mochi',
  looks: [] as unknown[],
  voices: [] as unknown[],
  tries_used: 0,
  tries_max: 3,
  new_voices_left: 2,
  chosen_look_id: null,
  chosen_voice_id: null,
  ticket: 'held',
  genial: null,
  created_at: '2026-12-12T09:00:00Z',
};
const looksReady = (set = 1, voiceSet = 1) => ({
  ...base,
  status: 'looks_ready',
  step: null,
  expires_at: '2026-12-15T09:02:00Z',
  tries_used: set,
  new_voices_left: 3 - voiceSet,
  looks: LOOKS.map((id, i) => ({
    id: set === 1 ? id : id.replace(/^./, String(set)),
    image_url: `http://127.0.0.1:4011/look-${set}-${i}.jpg`,
  })),
  voices: VOICES.map((id, i) => ({
    id: voiceSet === 1 ? id : id.replace(/^./, String(voiceSet)),
    audio_url: `http://127.0.0.1:4011/voice-${voiceSet}-${i}.mp3`,
    duration_s: 4,
  })),
});

/** A scripted API: what `GET` answers is `server.current`; the tests move it along. */
function fakeApi() {
  const server = {
    current: { ...base } as Record<string, unknown>,
    me: { ...SPAWNER } as Record<string, unknown>,
    reply: null as null | ReturnType<typeof problem>,
    /** Routes that never answer, like a network that has gone quiet. */
    hang: new Set<string>(),
  };
  const { requests } = mockFetch((req: RecordedRequest) => {
    if (server.hang.has(route(req))) return new Promise<never>(() => undefined);
    switch (route(req)) {
      case 'GET /me':
        return { body: server.me };
      case 'POST /spawn/genials':
        return server.reply ?? { status: 202, body: server.current };
      case `GET /spawn/genials/${SPAWN}`:
        return { body: server.current };
      case `POST /spawn/genials/${SPAWN}/looks`:
        server.current = { ...base, tries_used: 1 };
        return { status: 202, body: server.current };
      case `POST /spawn/genials/${SPAWN}/voices`:
        server.current = { ...base, step: 'making_voices', looks: looksReady().looks };
        return server.reply ?? { status: 202, body: server.current };
      case `PUT /spawn/genials/${SPAWN}/choice`:
        server.current = {
          ...base,
          status: 'spawning',
          step: 'setting_up',
          chosen_look_id: LOOKS[1],
          chosen_voice_id: VOICES[0],
          looks: [looksReady().looks[1]],
          voices: [looksReady().voices[0]],
          ticket: 'consumed',
        };
        return { body: server.current };
      default:
        return { status: 404, body: undefined };
    }
  });
  return { server, requests };
}

beforeEach(() => {
  jest.clearAllMocks();
  jest.useFakeTimers();
  resetAuth(userSession);
  setPushProvider(null);
  fakeApi();
});
afterEach(() => jest.useRealTimers());

const press = (name: string) => fireEvent.press(screen.getByRole('button', { name }));
// A look opens full screen when tapped; choosing it there selects it and closes.
async function chooseLook(n: number) {
  await press(`Look ${n}`);
  await press(`Choose look ${n}`);
}
const type = (label: string, text: string) =>
  fireEvent.changeText(screen.getByLabelText(label), text);
const submit = () => screen.getByRole('button', { name: 'Create my genial' });

async function fillForm({ gender = true }: { gender?: boolean } = {}) {
  await type('Name', 'Mochi');
  await type('Age', '29');
  if (gender) await fireEvent.press(screen.getByRole('radio', { name: 'Woman' }));
  await type('Look', 'A round cat in a yellow scarf');
  await type('Personality', 'Warm, calm and curious');
  await type('Voice', 'Soft and poetic');
  await type('Story start', 'Wakes up in a tea shop');
  await type('Home city', 'tok');
  await press('Tokyo, Japan');
  await fireEvent.press(screen.getByRole('checkbox', { name: CONFIRMATION }));
}

async function openForm() {
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <SpawnFlowScreen />
    </Wrapper>,
  );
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
    await fireEvent.press(screen.getByRole('radio', { name: 'Woman' }));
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

  it('offers only woman and man, and nothing else to write', async () => {
    await openForm();
    for (const name of ['Woman', 'Man']) {
      expect(screen.getByRole('radio', { name })).toBeTruthy();
    }
    for (const name of ['Non-binary', 'Other']) {
      expect(screen.queryByRole('radio', { name })).toBeNull();
    }
    expect(screen.queryByLabelText('Gender, in your own words')).toBeNull();
    await fillForm();
    expect(screen.getByRole('radio', { name: 'Woman', selected: true })).toBeTruthy();
    await fireEvent.press(screen.getByRole('radio', { name: 'Man' }));
    expect(screen.getByRole('radio', { name: 'Man', selected: true })).toBeTruthy();
    expect(screen.getByRole('radio', { name: 'Woman', selected: false })).toBeTruthy();
    expect(submit()).toBeEnabled();
  });

  it('will not send until a gender is chosen', async () => {
    await openForm();
    await fillForm({ gender: false });
    expect(submit()).toBeDisabled();
    expect(screen.getByText('Choose a gender')).toBeTruthy();
    await fireEvent.press(screen.getByRole('radio', { name: 'Man' }));
    expect(submit()).toBeEnabled();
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
    expect(screen.queryByText('Creating Mochi…')).toBeNull();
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
    await wait(0);
    expect(screen.getByText('Creating Mochi…')).toBeTruthy();
  });
});

describe('a tester code', () => {
  it('is asked for when the server says the person is not a spawner, after sending the form', async () => {
    const { server } = fakeApi();
    server.me = { ...SPAWNER, is_spawner: false, spawns_left: 0 };
    server.reply = problem(403, 'spawner_code_required');
    resetAuth(null);
    await openForm();
    await fillForm();
    await fireEvent.press(submit());
    await act(async () => resetAuth(userSession));
    await fireEvent.press(submit());
    await wait(0);
    expect(screen.getByText(/invite-only/i)).toBeTruthy();
    expect(screen.getByLabelText('Tester code')).toBeTruthy();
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
      gender: 'woman',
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
      gender: 'man',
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
    expect(screen.getByRole('radio', { name: 'Man', selected: true })).toBeTruthy();
    expect(screen.getByLabelText('Personality').props.value).toBe('Warm');
    expect(screen.getByText('Tokyo, Japan')).toBeTruthy();
    expect(screen.getByRole('checkbox', { name: CONFIRMATION })).not.toBeChecked();
    expect(screen.getByLabelText('Show my name on the genial').props.value).toBe(false);
  });

  it('forgets a gender the form no longer offers, and clears the old own-words field', async () => {
    const store = jest.requireMock('expo-secure-store') as { __store: Map<string, string> };
    store.__store.set('spawn.draft.v1.name', 'Mochi');
    store.__store.set('spawn.draft.v1.gender', 'non-binary');
    store.__store.set('spawn.draft.v1.genderText', 'agender');
    await openForm();
    expect(screen.getByLabelText('Name').props.value).toBe('Mochi');
    expect(screen.getByRole('radio', { name: 'Woman', selected: false })).toBeTruthy();
    expect(screen.getByRole('radio', { name: 'Man', selected: false })).toBeTruthy();
    await clearDraft();
    expect(store.__store.has('spawn.draft.v1.genderText')).toBe(false);
  });

  it('survives unreadable storage', async () => {
    const store = jest.requireMock('expo-secure-store') as { __store: Map<string, string> };
    store.__store.set('spawn.draft.v1.traits', 'not json');
    await openForm();
    expect(screen.getByLabelText('Personality').props.value).toBe('');
  });
});

describe('the flow', () => {
  async function create() {
    const api = fakeApi();
    await openForm();
    await fillForm();
    await wait(SAVE_DELAY_MS);
    await fireEvent.press(submit());
    await wait(0);
    return api;
  }
  const posted = (requests: RecordedRequest[]) =>
    requests.filter((r) => route(r) === 'POST /spawn/genials');

  it('sends the form as the contract wants it, with an Idempotency-Key, and waits', async () => {
    const { requests } = await create();
    const [sent] = posted(requests);
    expect(sent?.body).toEqual({
      show_credit: true,
      name: 'Mochi',
      age: 29,
      gender: 'woman',
      look: 'A round cat in a yellow scarf',
      personality: 'Warm, calm and curious',
      voice: 'Soft and poetic',
      story: 'Wakes up in a tea shop',
      home_city: 'Tokyo, Japan',
      confirmed_original: true,
    });
    expect(screen.getByText('Creating Mochi…')).toBeTruthy();
    expect(screen.getByText('Drawing the looks…')).toBeTruthy();
    expect(await loadActiveSpawn(userSession.kind === 'user' ? userSession.user.id : '')).toBe(
      SPAWN,
    );
    // The draft stays until the genial exists.
    expect((await loadDraft()).name).toBe('Mochi');
  });

  it('reads the spawn every few seconds, then offers three looks and three voices', async () => {
    const { server } = await create();
    server.current = { ...base, step: 'making_voices' };
    await wait(POLL_MS);
    expect(screen.getByText('Recording the voices…')).toBeTruthy();
    server.current = looksReady();
    await wait(POLL_MS);
    expect(screen.getByRole('header', { name: 'Pick Mochi’s look and voice' })).toBeTruthy();
    for (const name of ['Look 1', 'Look 2', 'Look 3']) {
      expect(screen.getByRole('button', { name })).toBeTruthy();
    }
    for (const name of ['Voice 1', 'Voice 2', 'Voice 3']) {
      expect(screen.getByRole('radio', { name })).toBeTruthy();
    }
    expect(screen.getByRole('button', { name: 'Use this look and voice' })).toBeDisabled();
    expect(screen.getByText('2 tries left. The voices stay the same.')).toBeTruthy();
  });

  it('opens a look full screen when tapped, and closing it picks nothing', async () => {
    const { server } = await create();
    server.current = looksReady();
    await wait(POLL_MS);
    await press('Look 3');
    expect(screen.getByText('Look 3 of 3')).toBeTruthy();
    await press('Close');
    expect(screen.queryByText('Look 3 of 3')).toBeNull();
    await fireEvent.press(screen.getByRole('radio', { name: 'Voice 1' }));
    expect(screen.getByRole('button', { name: 'Use this look and voice' })).toBeDisabled();
  });

  it('asks for new voices, keeps the look, clears the voice pick, and counts the tries', async () => {
    const { server, requests } = await create();
    server.current = looksReady();
    await wait(POLL_MS);
    expect(screen.getByText('2 tries left for new voices. The looks stay the same.')).toBeTruthy();
    await chooseLook(2);
    await fireEvent.press(screen.getByRole('radio', { name: 'Voice 1' }));
    await press('Try new voices');
    await wait(0);
    expect(requests.some((r) => route(r) === `POST /spawn/genials/${SPAWN}/voices`)).toBe(true);
    expect(screen.getByText('Recording the voices…')).toBeTruthy();
    server.current = looksReady(1, 2);
    await wait(POLL_MS);
    expect(screen.getByText('1 try left for new voices. The looks stay the same.')).toBeTruthy();
    // The new voices are new choices: the old pick no longer counts, the look is still picked.
    expect(screen.getByRole('button', { name: 'Use this look and voice' })).toBeDisabled();
    expect(screen.queryByText(/could not be changed/)).toBeNull();
    // The looks were not made again.
    expect(requests.some((r) => route(r) === `POST /spawn/genials/${SPAWN}/looks`)).toBe(false);
  });

  it('hides the button once no new voices are left', async () => {
    const { server } = await create();
    server.current = looksReady(1, 3);
    await wait(POLL_MS);
    expect(screen.getByRole('radio', { name: 'Voice 1' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Try new voices' })).toBeNull();
  });

  it('says so when the new voices could not be made and the old ones are back', async () => {
    const { server } = await create();
    server.current = looksReady();
    await wait(POLL_MS);
    await press('Try new voices');
    await wait(0);
    // The spawn is back to picking with the same voices, one try fewer.
    server.current = looksReady(1, 2);
    server.current.voices = looksReady().voices;
    await wait(POLL_MS);
    expect(
      screen.getByText('The voices could not be changed this time. These are the ones you had.'),
    ).toBeTruthy();
    expect(screen.getByText('1 try left for new voices. The looks stay the same.')).toBeTruthy();
  });

  it('shows why new voices were refused, and the button works again', async () => {
    const { server } = await create();
    server.current = looksReady();
    await wait(POLL_MS);
    server.reply = problem(409, 'no_tries_left');
    await press('Try new voices');
    await wait(0);
    expect(screen.getByText('No tries left. Pick one of these.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Try new voices' })).toBeEnabled();
    expect(screen.queryByText(/could not be changed/)).toBeNull();
    expect(screen.getByRole('radio', { name: 'Voice 1' })).toBeTruthy();
  });

  it('says spawning is paused, and that it will finish soon', async () => {
    const { server } = await create();
    server.current = { ...base, step: 'paused' };
    await wait(POLL_MS);
    expect(screen.getByText('Spawning is paused for a moment. It will finish soon.')).toBeTruthy();
  });

  it('needs a look and a voice, sends the pick, then waits for the genial', async () => {
    const { server, requests } = await create();
    server.current = looksReady();
    await wait(POLL_MS);
    await chooseLook(2);
    expect(screen.getByRole('button', { name: 'Use this look and voice' })).toBeDisabled();
    await fireEvent.press(screen.getByRole('radio', { name: 'Voice 1' }));
    await press('Use this look and voice');
    await wait(0);
    const choice = requests.find((r) => route(r) === `PUT /spawn/genials/${SPAWN}/choice`);
    expect(choice?.body).toEqual({ look_id: LOOKS[1], voice_id: VOICES[0] });
    expect(screen.getByText('Setting up Mochi…')).toBeTruthy();
  });

  it('finishes with the chosen look, the name and the video notice, and clears the draft', async () => {
    const { server } = await create();
    server.current = {
      ...base,
      status: 'spawned',
      step: null,
      chosen_look_id: LOOKS[1],
      chosen_voice_id: VOICES[0],
      looks: [looksReady().looks[1]],
      voices: [looksReady().voices[0]],
      ticket: 'consumed',
    };
    await wait(POLL_MS);
    expect(screen.getByText('Mochi')).toBeTruthy();
    expect(screen.getByText('Your genial’s intro video is on its way')).toBeTruthy();
    expect(screen.getByTestId('look-image-Mochi')).toBeTruthy();
    expect(
      await loadActiveSpawn(userSession.kind === 'user' ? userSession.user.id : ''),
    ).toBeNull();
    await press('Done');
    expect(router.dismissAll).toHaveBeenCalled();
    expect(await loadDraft()).toEqual(expect.objectContaining({ name: '', look: '', city: null }));
    await clearDraft();
  });

  it('asks for new looks, forgets the pick, and counts the tries', async () => {
    const { server, requests } = await create();
    server.current = looksReady();
    await wait(POLL_MS);
    await chooseLook(1);
    await press('Try new looks');
    await wait(0);
    expect(requests.some((r) => route(r) === `POST /spawn/genials/${SPAWN}/looks`)).toBe(true);
    expect(screen.getByText('Creating Mochi…')).toBeTruthy();
    server.current = looksReady(2);
    await wait(POLL_MS);
    expect(screen.getByRole('button', { name: 'Use this look and voice' })).toBeDisabled();
    expect(screen.getByText('1 try left. The voices stay the same.')).toBeTruthy();
    server.current = looksReady(3);
    await wait(0);
    await act(async () => void (await jest.advanceTimersByTimeAsync(8 * 60 * 1000)));
    expect(screen.getByRole('button', { name: 'Try new looks' })).toBeDisabled();
    expect(screen.getByText('No tries left. Pick one of these.')).toBeTruthy();
  });

  it('says why a spawn failed, and starts again from the form', async () => {
    const { server } = await create();
    server.current = {
      ...base,
      status: 'failed',
      step: null,
      failure_reason: 'looks_failed',
      ticket: 'refunded',
    };
    await wait(POLL_MS);
    expect(screen.getByText(/couldn’t draw looks that fit/)).toBeTruthy();
    expect(
      await loadActiveSpawn(userSession.kind === 'user' ? userSession.user.id : ''),
    ).toBeNull();
    await press('Start again');
    expect(screen.getByLabelText('Name').props.value).toBe('Mochi'); // the draft is still there
  });

  it('says a spawn expired, and starts again', async () => {
    const { server } = await create();
    server.current = { ...base, status: 'expired', step: null, ticket: 'released' };
    await wait(POLL_MS);
    expect(screen.getByText('Mochi wasn’t picked in time, so this spawn expired.')).toBeTruthy();
    await press('Start again');
    expect(screen.getByLabelText('Name').props.value).toBe('Mochi');
  });

  it('carries on with a spawn in progress when the screen opens again', async () => {
    const { server } = fakeApi();
    server.current = looksReady();
    const userId = userSession.kind === 'user' ? userSession.user.id : '';
    await saveActiveSpawn(userId, SPAWN);
    await openForm();
    await wait(0);
    expect(screen.getByRole('header', { name: 'Pick Mochi’s look and voice' })).toBeTruthy();
  });

  it('goes back to the form when the server does not know the spawn', async () => {
    fakeApi();
    const userId = userSession.kind === 'user' ? userSession.user.id : '';
    await saveActiveSpawn(userId, '00000000-0000-4000-8000-000000000000');
    await openForm();
    await wait(0);
    expect(screen.getByLabelText('Name')).toBeTruthy();
    expect(await loadActiveSpawn(userId)).toBeNull();
  });
});

describe('when the form is refused', () => {
  async function send() {
    await openForm();
    await fillForm();
    await fireEvent.press(submit());
    await wait(0);
  }
  const keys = (requests: RecordedRequest[]) =>
    requests.filter((r) => r.method === 'POST' && r.path === '/spawn/genials');

  it('shows the moderator’s sentence and keeps the form, with a new key for the next try', async () => {
    const { server, requests } = fakeApi();
    server.reply = {
      status: 422,
      body: {
        type: 'x',
        title: 'Spawn blocked',
        status: 422,
        code: 'spawn_blocked',
        detail: 'This looks like a real person.',
      },
    } as never;
    await send();
    expect(screen.getByText('This looks like a real person.')).toBeTruthy();
    expect(screen.getByLabelText('Name').props.value).toBe('Mochi');
    await fireEvent.press(submit());
    await wait(0);
    expect(keys(requests)).toHaveLength(2);
  });

  it('says spawning is paused', async () => {
    const { server } = fakeApi();
    server.reply = problem(503, 'spawns_paused') as never;
    await send();
    expect(screen.getByText('New genials are paused for a moment. Try again soon.')).toBeTruthy();
    expect(submit()).toBeEnabled();
  });

  it('says the day’s limit is reached', async () => {
    const { server } = fakeApi();
    server.reply = problem(429, 'rate_limited') as never;
    await send();
    expect(
      screen.getByText('You’ve sent the most forms for today. Try again tomorrow.'),
    ).toBeTruthy();
  });

  it('carries on with the spawn already in progress', async () => {
    const { server } = fakeApi();
    server.current = { ...base, step: 'drawing_looks' };
    server.reply = {
      status: 409,
      body: {
        type: 'x',
        title: 'A spawn is already in progress',
        status: 409,
        code: 'active_spawn',
        detail: SPAWN,
      },
    } as never;
    await send();
    await wait(0);
    expect(screen.getByText('Creating Mochi…')).toBeTruthy();
  });

  it('reuses the key when our server failed, and changes it after a refusal', async () => {
    const { server, requests } = fakeApi();
    server.reply = problem(500, 'server_error') as never;
    await send();
    await fireEvent.press(submit());
    await wait(0);
    const [first, second] = keys(requests);
    expect(first?.idempotencyKey).toMatch(/^[0-9a-f-]{36}$/);
    expect(second?.idempotencyKey).toBe(first?.idempotencyKey);

    server.reply = problem(422, 'validation_failed') as never;
    await fireEvent.press(submit());
    await wait(0);
    await fireEvent.press(submit());
    await wait(0);
    const all = keys(requests).map((r) => r.idempotencyKey);
    expect(all[2]).toBe(first?.idempotencyKey); // the refused attempt still carried it
    expect(all[3]).not.toBe(all[2]); // the changed form is another attempt
  });
});

describe('a network that goes quiet', () => {
  const idle = 20_000;
  const posts = (requests: RecordedRequest[]) =>
    requests.filter((r) => route(r) === 'POST /spawn/genials');

  it('stops saying "Sending…" after 20 seconds, says why, and Retry sends the same form and key', async () => {
    const { server, requests } = fakeApi();
    server.hang.add('POST /spawn/genials');
    await openForm();
    await fillForm();
    await fireEvent.press(submit());
    await wait(0);
    expect(screen.getByRole('button', { name: 'Sending…' })).toBeDisabled();
    await wait(idle);
    expect(
      screen.getByText('This is taking too long. Check your connection and try again.'),
    ).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Sending…' })).toBeNull();

    server.hang.clear();
    await press('Retry');
    await wait(0);
    expect(screen.getByText('Creating Mochi…')).toBeTruthy();
    const [first, again] = posts(requests);
    expect(again?.idempotencyKey).toBe(first?.idempotencyKey);
    expect(again?.body).toEqual(first?.body);
  });

  it('keeps showing where the spawn stands, with a notice and Retry, when a read gets no answer', async () => {
    const { server } = await (async () => {
      const api = fakeApi();
      await openForm();
      await fillForm();
      await fireEvent.press(submit());
      await wait(0);
      return api;
    })();
    expect(screen.getByText('Creating Mochi…')).toBeTruthy();
    server.hang.add(`GET /spawn/genials/${SPAWN}`);
    await wait(POLL_MS + idle);
    expect(screen.getByText('Creating Mochi…')).toBeTruthy();
    expect(
      screen.getByText('This is taking too long. Check your connection and try again.'),
    ).toBeTruthy();

    server.hang.clear();
    server.current = looksReady();
    await press('Retry');
    await wait(0);
    expect(screen.getByRole('header', { name: 'Pick Mochi’s look and voice' })).toBeTruthy();
  });

  it('shows an error with Retry when the first read of a spawn in progress gets no answer', async () => {
    const { server } = fakeApi();
    server.hang.add(`GET /spawn/genials/${SPAWN}`);
    const userId = userSession.kind === 'user' ? userSession.user.id : '';
    await saveActiveSpawn(userId, SPAWN);
    await openForm();
    await wait(idle);
    expect(
      screen.getByText('This is taking too long. Check your connection and try again.'),
    ).toBeTruthy();
    server.hang.clear();
    server.current = looksReady();
    await press('Retry');
    await wait(0);
    expect(screen.getByRole('header', { name: 'Pick Mochi’s look and voice' })).toBeTruthy();
  });

  it('says so when the pick or new looks get no answer, and the buttons work again', async () => {
    const { server } = fakeApi();
    server.current = looksReady();
    const userId = userSession.kind === 'user' ? userSession.user.id : '';
    await saveActiveSpawn(userId, SPAWN);
    await openForm();
    await wait(0);
    await chooseLook(1);
    await fireEvent.press(screen.getByRole('radio', { name: 'Voice 1' }));
    server.hang.add(`PUT /spawn/genials/${SPAWN}/choice`);
    await press('Use this look and voice');
    await wait(idle);
    expect(
      screen.getByText('This is taking too long. Check your connection and try again.'),
    ).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Use this look and voice' })).toBeEnabled();
  });
});

describe('push notifications', () => {
  it('asks once a spawn starts, and registers the phone’s token', async () => {
    const provider = {
      platform: 'ios' as const,
      permission: jest.fn(async () => 'undetermined' as const),
      ask: jest.fn(async () => 'granted' as const),
      token: jest.fn(async () => 'ExponentPushToken[abcdefghijklmnopqrstuv]'),
    };
    setPushProvider(provider);
    const { requests } = fakeApi();
    await openForm();
    await fillForm();
    await fireEvent.press(submit());
    await wait(0);
    expect(provider.ask).toHaveBeenCalledTimes(1);
    const put = requests.find((r) => route(r) === 'PUT /me/push-token');
    expect(put?.body).toEqual({
      token: 'ExponentPushToken[abcdefghijklmnopqrstuv]',
      platform: 'ios',
    });
  });

  it('does nothing without a provider', async () => {
    const { requests } = fakeApi();
    await openForm();
    await fillForm();
    await fireEvent.press(submit());
    await wait(0);
    expect(requests.some((r) => route(r) === 'PUT /me/push-token')).toBe(false);
  });
});

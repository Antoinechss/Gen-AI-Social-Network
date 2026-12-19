import { act, fireEvent, render, screen } from '@testing-library/react-native';

import { Alert } from 'react-native';

import { VISION_TIMEOUT_MS } from '@/api/hooks/vision';
import { queryKeys } from '@/api/queryKeys';
import { SAVE_DELAY_MS, SpawnForm } from '@/components/spawn/SpawnForm';
import { EMPTY_DRAFT, type SpawnDraft } from '@/lib/spawn/draft';
import { loadDraft } from '@/lib/spawn/draftStore';
import { useAuthStore } from '@/auth/store';
import {
  createTestQueryClient,
  mockFetch,
  problem,
  resetAuth,
  userSession,
  wrapperFor,
} from '@/test/utils';

const audio = jest.requireMock('expo-audio') as {
  __mic: { granted: boolean; fail: boolean };
  __recorder: { record: jest.Mock; stop: jest.Mock };
  setAudioModeAsync: jest.Mock;
};

const submitted = jest.fn();
const notSpawner = jest.fn();

const SUGGESTED = {
  name: 'Mochi',
  age: 29,
  gender: 'woman',
  look: 'A woman in a yellow scarf.',
  personality: 'Warm and calm, curious about people.',
  voice: 'Bright and quick',
  story: 'Wakes up in a tea shop.',
  home_city: 'Tokyo',
};
const HEARD = {
  status: 200,
  body: {
    transcript: 'She is called Mochi and she lives in Tokyo.',
    suggestions: SUGGESTED,
    missing: [],
    uses_left_today: 4,
  },
};

type Reply = Parameters<typeof mockFetch>[0];
/** The server's answer to the next note; `slow` holds it back until the test lets it go. */
const server: {
  reply: Awaited<ReturnType<Reply>>;
  slow: Promise<void> | null;
  /** What `GET /config` says. */
  config: Record<string, boolean>;
} = { reply: HEARD, slow: null, config: {} };
let requests: ReturnType<typeof mockFetch>['requests'];
/** The voice notes that were sent. */
const sent = () => requests.filter((request) => request.path === '/spawn/vision');

beforeEach(() => {
  jest.clearAllMocks();
  jest.useFakeTimers();
  resetAuth(userSession);
  audio.__mic.granted = true;
  audio.__mic.fail = false;
  server.reply = HEARD;
  server.slow = null;
  server.config = { sharing_enabled: false, vision_enabled: true };
  ({ requests } = mockFetch(async (request) => {
    if (request.path === '/config') return { body: server.config };
    await server.slow;
    return server.reply;
  }));
});
afterEach(() => jest.useRealTimers());

const wait = (ms: number) => act(async () => void (await jest.advanceTimersByTimeAsync(ms)));
const press = async (name: string) => {
  await fireEvent.press(screen.getByRole('button', { name }));
  await wait(0);
};

async function open(initial: SpawnDraft = EMPTY_DRAFT) {
  const client = createTestQueryClient();
  // The account is already read (no consent field: the phone's copy counts), so the microphone
  // starts at the press: a response read under fake timers would never finish.
  client.setQueryData(queryKeys.me, {});
  const Wrapper = wrapperFor(client);
  await render(
    <Wrapper>
      <SpawnForm initial={initial} onSubmit={submitted} onNotSpawner={notSpawner} />
    </Wrapper>,
  );
  await wait(0);
}

/** Records for `ms` and stops. */
async function record(ms = 12_000) {
  await press('Express your vision');
  await wait(ms);
  await press('Stop');
}

async function speak() {
  await record();
  await press('Use it');
  await wait(50);
}

const value = (label: string) => screen.getByLabelText(label).props.value;

it.each([
  ['says the feature is off', { sharing_enabled: false, vision_enabled: false }],
  ['says nothing about it (an older server)', { sharing_enabled: false }],
])('has no button when the server %s', async (_, config) => {
  server.config = config;
  await open();
  expect(screen.queryByRole('button', { name: 'Express your vision' })).toBeNull();
  expect(screen.getByLabelText('Name')).toBeTruthy();
});

it('records with a running clock and a waveform, and sends nothing before "Use it"', async () => {
  await open();
  await press('Express your vision');
  await wait(7000);
  expect(screen.getByText('0:07 / 0:30')).toBeTruthy();
  expect(screen.getByText('At least 10 seconds')).toBeTruthy();
  expect(screen.getByTestId('waveform')).toBeTruthy();
  await wait(5000);
  expect(screen.getByText('Stop when you’re done')).toBeTruthy();
  await press('Stop');
  expect(screen.getByText('Your recording: 0:12')).toBeTruthy();
  await wait(5000);
  expect(sent()).toHaveLength(0);
  expect(value('Name')).toBe('');
  expect(audio.__recorder.stop).toHaveBeenCalledTimes(1);
  // The speaker is given back to videos.
  expect(audio.setAudioModeAsync).toHaveBeenLastCalledWith({
    allowsRecording: false,
    playsInSilentMode: true,
  });
});

it('stops by itself at 30 seconds', async () => {
  await open();
  await press('Express your vision');
  await wait(31_000);
  expect(screen.getByText('Your recording: 0:30')).toBeTruthy();
  expect(audio.__recorder.stop).toHaveBeenCalledTimes(1);
});

it('starts over with Redo', async () => {
  await open();
  await press('Express your vision');
  await wait(10_000);
  await press('Redo');
  await wait(3000);
  expect(screen.getByText('0:03 / 0:30')).toBeTruthy();
  expect(audio.__recorder.record).toHaveBeenCalledTimes(2);
});

it('says so when the recording is under 10 seconds, and sends nothing', async () => {
  await open();
  await record(9000);
  expect(screen.getByRole('alert')).toHaveTextContent('A bit longer: at least 10 seconds.');
  expect(screen.queryByRole('button', { name: 'Use it' })).toBeNull();
  expect(sent()).toHaveLength(0);
});

it('sends the recording itself, listens, then fills and highlights each field', async () => {
  let answer = () => {};
  server.slow = new Promise<void>((resolve) => (answer = resolve));
  await open();
  await record();
  await press('Use it');
  expect(screen.getByText('Listening…')).toBeTruthy();
  answer();
  await wait(50);
  expect(sent()).toHaveLength(1);
  expect(sent()[0]).toMatchObject({
    method: 'POST',
    path: '/spawn/vision',
    authorization: 'Bearer user-access',
    contentType: 'audio/mp4',
    body: 'a voice note',
  });
  expect(value('Name')).toBe('Mochi');
  expect(value('Age')).toBe('29');
  expect(value('Story start')).toBe(SUGGESTED.story);
  // "Tokyo" as said, the list's city as sent.
  expect(screen.getByText('Tokyo, Japan')).toBeTruthy();
  expect(screen.getByText('“She is called Mochi and she lives in Tokyo.”')).toBeTruthy();
  expect(screen.getByText('8 fields filled in below. Keep or change each one.')).toBeTruthy();
  for (const label of ['Name', 'Age', 'Gender', 'Look', 'Home city']) {
    expect(screen.getByTestId(`fresh-${label}`)).toBeTruthy();
  }
});

it('leaves a field that was not said empty and unmarked', async () => {
  server.reply = {
    status: 200,
    body: {
      ...HEARD.body,
      suggestions: { ...SUGGESTED, age: null, home_city: null },
      missing: ['age', 'home_city'],
    },
  };
  await open();
  await speak();
  expect(value('Age')).toBe('');
  expect(screen.queryByTestId('fresh-Age')).toBeNull();
  expect(screen.queryByTestId('fresh-Home city')).toBeNull();
  expect(screen.getByText('6 fields filled in below. Keep or change each one.')).toBeTruthy();
});

it('keeps what was typed while it listened', async () => {
  let answer = () => {};
  server.slow = new Promise<void>((resolve) => (answer = resolve));
  await open();
  await record();
  await press('Use it');
  await fireEvent.changeText(screen.getByLabelText('Name'), 'Biscuit');
  answer();
  await wait(50);
  expect(value('Name')).toBe('Mochi');
  await press('Undo Name');
  expect(value('Name')).toBe('Biscuit');
});

it('says how many notes are left only when they run low', async () => {
  await open();
  await speak();
  expect(screen.queryByText(/left today/)).toBeNull();
  server.reply = { status: 200, body: { ...HEARD.body, uses_left_today: 1 } };
  await speak();
  expect(screen.getByText('1 voice note left today.')).toBeTruthy();
});

it.each([
  [422, 'audio_invalid', 'Record between 10 and 30 seconds.'],
  [422, 'audio_no_speech', 'We couldn’t hear any words. Try somewhere quieter.'],
  [429, 'rate_limited', 'That’s today’s voice notes used. Fill in the form, or try tomorrow.'],
])('goes back to the button after %s %s', async (status, code, message) => {
  server.reply = problem(status, code);
  await open();
  await speak();
  expect(screen.getByRole('alert')).toHaveTextContent(message);
  expect(screen.getByRole('button', { name: 'Express your vision' })).toBeTruthy();
});

it.each([
  [503, 'vision_unavailable', 'We can’t listen right now. Fill in the form, or try later.'],
  [415, 'unsupported_media_type', 'That didn’t work. Try again.'],
  [500, 'internal_error', 'That didn’t go through. Try again.'],
])('keeps the recording after %s %s, and does not resend it', async (status, code, message) => {
  server.reply = problem(status, code);
  await open();
  await speak();
  expect(screen.getByRole('alert')).toHaveTextContent(message);
  await wait(60_000);
  expect(sent()).toHaveLength(1);
  server.reply = HEARD;
  await press('Use it');
  await wait(50);
  expect(value('Name')).toBe('Mochi');
});

it('gives up after a minute without an answer', async () => {
  server.slow = new Promise<void>(() => {});
  await open();
  await record();
  await press('Use it');
  await wait(VISION_TIMEOUT_MS - 1000);
  expect(screen.getByText('Listening…')).toBeTruthy();
  await wait(2000);
  expect(screen.getByRole('alert')).toHaveTextContent('That didn’t go through. Try again.');
});

it.each(['spawner_code_required', 'spawn_limit_reached'])(
  'hands %s to the screen, as sending the form does',
  async (code) => {
    server.reply = problem(403, code);
    await open();
    await speak();
    expect(notSpawner).toHaveBeenCalledTimes(1);
  },
);

it('asks to sign in again, or says why it is not allowed', async () => {
  const alert = jest.spyOn(Alert, 'alert');
  server.reply = problem(403, 'sign_in_required');
  await open();
  await speak();
  expect(useAuthStore.getState().signInPrompt).toBe('spawn');
  server.reply = problem(403, 'muted');
  await press('Use it');
  await wait(50);
  expect(alert).toHaveBeenLastCalledWith('Not allowed', 'muted', expect.anything());
});

it('drops a highlight when the field is kept or written in, and saves the rest', async () => {
  await open();
  await speak();
  await press('Keep Look');
  await fireEvent.changeText(screen.getByLabelText('Name'), 'Momo');
  expect(screen.queryByTestId('fresh-Look')).toBeNull();
  expect(screen.queryByTestId('fresh-Name')).toBeNull();
  await wait(SAVE_DELAY_MS);
  expect((await loadDraft()).unreviewed).toEqual([
    'age',
    'gender',
    'personality',
    'voice',
    'story',
    'city',
  ]);
});

it('puts back what was written before with Undo', async () => {
  await open({ ...EMPTY_DRAFT, name: 'Biscuit' });
  await speak();
  expect(value('Name')).toBe('Mochi');
  await press('Undo Name');
  expect(value('Name')).toBe('Biscuit');
  expect(screen.queryByTestId('fresh-Name')).toBeNull();
});

it('cannot be sent until every highlighted field has been reviewed', async () => {
  await open();
  await speak();
  await fireEvent.press(screen.getByRole('checkbox'));
  const create = () => screen.getByRole('button', { name: 'Create my genial' });
  expect(create()).toBeDisabled();
  expect(screen.getByText('Keep or change the highlighted fields')).toBeTruthy();
  await press('Keep all');
  expect(create()).not.toBeDisabled();
  expect(submitted).not.toHaveBeenCalled();
});

it('explains a refused microphone and leaves the written form working', async () => {
  audio.__mic.granted = false;
  await open();
  await press('Express your vision');
  expect(screen.getByRole('alert')).toHaveTextContent(/can’t use your microphone/);
  expect(screen.getByRole('button', { name: 'Open Settings' })).toBeTruthy();
  expect(audio.__recorder.record).not.toHaveBeenCalled();
  await fireEvent.changeText(screen.getByLabelText('Name'), 'Mochi');
  expect(value('Name')).toBe('Mochi');
});

it('says so when the microphone does not start', async () => {
  audio.__mic.fail = true;
  await open();
  await press('Express your vision');
  expect(screen.getByRole('alert')).toHaveTextContent(/didn’t start/);
});

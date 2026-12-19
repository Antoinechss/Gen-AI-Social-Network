import { act, fireEvent, render, screen } from '@testing-library/react-native';

import { VISION_MOCK, VISION_MOCK_MS } from '@/api/hooks/vision';
import { SAVE_DELAY_MS, SpawnForm } from '@/components/spawn/SpawnForm';
import { EMPTY_DRAFT, type SpawnDraft } from '@/lib/spawn/draft';
import { loadDraft } from '@/lib/spawn/draftStore';
import { createTestQueryClient, resetAuth, userSession, wrapperFor } from '@/test/utils';

const audio = jest.requireMock('expo-audio') as {
  __mic: { granted: boolean; fail: boolean };
  __recorder: { record: jest.Mock; stop: jest.Mock };
  setAudioModeAsync: jest.Mock;
};

const submitted = jest.fn();

beforeEach(() => {
  jest.clearAllMocks();
  jest.useFakeTimers();
  resetAuth(userSession);
  audio.__mic.granted = true;
  audio.__mic.fail = false;
});
afterEach(() => jest.useRealTimers());

const wait = (ms: number) => act(async () => void (await jest.advanceTimersByTimeAsync(ms)));
const press = async (name: string) => {
  await fireEvent.press(screen.getByRole('button', { name }));
  await wait(0);
};

async function open(initial: SpawnDraft = EMPTY_DRAFT) {
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <SpawnForm initial={initial} onSubmit={submitted} />
    </Wrapper>,
  );
  await wait(0);
}

/** Records for `ms` and stops. */
async function record(ms = 5000) {
  await press('Express your vision');
  await wait(ms);
  await press('Stop');
}

async function speak() {
  await record();
  await press('Use it');
  await wait(VISION_MOCK_MS);
}

const value = (label: string) => screen.getByLabelText(label).props.value;

it('records with a running clock and a waveform, and sends nothing before "Use it"', async () => {
  await open();
  await press('Express your vision');
  await wait(7000);
  expect(screen.getByText('0:07 / 0:30')).toBeTruthy();
  expect(screen.getByTestId('waveform')).toBeTruthy();
  await press('Stop');
  expect(screen.getByText('Your recording: 0:07')).toBeTruthy();
  await wait(VISION_MOCK_MS * 2);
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

it('says so when the recording is too short', async () => {
  await open();
  await record(500);
  expect(screen.getByRole('alert')).toHaveTextContent('That was too short. Try again.');
});

it('listens, then fills the fields and highlights each one', async () => {
  await open();
  await record();
  await press('Use it');
  expect(screen.getByText('Listening…')).toBeTruthy();
  await wait(VISION_MOCK_MS);
  expect(value('Name')).toBe(VISION_MOCK.name);
  expect(value('Age')).toBe('24');
  expect(value('Story start')).toBe(VISION_MOCK.story);
  expect(screen.getByText(VISION_MOCK.city!)).toBeTruthy();
  expect(screen.getByText('8 fields filled in below. Keep or change each one.')).toBeTruthy();
  for (const label of ['Name', 'Age', 'Gender', 'Look', 'Home city']) {
    expect(screen.getByTestId(`fresh-${label}`)).toBeTruthy();
  }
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
  expect(value('Name')).toBe(VISION_MOCK.name);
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

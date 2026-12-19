import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { router } from 'expo-router';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import AiConsentScreen from '@/app/ai-consent';
import CommentsSheet from '@/app/posts/[postId]/comments';
import SpawnFlowScreen from '@/app/spawn-flow';
import { GenialPerks } from '@/components/spawn/GenialPerks';
import { VisionRecorder } from '@/components/spawn/VisionRecorder';
import {
  agreeAiConsent,
  AI_CONSENT_TEXT,
  AI_CONSENT_VERSION,
  dropHeld,
  hasAiConsent,
  holdForConsent,
} from '@/lib/aiConsent';
import { CONFIRMATION, EMPTY_DRAFT } from '@/lib/spawn/draft';
import { saveDraft } from '@/lib/spawn/draftStore';
import { mockGenial } from '@/lib/spawn/myGenials';
import {
  createTestQueryClient,
  makePost,
  mockFetch,
  problem,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

// The real thing here: everywhere else the accounts have agreed already (jest.setup.ts).
jest.unmock('@/lib/aiConsent');

const POST_ID = '0f1e2d3c-4b5a-4968-8776-655443322110';
jest.mock('expo-router', () => ({
  router: { push: jest.fn(), back: jest.fn() },
  useLocalSearchParams: () => ({ postId: '0f1e2d3c-4b5a-4968-8776-655443322110' }),
  useIsFocused: () => true,
}));

const audio = jest.requireMock('expo-audio') as { __recorder: { record: jest.Mock } };
const store = jest.requireMock('expo-secure-store') as { __store: Map<string, string> };
const USER = userSession.kind === 'user' ? userSession.user.id : '';

/** Every request that would hand the person's words to the server. */
let sent: string[];
/** `Me.ai_consent` as the server has it; `undefined` is an older server. */
let onAccount: { version: number; agreed_at: string } | null | undefined;
/** What `PUT /me/ai-consent` answers instead of saving. */
let refuse: ReturnType<typeof problem> | null;
const AGREED = { version: AI_CONSENT_VERSION, agreed_at: '2026-12-19T09:14:00Z' };

beforeEach(() => {
  jest.clearAllMocks();
  dropHeld();
  resetAuth(userSession);
  sent = [];
  onAccount = undefined;
  refuse = null;
  mockFetch((req) => {
    if (route(req) === 'PUT /me/ai-consent') {
      sent.push(route(req));
      return refuse ?? { body: AGREED };
    }
    if (req.method === 'POST') sent.push(route(req));
    if (route(req).endsWith('/comments')) return { body: { items: [], next_cursor: null } };
    if (route(req) === 'GET /me') {
      return {
        body: {
          id: USER,
          username: 'sam_eats',
          created_at: '2026-11-02T09:14:00Z',
          is_spawner: true,
          spawns_left: 1,
          ...(onAccount === undefined ? {} : { ai_consent: onAccount }),
        },
      };
    }
    return { body: makePost() };
  });
});

async function mount(element: React.ReactElement) {
  const Wrapper = wrapperFor(createTestQueryClient());
  return render(
    <SafeAreaProvider
      initialMetrics={{
        frame: { x: 0, y: 0, width: 390, height: 844 },
        insets: { top: 0, left: 0, right: 0, bottom: 0 },
      }}
    >
      <Wrapper>{element}</Wrapper>
    </SafeAreaProvider>,
  );
}

const asked = () => expect(router.push).toHaveBeenCalledWith('/ai-consent');
const agree = () =>
  act(async () => {
    agreeAiConsent()?.();
  });
const asksForIt = () => waitFor(asked);

describe('the sheet', () => {
  it('says who reads the words, and offers to agree or not now', async () => {
    await mount(<AiConsentScreen />);
    expect(screen.getByText(AI_CONSENT_TEXT)).toBeTruthy();
    expect(AI_CONSENT_TEXT).toBe(
      'Genials uses AI providers (Anthropic, fal) to turn what you write or say into your genials’ content.',
    );
    expect(screen.getByRole('button', { name: 'Agree' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Not now' })).toBeTruthy();
  });

  it('records the date and version on "Agree", for that account only, then does the action', async () => {
    const run = jest.fn();
    holdForConsent(USER, run);
    await mount(<AiConsentScreen />);
    await fireEvent.press(screen.getByRole('button', { name: 'Agree' }));
    await waitFor(() => expect(run).toHaveBeenCalledTimes(1));
    expect(sent).toEqual(['PUT /me/ai-consent']);
    expect(router.back).toHaveBeenCalled();
    const kept = JSON.parse(store.__store.get(`ai.consent.${USER}`) ?? '{}') as {
      version: number;
      agreed_at: string;
    };
    expect(kept.version).toBe(AI_CONSENT_VERSION);
    expect(Date.parse(kept.agreed_at)).not.toBeNaN();
    expect(hasAiConsent(USER)).toBe(true);
    expect(hasAiConsent('someone-else')).toBe(false);
  });

  it('runs nothing when the account can’t be told, and says so', async () => {
    refuse = problem(429, 'rate_limited');
    const run = jest.fn();
    holdForConsent(USER, run);
    await mount(<AiConsentScreen />);
    await fireEvent.press(screen.getByRole('button', { name: 'Agree' }));
    expect(await screen.findByRole('alert')).toBeTruthy();
    expect(run).not.toHaveBeenCalled();
    expect(router.back).not.toHaveBeenCalled();
    expect(hasAiConsent(USER)).toBe(false);
  });

  it('leaves an older server’s consent on the phone', async () => {
    refuse = problem(404, 'not_found');
    const run = jest.fn();
    holdForConsent(USER, run);
    await mount(<AiConsentScreen />);
    await fireEvent.press(screen.getByRole('button', { name: 'Agree' }));
    await waitFor(() => expect(run).toHaveBeenCalledTimes(1));
    expect(hasAiConsent(USER)).toBe(true);
  });

  it.each(['Not now', 'a swipe'])('drops the action and records nothing on %s', async (how) => {
    const run = jest.fn();
    holdForConsent(USER, run);
    const sheet = await mount(<AiConsentScreen />);
    if (how === 'Not now') await fireEvent.press(screen.getByRole('button', { name: 'Not now' }));
    await act(async () => sheet.unmount());
    expect(run).not.toHaveBeenCalled();
    expect(hasAiConsent(USER)).toBe(false);
    // The next try asks again.
    expect(holdForConsent(USER, run)).toBe(true);
  });

  it('asks again once the version moves on', () => {
    store.__store.set(
      `ai.consent.${USER}`,
      JSON.stringify({ version: AI_CONSENT_VERSION - 1, agreed_at: '2026-12-19T10:00:00Z' }),
    );
    expect(hasAiConsent(USER)).toBe(false);
  });
});

describe('before the first comment', () => {
  it('asks, sends nothing until "Agree", keeps the words, and asks only once', async () => {
    await mount(<CommentsSheet />);
    const input = () => screen.getByPlaceholderText('Add a comment…');
    await fireEvent.changeText(input(), 'Hello there');
    await fireEvent.press(screen.getByLabelText('Send'));
    await fireEvent.press(screen.getByLabelText('Send'));
    await asksForIt();
    expect(router.push).toHaveBeenCalledTimes(1);
    expect(sent).toEqual([]);
    expect(input().props.value).toBe('Hello there');

    await agree();
    await waitFor(() => expect(sent).toEqual([`POST /posts/${POST_ID}/comments`]));
    expect(input().props.value).toBe('');
  });
});

describe('before the first nudge', () => {
  it('asks, and sends it on "Agree"', async () => {
    const genial = { ...mockGenial(USER, 0), live: true };
    await mount(
      <GenialPerks
        genial={genial}
        allowance={{
          plan: null,
          ticket: null,
          photos_left: 0,
          videos_left: 0,
          extra_photos: 0,
          extra_videos: 0,
        }}
      />,
    );
    await fireEvent.press(screen.getByRole('button', { name: 'Nudge, 5 Sparks' }));
    await fireEvent.changeText(screen.getByLabelText('Nudge'), 'Meets an old friend.');
    await fireEvent.press(screen.getByRole('button', { name: /^Send for 5 Sparks/ }));
    await asksForIt();
    expect(sent).toEqual([]);

    await agree();
    await waitFor(() => expect(sent).toEqual([`POST /me/genials/${genial.id}/nudges`]));
  });
});

describe('before the first voice note', () => {
  it('asks before the microphone is touched', async () => {
    await mount(<VisionRecorder onHeard={jest.fn()} marked={0} onKeepAll={jest.fn()} />);
    await fireEvent.press(screen.getByRole('button', { name: 'Express your vision' }));
    await asksForIt();
    expect(audio.__recorder.record).not.toHaveBeenCalled();

    await agree();
    await waitFor(() => expect(audio.__recorder.record).toHaveBeenCalled());
  });
});

describe('before the first spawn', () => {
  it('asks when the form is sent, and sends it on "Agree"', async () => {
    await saveDraft({
      ...EMPTY_DRAFT,
      name: 'Mochi',
      age: '29',
      gender: 'woman',
      look: 'A round cat in a yellow scarf',
      personality: 'Warm, calm and curious',
      voice: 'Soft and poetic',
      story: 'Wakes up in a tea shop',
      city: 'Tokyo, Japan',
    });
    await mount(<SpawnFlowScreen />);
    // The confirmation is never kept with the draft: it is ticked each time.
    await fireEvent.press(await screen.findByRole('checkbox', { name: CONFIRMATION }));
    await fireEvent.press(screen.getByRole('button', { name: 'Create my genial' }));
    asked();
    expect(sent).toEqual([]);

    await agree();
    await waitFor(() => expect(sent).toEqual(['POST /spawn/genials']));
  });
});

describe('an account that keeps the answer', () => {
  const comment = async () => {
    await mount(<CommentsSheet />);
    await fireEvent.changeText(screen.getByPlaceholderText('Add a comment…'), 'Hello there');
    await fireEvent.press(screen.getByLabelText('Send'));
  };
  const posted = () => expect(sent).toEqual([`POST /posts/${POST_ID}/comments`]);

  it('is not asked again on a new phone', async () => {
    onAccount = AGREED;
    await comment();
    await waitFor(posted);
    expect(router.push).not.toHaveBeenCalled();
  });

  it('is asked again after a withdrawal elsewhere, whatever this phone kept', async () => {
    onAccount = null;
    store.__store.set(`ai.consent.${USER}`, JSON.stringify(AGREED));
    await comment();
    await asksForIt();
    expect(sent).toEqual([]);
    expect(hasAiConsent(USER)).toBe(false);
  });
});

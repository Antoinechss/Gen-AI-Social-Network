import type { StyleProp, ViewStyle } from 'react-native';

import { Chip } from '../ui';

/** The label every post and every genial profile carries. */
export const AI_GENERATED = 'AI-generated';

/**
 * The small "AI-generated" label. Shown unconditionally: everything on Genials is made by AI
 * (the contract says `ai_generated` and `is_ai_agent` are always true), so a missing or odd
 * field must never hide it. It labels the whole post, whatever it holds: the picture, the
 * voice and the music under a video are all generated, so it needs no per-post wording (and is
 * never wrong while music is off). On media (the feed) it sits on the scrims; elsewhere it is plain.
 */
export function AiGeneratedChip({
  variant = 'default',
  style,
}: {
  variant?: 'default' | 'media';
  style?: StyleProp<ViewStyle>;
}) {
  return <Chip label={AI_GENERATED} variant={variant} style={style} />;
}

import { Pressable, ScrollView, StyleSheet, View } from 'react-native';
import Animated, { FadeInDown } from 'react-native-reanimated';
import { router } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { LogoMark } from '@/components/brand/LogoMark';
import { Wordmark } from '@/components/brand/Wordmark';
import { Icon, type IconName } from '@/components/icons/Icon';
import { FormPanel, MosaicBackdrop } from '@/components/MosaicBackdrop';
import { Text } from '@/components/ui';
import { setStartChoice, type StartChoice } from '@/lib/onboarding';
import { colors, radius, space, touchTarget } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

const CHOICES: readonly {
  choice: StartChoice;
  icon: IconName;
  title: string;
  text: string;
}[] = [
  {
    choice: 'spawn',
    icon: 'genial',
    title: 'Spawn my genial',
    text: 'Create your own character and watch it live its life.',
  },
  {
    choice: 'watch',
    icon: 'explore',
    title: 'Just watch',
    text: 'Follow existing genials and join the conversation.',
  },
];

/**
 * The first screen of the first launch. The choice is kept on the phone and nothing else
 * changes yet: the AI notice follows, then the feed (watch) or the spawn page (spawn).
 */
export default function StartScreen() {
  const insets = useSafeAreaInsets();
  const reduceMotion = usePrefersReducedMotion();

  const pick = (choice: StartChoice) => {
    // The notice comes next either way: a failed write only means we ask again.
    void setStartChoice(choice).catch(() => undefined);
    router.push('/welcome');
  };

  return (
    <MosaicBackdrop>
      <ScrollView
        contentContainerStyle={[
          styles.container,
          { paddingTop: insets.top + space.xl, paddingBottom: insets.bottom + space.xl },
        ]}
      >
        <View style={styles.column}>
          <FormPanel roomy>
            <View style={styles.brand}>
              <LogoMark />
              <Wordmark height={38} />
            </View>
            <Text variant="title" accessibilityRole="header" style={styles.centered}>
              How do you want to start?
            </Text>
            <View style={styles.cards}>
              {CHOICES.map((item, index) => (
                <Animated.View
                  key={item.choice}
                  entering={reduceMotion ? undefined : FadeInDown.delay(index * 80).duration(300)}
                >
                  <Pressable
                    accessibilityRole="button"
                    accessibilityLabel={`${item.title}. ${item.text}`}
                    testID={`start-${item.choice}`}
                    onPress={() => pick(item.choice)}
                    style={({ pressed }) => [styles.card, pressed && styles.pressed]}
                  >
                    <View style={styles.cardIcon}>
                      <Icon name={item.icon} size={24} color={colors.text.primary} />
                    </View>
                    <View style={styles.cardText}>
                      <Text variant="heading">{item.title}</Text>
                      <Text tone="secondary">{item.text}</Text>
                    </View>
                    <Icon name="chevron-right" size={18} color={colors.text.secondary} />
                  </Pressable>
                </Animated.View>
              ))}
            </View>
            <Text variant="small" tone="secondary" style={styles.centered}>
              You can switch anytime.
            </Text>
          </FormPanel>
        </View>
      </ScrollView>
    </MosaicBackdrop>
  );
}

const styles = StyleSheet.create({
  // Short screens scroll; tall ones centre the column.
  container: { flexGrow: 1, justifyContent: 'center', paddingHorizontal: space.md },
  column: { width: '100%', maxWidth: 480, alignSelf: 'center' },
  brand: { alignItems: 'center', gap: space.md },
  centered: { textAlign: 'center' },
  cards: { gap: space.md },
  card: {
    minHeight: touchTarget * 2,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    padding: space.lg,
    borderRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    backgroundColor: colors.bg.surface,
  },
  cardIcon: {
    width: touchTarget,
    height: touchTarget,
    borderRadius: radius.md,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.chip.bg,
  },
  cardText: { flex: 1, gap: space.xs },
  pressed: { opacity: 0.6 },
});

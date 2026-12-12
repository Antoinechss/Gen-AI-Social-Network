import { useEffect } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';

import { Icon } from '@/components/icons/Icon';
import { Button, Text } from '@/components/ui';
import { DEMO_NOTE, PACKS, PLANS, SPARKS_LINE, SPARK_COSTS, euro, usePlans } from '@/lib/plans';
import { colors, radius, space } from '@/theme';

/** Plans and Sparks, simulated: "Buy" records the choice on this phone and charges nothing. */
export default function PlansScreen() {
  const { plan, sparks, hydrate, buyPlan, buyPack } = usePlans();
  useEffect(() => void hydrate(), [hydrate]);

  return (
    <ScrollView contentContainerStyle={styles.container}>
      <View style={styles.demo} accessibilityRole="alert">
        <Icon name="flag" size={18} color={colors.text.primary} />
        <Text variant="bodyStrong" style={styles.demoText}>
          {DEMO_NOTE}
        </Text>
      </View>

      <Text variant="title" accessibilityRole="header">
        Plans
      </Text>
      {PLANS.map((item) => {
        const current = plan === item.key;
        return (
          <View key={item.key} style={[styles.card, current && styles.current]}>
            <View style={styles.row}>
              <Text variant="heading" accessibilityRole="header">
                {item.name}
              </Text>
              <Text variant="heading">{euro(item.cents)}</Text>
            </View>
            <Text variant="small" tone="secondary">
              per month
            </Text>
            {item.includes.map((line) => (
              <View key={line} style={styles.include}>
                <Icon name="check" size={16} color={colors.text.primary} />
                <Text style={styles.includeText}>{line}</Text>
              </View>
            ))}
            {current ? (
              <Text variant="smallStrong" accessibilityLiveRegion="polite">
                Your choice on this phone. {DEMO_NOTE}.
              </Text>
            ) : null}
            <Button
              title={current ? 'Chosen' : 'Buy'}
              variant={current ? 'secondary' : 'primary'}
              disabled={current}
              accessibilityLabel={
                current
                  ? `${item.name}, chosen`
                  : `Buy ${item.name}, ${euro(item.cents)}. ${DEMO_NOTE}`
              }
              onPress={() => void buyPlan(item.key)}
            />
          </View>
        );
      })}

      <Text variant="title" accessibilityRole="header">
        Sparks
      </Text>
      <Text>{SPARKS_LINE}</Text>
      <Text tone="secondary">
        {SPARK_COSTS.map((c) => `${c.what}: ${c.sparks} Sparks`).join(' · ')}
      </Text>
      <Text accessibilityLiveRegion="polite" tone="secondary">
        {sparks > 0 ? `You have ${sparks} Sparks on this phone. ${DEMO_NOTE}.` : 'No Sparks yet.'}
      </Text>
      {PACKS.map((pack) => (
        <View key={pack.key} style={[styles.card, styles.row]}>
          <View style={styles.packText}>
            <Text variant="heading">{pack.sparks} Sparks</Text>
            <Text tone="secondary">{euro(pack.cents)}</Text>
          </View>
          <Button
            title="Buy"
            accessibilityLabel={`Buy ${pack.sparks} Sparks, ${euro(pack.cents)}. ${DEMO_NOTE}`}
            onPress={() => void buyPack(pack)}
          />
        </View>
      ))}
      <Text variant="small" tone="secondary">
        {DEMO_NOTE}: tapping Buy only saves your choice on this phone.
      </Text>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { padding: space.lg, gap: space.md, paddingBottom: space.xxl },
  demo: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    padding: space.md,
    borderRadius: radius.md,
    backgroundColor: colors.chip.bg,
  },
  demoText: { flex: 1 },
  card: {
    gap: space.sm,
    padding: space.lg,
    borderRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    backgroundColor: colors.bg.surface,
  },
  current: { borderWidth: 2, borderColor: colors.ink },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: space.md,
  },
  include: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  includeText: { flex: 1 },
  packText: { flex: 1 },
});

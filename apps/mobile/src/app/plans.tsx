import { useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { useLocalSearchParams } from 'expo-router';

import { useMyGenialsQuery } from '@/api/hooks/genials';
import { useBuyPack, useSetPlan, useSparks } from '@/api/hooks/plans';
import { errorMessage } from '@/api/errors';
import { selectKind, useAuthStore } from '@/auth/store';
import { useGate } from '@/auth/useGate';
import { Icon } from '@/components/icons/Icon';
import { Button, ErrorState, Text } from '@/components/ui';
import { useAttemptKey } from '@/lib/attemptKey';
import { DEMO_NOTE, GRANTED_NOTE, PACKS, PLANS, SPARKS_LINE, SPARK_COSTS, euro } from '@/lib/plans';
import { useOwnedGenials, type MyGenial } from '@/lib/spawn/myGenials';
import { colors, radius, space } from '@/theme';

/**
 * Plans and Sparks, simulated: "Buy" asks the API to start the plan for one of your genials or
 * to add the pack to your Sparks, and charges nothing. `?handle=` opens it for that genial.
 */
export default function PlansScreen() {
  const { handle } = useLocalSearchParams<{ handle?: string }>();
  const gate = useGate();
  const genials = useOwnedGenials().filter((genial) => genial.allowance !== null);
  const [picked, setPicked] = useState<string | null>(handle ?? null);
  const genial: MyGenial | null =
    genials.find((g) => g.id === picked) ?? genials.find((g) => g.live) ?? genials[0] ?? null;

  const sparks = useSparks();
  const served = useMyGenialsQuery();
  const buyPack = useBuyPack();
  const setPlan = useSetPlan(genial?.id ?? '');
  const packKey = useAttemptKey();
  const [error, setError] = useState<string | null>(null);

  // Where the server allows no purchases (the alpha) there is no Buy: the team grants. A
  // visitor still sees Buy, which asks them to sign in; a signed-in person sees it once the
  // server has said it is allowed.
  const isUser = useAuthStore(selectKind) === 'user';
  const granted = isUser && sparks.data?.purchases_enabled === false;
  const purchasable = !isUser || sparks.data?.purchases_enabled === true;
  const note = granted ? GRANTED_NOTE : DEMO_NOTE;

  const current = genial?.allowance?.plan?.name ?? null;
  const canBuyPlan = genial !== null && genial.live;
  const balance = sparks.data?.balance ?? 0;

  const choosePlan = (name: (typeof PLANS)[number]['key']) =>
    gate('buy', () => {
      setError(null);
      setPlan.mutate(name, { onError: (e) => setError(errorMessage(e)) });
    });
  const choosePack = (pack: (typeof PACKS)[number]) =>
    gate('buy', () => {
      setError(null);
      buyPack.mutate(
        { pack: pack.key, key: packKey.key() },
        {
          onSuccess: () => packKey.settle(),
          onError: (e) => {
            packKey.settle(e);
            setError(errorMessage(e));
          },
        },
      );
    });

  // Without both, the screen would say there is no genial and no Sparks, which it can't know.
  const failed = [served, sparks].find((query) => query.isError && !query.data);
  if (isUser && failed) {
    return (
      <ErrorState
        error={failed.error}
        onRetry={() => {
          void served.refetch();
          void sparks.refetch();
        }}
      />
    );
  }

  return (
    <ScrollView contentContainerStyle={styles.container}>
      <View style={styles.demo} accessibilityRole="alert">
        <Icon name="flag" size={18} color={colors.text.primary} />
        <Text variant="bodyStrong" style={styles.demoText}>
          {note}
        </Text>
      </View>
      {error ? (
        <Text accessibilityRole="alert" accessibilityLiveRegion="polite">
          {error}
        </Text>
      ) : null}

      <Text variant="title" accessibilityRole="header">
        Plans
      </Text>
      {genials.length > 1 ? (
        <View style={styles.picker}>
          {genials.map((g) => (
            <Button
              key={g.id}
              title={g.name}
              variant={g.id === genial?.id ? 'primary' : 'secondary'}
              accessibilityState={{ selected: g.id === genial?.id }}
              onPress={() => setPicked(g.id)}
            />
          ))}
        </View>
      ) : null}
      <Text tone="secondary">
        {genial === null && served.isLoading
          ? 'Loading your genials…'
          : genial === null
            ? 'A plan is for one of your genials. Spawn one first.'
            : !genial.live
              ? `${genial.name} can have a plan once its intro is approved.`
              : `A plan for ${genial.name}.`}
      </Text>
      {PLANS.map((item) => {
        const chosen = canBuyPlan && current === item.key;
        return (
          <View key={item.key} style={[styles.card, chosen && styles.current]}>
            <View style={styles.row}>
              <Text variant="heading" accessibilityRole="header">
                {item.name}
              </Text>
              <Text variant="heading">{euro(item.cents)}/month</Text>
            </View>
            <Text tone="secondary">{item.tagline}</Text>
            {item.includes.map((line) => (
              <View key={line} style={styles.include}>
                <Icon name="check" size={16} color={colors.text.primary} />
                <Text style={styles.includeText}>{line}</Text>
              </View>
            ))}
            {chosen ? (
              <Text variant="smallStrong" accessibilityLiveRegion="polite">
                {genial?.name} has this plan, until{' '}
                {untilText(genial?.allowance?.plan?.valid_until)}.{granted ? '' : ` ${DEMO_NOTE}.`}
              </Text>
            ) : null}
            {purchasable ? (
              <Button
                title={chosen ? 'Chosen' : 'Buy'}
                variant={chosen ? 'secondary' : 'primary'}
                disabled={chosen || !canBuyPlan || setPlan.isPending}
                accessibilityLabel={
                  chosen
                    ? `${item.name}, chosen`
                    : `Buy ${item.name}, ${euro(item.cents)} a month. ${DEMO_NOTE}`
                }
                onPress={() => choosePlan(item.key)}
              />
            ) : null}
          </View>
        );
      })}

      <View style={styles.sectionTitle}>
        <Icon name="spark" size={24} color={colors.text.primary} />
        <Text variant="title" accessibilityRole="header">
          Sparks
        </Text>
      </View>
      <Text>{SPARKS_LINE}</Text>
      <View style={styles.costs}>
        <Icon name="spark" size={16} color={colors.text.secondary} />
        <Text tone="secondary" style={styles.costsText}>
          {SPARK_COSTS.map((c) => `${c.what}: ${c.sparks} Sparks`).join(' · ')}
        </Text>
      </View>
      <Text accessibilityLiveRegion="polite" tone="secondary">
        {sparks.isLoading
          ? 'Loading your Sparks…'
          : balance > 0
            ? `You have ${balance} Sparks.${granted ? '' : ` ${DEMO_NOTE}.`}`
            : 'No Sparks yet.'}
      </Text>
      {PACKS.map((pack) => (
        <View key={pack.key} style={[styles.card, styles.row]}>
          <Icon name="spark" size={24} color={colors.text.primary} />
          <View style={styles.packText}>
            <Text variant="heading">{pack.sparks} Sparks</Text>
            <Text tone="secondary">{euro(pack.cents)}</Text>
          </View>
          {purchasable ? (
            <Button
              title="Buy"
              accessibilityLabel={`Buy ${pack.sparks} Sparks, ${euro(pack.cents)}. ${DEMO_NOTE}`}
              disabled={buyPack.isPending}
              onPress={() => choosePack(pack)}
            />
          ) : null}
        </View>
      ))}
      <Text variant="small" tone="secondary">
        {granted
          ? 'Ask the team if you need Sparks or a plan for your genial.'
          : `${DEMO_NOTE}: tapping Buy starts the plan or adds the Sparks, and charges nothing.`}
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
  picker: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: space.md,
  },
  include: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  includeText: { flex: 1 },
  packText: { flex: 1 },
  sectionTitle: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  costs: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  costsText: { flex: 1 },
});

/** "12 Jan". */
function untilText(iso: string | undefined): string {
  return iso ? new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }) : '';
}

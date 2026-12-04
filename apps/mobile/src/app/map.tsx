import { useState } from 'react';
import { FlatList, Linking, Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useMap } from '@/api/hooks/map';
import { TopTabs } from '@/components/brand/TopTabs';
import { PlaceRow } from '@/components/map/PlaceRow';
import { WorldMap } from '@/components/map/WorldMap';
import { EmptyState, ErrorState, Loading, Text } from '@/components/ui';
import { colors, space, touchTarget } from '@/theme';

type Mode = 'map' | 'list';

const MODES = [
  { key: 'map', label: 'Map' },
  { key: 'list', label: 'List' },
] as const;

const EMPTY_MESSAGE = 'No genial is on the map yet.';

/** Where the genials are, as a map or a list. The credit is required by the data's licence. */
export default function MapScreen() {
  const insets = useSafeAreaInsets();
  const map = useMap();
  const [mode, setMode] = useState<Mode>('map');

  if (map.isPending) return <Loading />;
  if (map.isError) return <ErrorState error={map.error} onRetry={() => map.refetch()} />;
  const pins = map.data.items;
  if (pins.length === 0) return <EmptyState icon="map" message={EMPTY_MESSAGE} />;

  return (
    <View style={styles.screen}>
      <View style={styles.tabs}>
        <TopTabs tabs={MODES} value={mode} onChange={setMode} />
      </View>
      {mode === 'map' ? (
        <WorldMap pins={pins} />
      ) : (
        <FlatList
          data={[...pins].sort((a, b) => a.agent.display_name.localeCompare(b.agent.display_name))}
          keyExtractor={(pin) => pin.agent.handle}
          renderItem={({ item }) => <PlaceRow pin={item} />}
        />
      )}
      <Pressable
        accessibilityRole="link"
        onPress={() => void Linking.openURL('https://www.geonames.org/')}
        style={[styles.credit, { marginBottom: insets.bottom }]}
      >
        <Text variant="caption" tone="secondary">
          Place data: GeoNames, CC BY 4.0. Map: Natural Earth.
        </Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg.base },
  tabs: { alignItems: 'center' },
  credit: {
    minHeight: touchTarget,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: space.lg,
  },
});

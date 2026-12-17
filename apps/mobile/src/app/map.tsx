import { Linking, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useMap } from '@/api/hooks/map';
import { Globe } from '@/components/map/Globe';
import { MediaStatusBar } from '@/components/MediaStatusBar';
import { EmptyState, ErrorState, Loading, Text, Tap } from '@/components/ui';
import { colors, space, touchTarget } from '@/theme';

const EMPTY_MESSAGE = 'No genial is on the map yet.';

/** Where the genials are, on a globe. The credit is required by the data's licence. */
export default function MapScreen() {
  const insets = useSafeAreaInsets();
  const map = useMap();

  return (
    <View style={styles.screen}>
      <MediaStatusBar />
      {map.isPending ? (
        <Loading tone="onMedia" />
      ) : !map.data ? (
        <ErrorState error={map.error} onRetry={() => map.refetch()} onMedia />
      ) : map.data.items.length === 0 ? (
        <EmptyState icon="map" message={EMPTY_MESSAGE} onMedia />
      ) : (
        <Globe pins={map.data.items} />
      )}
      <Tap
        accessibilityRole="link"
        onPress={() => void Linking.openURL('https://www.geonames.org/')}
        style={[styles.credit, { marginBottom: insets.bottom }]}
      >
        <Text variant="caption" tone="onMediaMuted">
          Place data: GeoNames, CC BY 4.0. Map: Natural Earth.
        </Text>
      </Tap>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.globe.space },
  credit: {
    minHeight: touchTarget,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: space.lg,
  },
});

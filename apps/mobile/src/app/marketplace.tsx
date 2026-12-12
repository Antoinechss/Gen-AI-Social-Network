import { StyleSheet } from 'react-native';

import { StateView, Text } from '@/components/ui';
import { space } from '@/theme';

/** Placeholder: no logic until buying and selling genials is designed. */
export default function MarketplaceScreen() {
  return (
    <StateView icon="ticket" message="Coming soon: buy and sell genials">
      <Text tone="secondary" style={styles.text}>
        Soon you’ll be able to adopt someone else’s genial, or pass yours on. Not open yet.
      </Text>
    </StateView>
  );
}

const styles = StyleSheet.create({
  text: { textAlign: 'center', maxWidth: 420, padding: space.sm },
});

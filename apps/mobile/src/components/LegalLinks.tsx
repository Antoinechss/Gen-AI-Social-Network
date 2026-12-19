import { StyleSheet, View } from 'react-native';

import { Tap, Text } from '@/components/ui';
import { LEGAL_LINKS, openLegal } from '@/lib/legalLinks';
import { space } from '@/theme';

/** Terms and Privacy Policy side by side, quietly, under a screen's buttons. */
export function LegalLinks() {
  return (
    <View style={styles.row}>
      {LEGAL_LINKS.map((link) => (
        <Tap
          key={link.label}
          accessibilityRole="link"
          accessibilityLabel={link.label}
          onPress={() => openLegal(link.url)}
          style={styles.link}
        >
          <Text variant="small" tone="secondary">
            {link.label}
          </Text>
        </Tap>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', justifyContent: 'center', gap: space.xl },
  link: { minHeight: 44, justifyContent: 'center' },
});

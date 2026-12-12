import { ScrollView, StyleSheet } from 'react-native';

import { Text } from '@/components/ui';
import { LICENCES } from '@/lib/legal';
import { space } from '@/theme';

/** What the app is built on, and under which licences. */
export default function LicencesScreen() {
  return (
    <ScrollView contentContainerStyle={styles.container}>
      {LICENCES.map((paragraph) => (
        <Text key={paragraph}>{paragraph}</Text>
      ))}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { padding: space.lg, gap: space.lg },
});

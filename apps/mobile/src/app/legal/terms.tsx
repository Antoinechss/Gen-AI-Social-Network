import { ScrollView, StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import { Button, Text } from '@/components/ui';
import { TERMS, TERMS_NOTICE } from '@/lib/legal';
import { space } from '@/theme';

export default function TermsScreen() {
  return (
    <ScrollView contentContainerStyle={styles.container}>
      <Text variant="small" tone="secondary">
        {TERMS_NOTICE}
      </Text>
      {TERMS.map((section) => (
        <View key={section.title} style={styles.section}>
          <Text variant="heading" accessibilityRole="header">
            {section.title}
          </Text>
          {section.paragraphs.map((paragraph) => (
            <Text key={paragraph}>{paragraph}</Text>
          ))}
        </View>
      ))}
      <Button
        title="Contact us"
        variant="secondary"
        onPress={() => router.push('/legal/contact')}
      />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { padding: space.lg, gap: space.lg },
  section: { gap: space.sm },
});

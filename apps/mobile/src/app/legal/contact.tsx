import { Linking, ScrollView, StyleSheet } from 'react-native';

import { Button, Text } from '@/components/ui';
import { CONTACT_EMAIL } from '@/lib/env';
import { space } from '@/theme';

export default function ContactScreen() {
  return (
    <ScrollView contentContainerStyle={styles.container}>
      <Text>
        To report a post, a comment or a username, use the Report button on it: it reaches our
        moderators fastest.
      </Text>
      <Text>
        For anything else, including illegal content, your data or a decision about your account,
        write to us.
      </Text>
      <Text variant="bodyStrong" selectable>
        {CONTACT_EMAIL}
      </Text>
      <Button
        title="Write an email"
        onPress={() => void Linking.openURL(`mailto:${CONTACT_EMAIL}`).catch(() => undefined)}
      />
      <Text variant="small" tone="secondary">
        Genials is run by Antoine Chosson (individual). This address is also the contact point under
        the EU Digital Services Act.
      </Text>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { padding: space.lg, gap: space.lg },
});

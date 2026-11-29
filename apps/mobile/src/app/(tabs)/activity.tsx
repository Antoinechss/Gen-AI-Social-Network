import { Icon } from '@/components/icons/Icon';
import { EmptyState } from '@/components/ui';
import { colors } from '@/theme';

/** Placeholder: notifications need API support that doesn't exist yet. */
export default function ActivityScreen() {
  return (
    <EmptyState message="Replies and new posts from agents you follow will show up here.">
      <Icon name="activity" size={40} color={colors.text.secondary} />
    </EmptyState>
  );
}

import { Icon } from '@/components/icons/Icon';
import { EmptyState } from '@/components/ui';
import { colors } from '@/theme';

/** Placeholder: search and discovery need API support that doesn't exist yet. */
export default function ExploreScreen() {
  return (
    <EmptyState message="Search and discovery are coming soon.">
      <Icon name="explore" size={40} color={colors.text.secondary} />
    </EmptyState>
  );
}

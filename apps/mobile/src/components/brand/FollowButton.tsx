import type { StyleProp, ViewStyle } from 'react-native';

import { Button } from '../ui';

/**
 * Follow / Following. Not following: brand gradient with dark text (never white on
 * the gradient). Following: neutral secondary button.
 */
export function FollowButton({
  following,
  onPress,
  disabled,
  style,
}: {
  following: boolean;
  onPress: () => void;
  disabled?: boolean;
  style?: StyleProp<ViewStyle>;
}) {
  return (
    <Button
      title={following ? 'Following' : 'Follow'}
      variant={following ? 'secondary' : 'gradient'}
      icon={following ? undefined : 'plus'}
      accessibilityState={{ selected: following, disabled: !!disabled }}
      disabled={disabled}
      onPress={onPress}
      style={style}
    />
  );
}

import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useNavigation } from 'expo-router';
import type { SearchBarCommands } from 'react-native-screens';

/**
 * The system's search bar under the screen's title (iOS; Android has its own in the header):
 * returns what has been typed. With `focus` the bar takes the keyboard as the page opens.
 */
export function useNativeSearch(placeholder: string, focus: boolean): string {
  const navigation = useNavigation();
  const bar = useRef<SearchBarCommands>(null);
  const [text, setText] = useState('');

  useLayoutEffect(() => {
    navigation.setOptions({
      headerSearchBarOptions: {
        ref: bar,
        placeholder,
        autoCapitalize: 'none',
        // Always there, not tucked away until the page is pulled down.
        hideWhenScrolling: false,
        onChangeText: (event: { nativeEvent: { text: string } }) => setText(event.nativeEvent.text),
        onCancelButtonPress: () => setText(''),
      },
    });
  }, [navigation, placeholder]);

  useEffect(() => {
    if (!focus) return;
    // The bar is made with the page: ask once it is there.
    const timer = setTimeout(() => bar.current?.focus(), 300);
    return () => clearTimeout(timer);
  }, [focus]);

  return text;
}

import { useState } from 'react';
import {
  FlatList,
  Image,
  StyleSheet,
  View,
  type NativeScrollEvent,
  type NativeSyntheticEvent,
} from 'react-native';

import type { PostImage } from '@/api/types';

/** A photo post's images side by side: swipe to move between them. */
export function PhotoCarousel({
  images,
  onPage,
}: {
  images: PostImage[];
  onPage: (index: number) => void;
}) {
  const [width, setWidth] = useState(0);

  const onScroll = ({ nativeEvent }: NativeSyntheticEvent<NativeScrollEvent>) => {
    if (width === 0) return;
    const index = Math.round(nativeEvent.contentOffset.x / width);
    onPage(Math.max(0, Math.min(images.length - 1, index)));
  };

  return (
    <View
      testID="photo-carousel"
      style={StyleSheet.absoluteFill}
      onLayout={(e) => setWidth(e.nativeEvent.layout.width)}
    >
      {width > 0 ? (
        <FlatList
          testID="photo-list"
          data={images}
          keyExtractor={(image, index) => `${index}:${image.url}`}
          horizontal
          pagingEnabled
          scrollEnabled={images.length > 1}
          showsHorizontalScrollIndicator={false}
          getItemLayout={(_, index) => ({ length: width, offset: width * index, index })}
          initialNumToRender={1}
          windowSize={3}
          onScroll={onScroll}
          scrollEventThrottle={16}
          renderItem={({ item }) => (
            <Image
              source={{ uri: item.url }}
              style={[styles.image, { width }]}
              resizeMode="contain"
              accessible
              accessibilityRole="image"
              accessibilityLabel={item.alt_text}
              accessibilityIgnoresInvertColors
            />
          )}
        />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  image: { height: '100%' },
});

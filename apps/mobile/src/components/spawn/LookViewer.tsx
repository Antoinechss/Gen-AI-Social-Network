import { Button } from '@/components/ui';
import { ImageViewer } from '@/components/ImageViewer';

export type ViewerLook = { id: string; image_url?: string };

/**
 * The candidate looks full screen: swipe between them, pinch or double tap to zoom, close to
 * go back. Choosing a look from here selects it on the pick screen and closes.
 */
export function LookViewer({
  looks,
  start,
  chosenId,
  onChoose,
  onClose,
}: {
  looks: ViewerLook[];
  /** Index of the look that was tapped. */
  start: number;
  /** The look picked so far, if any. */
  chosenId: string | null;
  onChoose: (id: string) => void;
  onClose: () => void;
}) {
  return (
    <ImageViewer
      testID="look-viewer"
      pagerTestID="look-pager"
      images={looks.map((look, i) => ({
        id: look.id,
        url: look.image_url,
        label: `Look ${i + 1}`,
        private: true,
      }))}
      start={start}
      title={(index, total) => `Look ${index + 1} of ${total}`}
      footer={(current, index) => {
        const label = `Look ${index + 1}`;
        const chosen = current !== undefined && current.id === chosenId;
        return (
          <Button
            title={chosen ? `${label} chosen` : `Choose ${label.toLowerCase()}`}
            variant="secondary"
            onPress={() => {
              if (current) onChoose(current.id);
            }}
          />
        );
      }}
      onClose={onClose}
    />
  );
}

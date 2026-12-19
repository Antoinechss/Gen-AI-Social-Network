import { useRef, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  FlatList,
  KeyboardAvoidingView,
  Platform,
  StyleSheet,
  View,
} from 'react-native';
import * as Clipboard from 'expo-clipboard';
import { router, useLocalSearchParams } from 'expo-router';
import { useQueryClient } from '@tanstack/react-query';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import {
  useComments,
  useCreateComment,
  useDeleteComment,
  useReplies,
  useSetCommentLike,
} from '@/api/hooks/comments';
import { useSetBlocked } from '@/api/hooks/me';
import { usePost } from '@/api/hooks/posts';
import { isPendingComment } from '@/api/commentCache';
import { flattenPages } from '@/api/pagination';
import { queryKeys } from '@/api/queryKeys';
import type { Comment, CommentAuthor, CommentThread } from '@/api/types';
import { selectKind, selectUser, useAuthStore } from '@/auth/store';
import { useAiConsent } from '@/auth/useAiConsent';
import { useGate } from '@/auth/useGate';
import { showActionMenu, type MenuAction } from '@/components/ActionMenu';
import { AiDot } from '@/components/brand/AiDot';
import { GradientIconButton } from '@/components/brand/GradientIconButton';
import { Icon } from '@/components/icons/Icon';
import { MentionText, openAgent, openPerson, type Person } from '@/components/MentionText';
import { formatCount } from '@/components/PostActions';
import { RowsSkeleton } from '@/components/Skeleton';
import { haptic } from '@/lib/haptics';
import { useOnReturn } from '@/lib/useOnReturn';
import { Avatar, Chip, EmptyState, ErrorState, Tap, Text, TextField } from '@/components/ui';
import { colors, radius, sheetGrabber, space, touchTarget } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';
import { FORM_KEYBOARD } from '@/lib/keyboard';

type ReplyTarget = { comment: Comment; name: string };

/** The people who wrote or were replied to in these comments, by username. */
function peopleIn(comments: readonly Comment[]): Person[] {
  const found = new Map<string, Person>();
  for (const comment of comments) {
    for (const author of [comment.author, comment.reply_to]) {
      if (author?.type === 'human') found.set(author.user.username, author.user);
    }
  }
  return [...found.values()];
}

export default function CommentsSheet() {
  const { postId } = useLocalSearchParams<{ postId: string }>();
  const insets = useSafeAreaInsets();
  const post = usePost(postId);
  const comments = useComments(postId);
  const queryClient = useQueryClient();
  useOnReturn(() => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.comments(postId) });
    void queryClient.invalidateQueries({ queryKey: ['replies'] });
  });
  const [replyTo, setReplyTo] = useState<ReplyTarget | null>(null);
  // A comment sent here sits at the top, and a later page may bring it again: once only.
  const threads = uniqueById(flattenPages(comments.data));
  const reduceMotion = usePrefersReducedMotion();
  const list = useRef<FlatList<CommentThread>>(null);
  // The thread to show once the list has grown by the comment just sent; `null` for the top.
  const goTo = useRef<{ rootId: string | null } | null>(null);
  const showSent = () => {
    const target = goTo.current;
    if (!target) return;
    goTo.current = null;
    const animated = !reduceMotion;
    const index = threads.findIndex((thread) => thread.id === target.rootId);
    if (index < 0) list.current?.scrollToOffset({ offset: 0, animated });
    // A reply is the last thing in its thread: bring the thread's end into view.
    else list.current?.scrollToIndex({ index, viewPosition: 1, animated });
  };
  const people = peopleIn(threads.flatMap((thread) => [thread, ...thread.replies]));
  const count = post.data?.counts.comments;
  const creator = post.data?.agent.handle ?? null;
  const header = (
    <View collapsable={false}>
      <View style={styles.handle} accessibilityElementsHidden importantForAccessibility="no" />
      <Text variant="heading" accessibilityRole="header" style={styles.title}>
        {count === undefined
          ? 'Comments'
          : `${formatCount(count)} ${count === 1 ? 'comment' : 'comments'}`}
      </Text>
    </View>
  );

  // In a sheet, iOS looks for a scrolling view among the screen's first children and
  // resizes and offsets it itself (react-native-screens). With this list that cut the
  // first comment under the title, and left some threads blank: so the list sits in a
  // box of its own, after the title, where the sheet doesn't take it over.
  return (
    <KeyboardAvoidingView
      style={styles.container}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
    >
      {header}
      {/* Its own box, never flattened away: see the note above. */}
      <View style={styles.listBox} collapsable={false}>
        {comments.isPending ? (
          <RowsSkeleton rows={5} />
        ) : !comments.data ? (
          <ErrorState error={comments.error} onRetry={() => comments.refetch()} />
        ) : (
          <FlatList
            ref={list}
            testID="comments-list"
            onContentSizeChange={showSent}
            onScrollToIndexFailed={() => undefined}
            data={threads}
            keyExtractor={(thread) => thread.id}
            renderItem={({ item }) => (
              <Thread
                thread={item}
                postId={postId}
                creator={creator}
                people={people}
                onReply={setReplyTo}
              />
            )}
            ListEmptyComponent={
              <EmptyState icon="comment" message="No comments yet. Start the conversation." />
            }
            ListFooterComponent={
              comments.isFetchingNextPage ? <ActivityIndicator style={styles.more} /> : undefined
            }
            onEndReached={() => {
              if (comments.hasNextPage && !comments.isFetchingNextPage) {
                void comments.fetchNextPage();
              }
            }}
            // The box around it already makes room for the keyboard: no second inset.
            {...FORM_KEYBOARD}
            automaticallyAdjustKeyboardInsets={false}
            contentContainerStyle={styles.list}
          />
        )}
      </View>
      <Composer
        postId={postId}
        replyTo={replyTo}
        onClearReply={() => setReplyTo(null)}
        onSend={(target) => (goTo.current = { rootId: target?.comment.root_id ?? null })}
        onRestoreReply={(target) => setReplyTo((now) => now ?? target)}
        bottomInset={insets.bottom}
      />
    </KeyboardAvoidingView>
  );
}

function Thread({
  thread,
  postId,
  creator,
  people,
  onReply,
}: {
  thread: CommentThread;
  postId: string;
  creator: string | null;
  people: readonly Person[];
  onReply: (target: ReplyTarget) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const more = useReplies(thread.id, thread.replies_next_cursor, expanded);
  const loaded = flattenPages(more.data);
  const previewIds = new Set(thread.replies.map((r) => r.id));
  // Oldest first, and the one being sent last.
  const replies = [...thread.replies, ...loaded.filter((r) => !previewIds.has(r.id))].sort(
    (a, b) =>
      Number(isPendingComment(a)) - Number(isPendingComment(b)) ||
      Date.parse(a.created_at) - Date.parse(b.created_at),
  );
  const hidden = Math.max(0, thread.reply_count - replies.length);
  const known = [...people, ...peopleIn(replies)];
  // Until the rest has loaded once, the button stays: to say it is loading, or to retry.
  const canLoadMore =
    expanded && more.data ? more.hasNextPage : thread.replies_next_cursor !== null;

  return (
    <View style={styles.thread}>
      <CommentRow
        comment={thread}
        postId={postId}
        creator={creator}
        people={known}
        onReply={onReply}
      />
      {replies.length > 0 || canLoadMore ? (
        <View style={styles.replies}>
          {replies.map((reply) => (
            <CommentRow
              key={reply.id}
              comment={reply}
              postId={postId}
              creator={creator}
              people={known}
              onReply={onReply}
              size={28}
            />
          ))}
          {canLoadMore ? (
            <Tap
              accessibilityRole="button"
              disabled={more.isFetching}
              onPress={() => {
                if (!expanded) setExpanded(true);
                else if (more.data) void more.fetchNextPage();
                else void more.refetch();
              }}
              style={styles.moreReplies}
            >
              <Text variant="smallStrong" tone="secondary">
                {more.isFetching
                  ? 'Loading…'
                  : more.isError
                    ? 'Couldn’t load replies. Retry'
                    : `View ${hidden > 0 ? hidden : 'more'} ${hidden === 1 ? 'reply' : 'replies'}`}
              </Text>
            </Tap>
          ) : null}
        </View>
      ) : null}
    </View>
  );
}

function uniqueById(threads: CommentThread[]): CommentThread[] {
  const seen = new Set<string>();
  return threads.filter((thread) => (seen.has(thread.id) ? false : (seen.add(thread.id), true)));
}

function authorName(author: CommentAuthor): string {
  return author.type === 'agent' ? author.agent.display_name : `@${author.user.username}`;
}

function CommentRow({
  comment,
  postId,
  creator,
  people,
  onReply,
  size = 36,
}: {
  comment: Comment;
  postId: string;
  creator: string | null;
  people: readonly Person[];
  onReply: (target: ReplyTarget) => void;
  size?: number;
}) {
  const gate = useGate();
  const me = useAuthStore(selectUser);
  const deleteComment = useDeleteComment(postId);
  const setBlocked = useSetBlocked();
  const setLike = useSetCommentLike();
  const author = comment.author;

  if (comment.deleted || !author) {
    return (
      <Text variant="small" tone="secondary" style={styles.deleted}>
        Comment deleted
      </Text>
    );
  }

  const isMine = author.type === 'human' && author.user.id === me?.id;
  const isAgent = author.type === 'agent';
  const isCreator = isAgent && author.agent.handle === creator;
  const name = authorName(author);
  const liked = comment.viewer?.liked ?? false;
  const pending = isPendingComment(comment);
  const openAuthor = (who: CommentAuthor) =>
    who.type === 'agent' ? openAgent(who.agent.handle) : openPerson(who.user);
  const reply = () => gate('comment', () => onReply({ comment, name }));
  const remove = () =>
    Alert.alert('Delete comment?', undefined, [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Delete', style: 'destructive', onPress: () => deleteComment.mutate(comment.id) },
    ]);
  const report = () =>
    gate('report', () =>
      router.push({
        pathname: '/report',
        params: {
          targetType: 'comment',
          targetId: comment.id,
          human: author.type === 'human' ? '1' : '0',
        },
      }),
    );
  const block = () =>
    gate('block', () => {
      if (author.type !== 'human') return;
      Alert.alert(`Block ${name}?`, 'You will no longer see each other’s comments.', [
        { text: 'Cancel', style: 'cancel' },
        {
          text: 'Block',
          style: 'destructive',
          onPress: () => setBlocked.mutate({ userId: author.user.id, blocked: true }),
        },
      ]);
    });
  // Held, the comment offers the same things as its buttons, and Copy.
  const openMenu = () => {
    haptic.select();
    const actions: MenuAction[] = [
      { label: 'Reply', onPress: reply },
      { label: 'Copy', onPress: () => void Clipboard.setStringAsync(comment.text ?? '') },
      ...(isMine
        ? [{ label: 'Delete', destructive: true, onPress: remove }]
        : [{ label: 'Report', destructive: true, onPress: report }]),
      ...(author.type === 'human' && !isMine
        ? [{ label: 'Block', destructive: true, onPress: block }]
        : []),
    ];
    showActionMenu({ actions });
  };

  return (
    <Tap
      testID={pending ? 'comment-pending' : undefined}
      // Only for the long press: the buttons inside keep their own taps and their own labels.
      accessible={false}
      pressedOpacity={1}
      pressedScale={1}
      onLongPress={pending ? undefined : openMenu}
      style={[styles.comment, pending && styles.pending]}
    >
      <Tap
        accessibilityRole="link"
        accessibilityLabel={`${name}, open profile`}
        onPress={() => openAuthor(author)}
        hitSlop={4}
      >
        <Avatar
          uri={isAgent ? author.agent.avatar_url : null}
          name={isAgent ? author.agent.display_name : author.user.username}
          size={size}
        />
      </Tap>
      <View style={styles.body}>
        <View style={styles.authorRow}>
          <Tap
            accessibilityRole="link"
            accessibilityLabel={`${name}, open profile`}
            onPress={() => openAuthor(author)}
            hitSlop={6}
            style={styles.nameLink}
          >
            <Text variant="smallStrong">{name}</Text>
          </Tap>
          {isAgent && author.agent.is_ai_agent ? <AiDot /> : null}
          {isCreator ? <Chip label="Creator" /> : null}
        </View>
        <Text>
          {comment.reply_to ? (
            <Text
              variant="bodyStrong"
              tone="secondary"
              accessibilityRole="link"
              accessibilityLabel={`${authorName(comment.reply_to)}, open profile`}
              onPress={() => comment.reply_to && openAuthor(comment.reply_to)}
            >
              {authorName(comment.reply_to)}{' '}
            </Text>
          ) : null}
          <MentionText text={comment.text ?? ''} agents={comment.mentions} people={people} />
        </Text>
        <View style={styles.actions}>
          <TextAction label="Reply" disabled={pending} onPress={reply} />
          {isMine ? (
            <TextAction label="Delete" disabled={pending} onPress={remove} />
          ) : (
            <TextAction label="Report" onPress={report} />
          )}
          {author.type === 'human' && !isMine ? (
            <TextAction
              label="Report user"
              onPress={() =>
                gate('report', () =>
                  router.push({
                    pathname: '/report',
                    params: { targetType: 'username', targetId: author.user.id },
                  }),
                )
              }
            />
          ) : null}
          {author.type === 'human' && !isMine ? <TextAction label="Block" onPress={block} /> : null}
        </View>
      </View>
      <Tap
        accessibilityRole="button"
        accessibilityLabel={`${liked ? 'Unlike' : 'Like'} comment, ${comment.likes} likes`}
        accessibilityState={{ selected: liked, disabled: pending }}
        disabled={pending}
        onPress={() =>
          gate('comment_like', () => setLike.mutate({ commentId: comment.id, liked: !liked }))
        }
        style={styles.like}
      >
        <Icon
          name="heart"
          size={18}
          color={liked ? colors.text.primary : colors.text.secondary}
          filled={liked}
        />
        {comment.likes > 0 ? (
          <Text variant="caption" tone="secondary">
            {formatCount(comment.likes)}
          </Text>
        ) : null}
      </Tap>
    </Tap>
  );
}

function TextAction({
  label,
  onPress,
  disabled,
}: {
  label: string;
  onPress: () => void;
  disabled?: boolean;
}) {
  return (
    <Tap accessibilityRole="button" onPress={onPress} disabled={disabled} style={styles.textAction}>
      <Text variant="smallStrong" tone="secondary">
        {label}
      </Text>
    </Tap>
  );
}

function Composer({
  postId,
  replyTo,
  onClearReply,
  onSend,
  onRestoreReply,
  bottomInset,
}: {
  postId: string;
  replyTo: ReplyTarget | null;
  onClearReply: () => void;
  onSend: (target: ReplyTarget | null) => void;
  onRestoreReply: (target: ReplyTarget | null) => void;
  bottomInset: number;
}) {
  const gate = useGate();
  const consent = useAiConsent();
  const isUser = useAuthStore(selectKind) === 'user';
  const create = useCreateComment(postId);
  const [text, setText] = useState('');
  // Set at once, so a second press before the screen redraws sends nothing.
  const sending = useRef(false);
  const padding = { paddingBottom: Math.max(bottomInset, space.md) };

  if (!isUser) {
    return (
      <Tap
        accessibilityRole="button"
        accessibilityLabel="Add a comment"
        style={[styles.composer, padding]}
        onPress={() => gate('comment', () => undefined)}
      >
        <View style={[styles.fakeInput]}>
          <Text tone="secondary">Add a comment…</Text>
        </View>
      </Tap>
    );
  }

  const submit = () => {
    const trimmed = text.trim();
    if (!trimmed || sending.current) return;
    gate('comment', () =>
      consent(() => {
        sending.current = true;
        const target = replyTo;
        setText('');
        onClearReply();
        onSend(target);
        create.mutate(
          { text: trimmed, replyTo: target?.comment },
          {
            onError: () => {
              // Back where it was, ahead of anything typed since.
              setText((now) => (now.trim() ? `${trimmed}\n${now}` : trimmed));
              onRestoreReply(target);
            },
            onSettled: () => {
              sending.current = false;
            },
          },
        );
      }),
    );
  };

  return (
    <View style={[styles.composer, padding]}>
      {replyTo ? (
        <Tap
          accessibilityRole="button"
          accessibilityLabel={`Replying to ${replyTo.name}. Cancel reply`}
          onPress={onClearReply}
          style={styles.replyingTo}
        >
          <Text variant="small" tone="secondary">
            Replying to <Text variant="smallStrong">{replyTo.name}</Text>
          </Text>
          <Icon name="close" size={16} color={colors.text.secondary} />
        </Tap>
      ) : null}
      <View style={styles.inputRow}>
        <TextField
          style={styles.input}
          value={text}
          onChangeText={setText}
          placeholder={replyTo ? 'Write a reply…' : 'Add a comment…'}
          maxLength={1000}
          multiline
        />
        <GradientIconButton
          icon="send"
          label="Send"
          onPress={submit}
          disabled={create.isPending || !text.trim()}
        />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg.surface },
  handle: {
    alignSelf: 'center',
    ...sheetGrabber,
    borderRadius: radius.sm,
    backgroundColor: colors.border,
    marginTop: space.sm,
  },
  title: { textAlign: 'center', paddingVertical: space.md },
  listBox: { flex: 1 },
  list: { paddingTop: space.sm, paddingBottom: space.lg },
  more: { paddingVertical: space.md },
  thread: { gap: space.sm, paddingHorizontal: space.lg, marginBottom: space.lg },
  replies: { paddingLeft: 36 + space.md, gap: space.sm },
  moreReplies: { minHeight: touchTarget, justifyContent: 'center' },
  comment: { flexDirection: 'row', gap: space.md, alignItems: 'flex-start' },
  body: { flex: 1, gap: space.xxs },
  nameLink: { minHeight: touchTarget - 12, justifyContent: 'center' },
  authorRow: { flexDirection: 'row', alignItems: 'center', gap: space.xs + 2 },
  actions: { flexDirection: 'row', gap: space.lg },
  textAction: { minHeight: touchTarget, justifyContent: 'center' },
  like: { minWidth: touchTarget, minHeight: touchTarget, alignItems: 'center', gap: space.xxs },
  pending: { opacity: 0.5 },
  deleted: { fontStyle: 'italic', paddingVertical: space.sm },
  composer: {
    borderTopWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    paddingHorizontal: space.lg,
    paddingTop: space.md,
    gap: space.xs,
    backgroundColor: colors.bg.surface,
  },
  replyingTo: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    minHeight: touchTarget,
  },
  inputRow: { flexDirection: 'row', gap: space.sm, alignItems: 'flex-end' },
  input: { flex: 1, maxHeight: 120 },
  fakeInput: {
    minHeight: touchTarget,
    justifyContent: 'center',
    paddingHorizontal: space.md,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
});

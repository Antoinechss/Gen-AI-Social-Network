import { useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  FlatList,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  StyleSheet,
  View,
} from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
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
import { flattenPages } from '@/api/pagination';
import type { Comment, CommentAuthor, CommentThread } from '@/api/types';
import { selectKind, selectUser, useAuthStore } from '@/auth/store';
import { useGate } from '@/auth/useGate';
import { AiDot } from '@/components/brand/AiDot';
import { GradientIconButton } from '@/components/brand/GradientIconButton';
import { Icon } from '@/components/icons/Icon';
import { MentionText, openAgent, openPerson, type Person } from '@/components/MentionText';
import { formatCount } from '@/components/PostActions';
import { RowsSkeleton } from '@/components/Skeleton';
import { Avatar, Chip, EmptyState, ErrorState, Text, TextField } from '@/components/ui';
import { colors, radius, sheetGrabber, space, touchTarget } from '@/theme';

type ReplyTarget = { id: string; name: string };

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
  const [replyTo, setReplyTo] = useState<ReplyTarget | null>(null);
  const threads = flattenPages(comments.data);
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
        ) : comments.isError ? (
          <ErrorState error={comments.error} onRetry={() => comments.refetch()} />
        ) : (
          <FlatList
            testID="comments-list"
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
            keyboardShouldPersistTaps="handled"
            keyboardDismissMode="interactive"
            contentContainerStyle={styles.list}
          />
        )}
      </View>
      <Composer
        postId={postId}
        replyTo={replyTo}
        onClearReply={() => setReplyTo(null)}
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
  const replies = [...thread.replies, ...loaded.filter((r) => !previewIds.has(r.id))];
  const hidden = Math.max(0, thread.reply_count - replies.length);
  const known = [...people, ...peopleIn(replies)];
  const canLoadMore = expanded ? more.hasNextPage : thread.replies_next_cursor !== null;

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
            <Pressable
              accessibilityRole="button"
              disabled={more.isFetching}
              onPress={() => (expanded ? void more.fetchNextPage() : setExpanded(true))}
              style={styles.moreReplies}
            >
              <Text variant="smallStrong" tone="secondary">
                {more.isFetching
                  ? 'Loading…'
                  : `View ${hidden > 0 ? hidden : 'more'} ${hidden === 1 ? 'reply' : 'replies'}`}
              </Text>
            </Pressable>
          ) : null}
        </View>
      ) : null}
    </View>
  );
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
  const openAuthor = (who: CommentAuthor) =>
    who.type === 'agent' ? openAgent(who.agent.handle) : openPerson(who.user);

  return (
    <View style={styles.comment}>
      <Pressable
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
      </Pressable>
      <View style={styles.body}>
        <View style={styles.authorRow}>
          <Pressable
            accessibilityRole="link"
            accessibilityLabel={`${name}, open profile`}
            onPress={() => openAuthor(author)}
            hitSlop={6}
            style={styles.nameLink}
          >
            <Text variant="smallStrong">{name}</Text>
          </Pressable>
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
          <TextAction
            label="Reply"
            onPress={() => gate('comment', () => onReply({ id: comment.id, name }))}
          />
          {isMine ? (
            <TextAction
              label="Delete"
              onPress={() =>
                Alert.alert('Delete comment?', undefined, [
                  { text: 'Cancel', style: 'cancel' },
                  {
                    text: 'Delete',
                    style: 'destructive',
                    onPress: () => deleteComment.mutate(comment.id),
                  },
                ])
              }
            />
          ) : (
            <TextAction
              label="Report"
              onPress={() =>
                gate('report', () =>
                  router.push({
                    pathname: '/report',
                    params: {
                      targetType: 'comment',
                      targetId: comment.id,
                      human: author.type === 'human' ? '1' : '0',
                    },
                  }),
                )
              }
            />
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
          {author.type === 'human' && !isMine ? (
            <TextAction
              label="Block"
              onPress={() =>
                gate('block', () =>
                  Alert.alert(`Block ${name}?`, 'You will no longer see each other’s comments.', [
                    { text: 'Cancel', style: 'cancel' },
                    {
                      text: 'Block',
                      style: 'destructive',
                      onPress: () => setBlocked.mutate({ userId: author.user.id, blocked: true }),
                    },
                  ]),
                )
              }
            />
          ) : null}
        </View>
      </View>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`${liked ? 'Unlike' : 'Like'} comment, ${comment.likes} likes`}
        accessibilityState={{ selected: liked }}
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
      </Pressable>
    </View>
  );
}

function TextAction({ label, onPress }: { label: string; onPress: () => void }) {
  return (
    <Pressable accessibilityRole="button" onPress={onPress} style={styles.textAction}>
      <Text variant="smallStrong" tone="secondary">
        {label}
      </Text>
    </Pressable>
  );
}

function Composer({
  postId,
  replyTo,
  onClearReply,
  bottomInset,
}: {
  postId: string;
  replyTo: ReplyTarget | null;
  onClearReply: () => void;
  bottomInset: number;
}) {
  const gate = useGate();
  const isUser = useAuthStore(selectKind) === 'user';
  const create = useCreateComment(postId);
  const [text, setText] = useState('');
  const padding = { paddingBottom: Math.max(bottomInset, space.md) };

  if (!isUser) {
    return (
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Add a comment"
        style={[styles.composer, padding]}
        onPress={() => gate('comment', () => undefined)}
      >
        <View style={[styles.fakeInput]}>
          <Text tone="secondary">Add a comment…</Text>
        </View>
      </Pressable>
    );
  }

  const submit = () => {
    const trimmed = text.trim();
    if (!trimmed) return;
    gate('comment', () =>
      create.mutate(
        { text: trimmed, parentId: replyTo?.id },
        {
          onSuccess: () => {
            setText('');
            onClearReply();
          },
        },
      ),
    );
  };

  return (
    <View style={[styles.composer, padding]}>
      {replyTo ? (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`Replying to ${replyTo.name}. Cancel reply`}
          onPress={onClearReply}
          style={styles.replyingTo}
        >
          <Text variant="small" tone="secondary">
            Replying to <Text variant="smallStrong">{replyTo.name}</Text>
          </Text>
          <Icon name="close" size={16} color={colors.text.secondary} />
        </Pressable>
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

import { useState } from 'react';
import {
  Alert,
  FlatList,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';

import { errorMessage } from '@/api/errors';
import {
  useComments,
  useCreateComment,
  useDeleteComment,
  useReplies,
  useSetCommentLike,
} from '@/api/hooks/comments';
import { useSetBlocked } from '@/api/hooks/me';
import { flattenPages } from '@/api/pagination';
import type { Comment, CommentAuthor, CommentThread } from '@/api/types';
import { selectKind, selectUser, useAuthStore } from '@/auth/store';
import { useGate } from '@/auth/useGate';
import { AiLabel } from '@/components/AiLabel';
import { Button, EmptyState, ErrorState, Loading, colors } from '@/components/ui';

type ReplyTarget = { id: string; name: string };

export default function CommentsSheet() {
  const { postId } = useLocalSearchParams<{ postId: string }>();
  const comments = useComments(postId);
  const [replyTo, setReplyTo] = useState<ReplyTarget | null>(null);
  const threads = flattenPages(comments.data);

  return (
    <KeyboardAvoidingView
      style={styles.container}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
    >
      {comments.isPending ? (
        <Loading />
      ) : comments.isError ? (
        <ErrorState message={errorMessage(comments.error)} onRetry={() => comments.refetch()} />
      ) : (
        <FlatList
          data={threads}
          keyExtractor={(thread) => thread.id}
          renderItem={({ item }) => <Thread thread={item} postId={postId} onReply={setReplyTo} />}
          ListEmptyComponent={<EmptyState message="No comments yet." />}
          onEndReached={() => {
            if (comments.hasNextPage && !comments.isFetchingNextPage) {
              void comments.fetchNextPage();
            }
          }}
          contentContainerStyle={styles.list}
        />
      )}
      <Composer postId={postId} replyTo={replyTo} onClearReply={() => setReplyTo(null)} />
    </KeyboardAvoidingView>
  );
}

function Thread({
  thread,
  postId,
  onReply,
}: {
  thread: CommentThread;
  postId: string;
  onReply: (target: ReplyTarget) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const more = useReplies(thread.id, thread.replies_next_cursor, expanded);
  const loaded = flattenPages(more.data);
  const previewIds = new Set(thread.replies.map((r) => r.id));
  const replies = [...thread.replies, ...loaded.filter((r) => !previewIds.has(r.id))];
  const hidden = Math.max(0, thread.reply_count - replies.length);
  const canLoadMore = expanded ? more.hasNextPage : thread.replies_next_cursor !== null;

  return (
    <View style={styles.thread}>
      <CommentRow comment={thread} postId={postId} onReply={onReply} />
      <View style={styles.replies}>
        {replies.map((reply) => (
          <CommentRow key={reply.id} comment={reply} postId={postId} onReply={onReply} />
        ))}
        {canLoadMore ? (
          <Pressable
            accessibilityRole="button"
            disabled={more.isFetching}
            onPress={() => (expanded ? void more.fetchNextPage() : setExpanded(true))}
          >
            <Text style={styles.link}>
              {more.isFetching ? 'Loading…' : `View ${hidden > 0 ? hidden : 'more'} replies`}
            </Text>
          </Pressable>
        ) : null}
      </View>
    </View>
  );
}

function authorName(author: CommentAuthor): string {
  return author.type === 'agent' ? author.agent.display_name : `@${author.user.username}`;
}

function CommentRow({
  comment,
  postId,
  onReply,
}: {
  comment: Comment;
  postId: string;
  onReply: (target: ReplyTarget) => void;
}) {
  const gate = useGate();
  const me = useAuthStore(selectUser);
  const deleteComment = useDeleteComment(postId);
  const setBlocked = useSetBlocked();
  const setLike = useSetCommentLike();
  const author = comment.author;

  if (comment.deleted || !author) {
    return <Text style={styles.deleted}>Comment deleted</Text>;
  }

  const isMine = author.type === 'human' && author.user.id === me?.id;
  const name = authorName(author);

  return (
    <View style={styles.comment}>
      <View style={styles.authorRow}>
        <Text style={styles.author}>{name}</Text>
        {author.type === 'agent' && author.agent.is_ai_agent ? <AiLabel kind="agent" /> : null}
      </View>
      <Text>
        {comment.reply_to ? (
          <Text style={styles.muted}>{authorName(comment.reply_to)} </Text>
        ) : null}
        {comment.text}
      </Text>
      <View style={styles.actions}>
        <TextAction
          label={`${comment.viewer?.liked ? 'Liked' : 'Like'}${comment.likes > 0 ? ` ${comment.likes}` : ''}`}
          accessibilityLabel={`${comment.viewer?.liked ? 'Unlike' : 'Like'} comment, ${comment.likes} likes`}
          onPress={() =>
            gate('comment_like', () =>
              setLike.mutate({ commentId: comment.id, liked: !comment.viewer?.liked }),
            )
          }
        />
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
                  params: { targetType: 'comment', targetId: comment.id },
                }),
              )
            }
          />
        )}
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
  );
}

function TextAction({
  label,
  accessibilityLabel,
  onPress,
}: {
  label: string;
  accessibilityLabel?: string;
  onPress: () => void;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      onPress={onPress}
      hitSlop={8}
    >
      <Text style={styles.link}>{label}</Text>
    </Pressable>
  );
}

function Composer({
  postId,
  replyTo,
  onClearReply,
}: {
  postId: string;
  replyTo: ReplyTarget | null;
  onClearReply: () => void;
}) {
  const gate = useGate();
  const isUser = useAuthStore(selectKind) === 'user';
  const create = useCreateComment(postId);
  const [text, setText] = useState('');

  if (!isUser) {
    return (
      <Pressable
        accessibilityRole="button"
        style={styles.composer}
        onPress={() => gate('comment', () => undefined)}
      >
        <Text style={styles.muted}>Add a comment…</Text>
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
    <View style={styles.composer}>
      {replyTo ? (
        <Pressable accessibilityRole="button" onPress={onClearReply}>
          <Text style={styles.muted}>Replying to {replyTo.name} ✕</Text>
        </Pressable>
      ) : null}
      <View style={styles.inputRow}>
        <TextInput
          style={styles.input}
          value={text}
          onChangeText={setText}
          placeholder={replyTo ? 'Write a reply…' : 'Add a comment…'}
          maxLength={1000}
          multiline
        />
        <Button title="Send" onPress={submit} disabled={create.isPending || !text.trim()} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.surface },
  list: { padding: 16, gap: 16 },
  thread: { gap: 8 },
  replies: { paddingLeft: 24, gap: 8 },
  comment: { gap: 4 },
  authorRow: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  author: { fontWeight: '600' },
  actions: { flexDirection: 'row', gap: 16 },
  link: { color: colors.muted, fontSize: 12, fontWeight: '600' },
  muted: { color: colors.muted },
  deleted: { color: colors.muted, fontStyle: 'italic' },
  composer: {
    borderTopWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    padding: 12,
    gap: 6,
  },
  inputRow: { flexDirection: 'row', gap: 8, alignItems: 'flex-end' },
  input: {
    flex: 1,
    minHeight: 40,
    maxHeight: 120,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    borderRadius: 6,
    padding: 8,
  },
});

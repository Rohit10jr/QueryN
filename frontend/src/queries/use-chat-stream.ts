// Manages the live streaming state for a chat. Consumes Django SSE events,
// builds an in-progress assistant message in memory, and merges it with the
// server-loaded history. On `done`, refetches the history so the live message
// is replaced with the canonical version from the DB.

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';

import type { AgentEvent, AgentErrorPayload } from '@/lib/django-stream';
import type { ChatHistoryResponse, HistoryMessage, HistoryPart } from '@/queries/use-chat-history-query';
import type { ListChatResponse } from '@/queries/use-chat-list-query';
import { createStreamEndNotifier } from '@/lib/stream-end-sound';
import {
	streamSqlAgent,
	cancelRun,
	ConcurrentRunError,
} from '@/lib/django-stream';
import {
	chatHistoryQueryKey,
	useChatHistoryQuery,
} from '@/queries/use-chat-history-query';
import { CHAT_LIST_QUERY_KEY  } from '@/queries/use-chat-list-query';
import { chatActivityStore } from '@/stores/chat-activity';

interface UseChatStreamOptions {
	threadId: string;
}

export function useChatStream({ threadId }: UseChatStreamOptions) {
	const qc = useQueryClient();
	const history = useChatHistoryQuery(threadId);

	const [liveUser, setLiveUser] = useState<HistoryMessage | null>(null);
	const [liveAssistant, setLiveAssistant] = useState<HistoryMessage | null>(null);
	const [isStreaming, setIsStreaming] = useState(false);
	const [streamError, setStreamError] = useState<AgentErrorPayload | undefined>();
	const abortRef = useRef<AbortController | null>(null);
	// run_id captured from the `run_started` SSE event — used by abort() to
	// POST /api/runs/<run_id>/cancel/ so the backend actually stops generating.
	const runIdRef = useRef<string | null>(null);
	// Mirrors of live state. The sendMessage closure runs async, so reading
	// `liveUser` / `liveAssistant` directly in the `finally` block would see
	// the values captured when sendMessage was called (always null). Refs let
	// us read what the SSE handler actually accumulated.
	const liveUserRef = useRef<HistoryMessage | null>(null);
	const liveAssistantRef = useRef<HistoryMessage | null>(null);
	useEffect(() => {
		liveUserRef.current = liveUser;
		liveAssistantRef.current = liveAssistant;
	});

	const messages = useMemo<HistoryMessage[]>(() => {
		const base = history.data?.messages ?? [];
		const extras: HistoryMessage[] = [];
		if (liveUser) extras.push(liveUser);
		if (liveAssistant) extras.push(liveAssistant);
		return [...base, ...extras];
	}, [history.data, liveUser, liveAssistant]);

	const handleEvent = useCallback(
		(event: AgentEvent) => {
			switch (event.type) {
				case 'run_started': {
					runIdRef.current = event.run_id;
					break;
				}

				case 'cancelled': {
					// Backend has acknowledged the cancel. The stream will close
					// next; the finally block in sendMessage handles cleanup.
					break;
				}

				case 'token': {
					const partType: 'reasoning' | 'text' = event.kind === 'reasoning' ? 'reasoning' : 'text';
					setLiveAssistant((prev) => {
						if (!prev) return prev;
						const last = prev.parts[prev.parts.length - 1];
						// Append into the current part if its type matches; otherwise start a new one.
						if (last && last.type === partType) {
							const updated: HistoryPart = { ...last, text: last.text + event.text };
							return { ...prev, parts: [...prev.parts.slice(0, -1), updated] };
						}
						return {
							...prev,
							parts: [...prev.parts, { type: partType, text: event.text }],
						};
					});
					break;
				}

				case 'tool_start': {
					setLiveAssistant((prev) =>
						prev
							? {
									...prev,
									parts: [
										...prev.parts,
										{
											type: 'tool-call',
											tool_call_id: '',
											tool_name: event.name,
											args: event.args,
										},
									],
								}
							: prev,
					);
					break;
				}

				case 'tool_result': {
					setLiveAssistant((prev) =>
						prev
							? {
									...prev,
									parts: [
										...prev.parts,
										{
											type: 'tool-result',
											tool_call_id: '',
											tool_name: event.name,
											content: event.content,
										},
									],
								}
							: prev,
					);
					break;
				}

				case 'title': {
					// Patch the sidebar list cache with the new title.
					qc.setQueryData<ListChatResponse>(CHAT_LIST_QUERY_KEY, (prev) => {
						if (!prev) return prev;
						return {
							...prev,
							chats: prev.chats.map((c) =>
								c.id === event.thread_id ? { ...c, title: event.title } : c,
							),
						};
					});
					break;
				}

				case 'error': {
					setStreamError({
						code: event.code,
						message: event.message,
						retryable: event.retryable,
						retry_after_seconds: event.retry_after_seconds,
						run_id: event.run_id,
						node: event.node,
					});
					break;
				}

				// 'done', 'thread_created', and 'result' events are ignored here.
				// 'done' is handled in the finally block below.
				// 'thread_created' applies only to the new-chat flow (deferred).
				// 'result' is redundant with tool_start/tool_result for display.
				default:
					break;
			}
		},
		[qc],
	);

	const sendMessage = useCallback(
		// opts includes `agent` from the shared ChatComposer; ignored here because
		// existing SQL chats can only ever stream against the SQL agent.
		async (text: string, opts?: { connectionId?: string; model?: string; agent?: string }) => {
			const trimmed = text.trim();
			if (!trimmed || isStreaming) return;

			setStreamError(undefined);
			setLiveUser({
				id: `live-user-${Date.now()}`,
				role: 'user',
				parts: [{ type: 'text', text: trimmed }],
				usage: null,
				created_at: null,
			});
			setLiveAssistant({
				id: `live-asst-${Date.now()}`,
				role: 'assistant',
				parts: [],
				usage: null,
				created_at: null,
			});
			setIsStreaming(true);
			// Surface a per-thread running indicator in the sidebar.
			chatActivityStore.setRunning(threadId, true);

			runIdRef.current = null;
			const controller = new AbortController();
			abortRef.current = controller;

			const notifier = createStreamEndNotifier();
			try {
				await streamSqlAgent({
					query: trimmed,
					threadId,
					model: opts?.model,
					signal: controller.signal,
					onEvent: (event) => {
						notifier.observe(event);
						handleEvent(event);
					},
				});
				notifier.finish();
			} catch (err) {
				if (err instanceof ConcurrentRunError) {
					setStreamError({
						code: 'BAD_REQUEST',
						message:
							'A previous response is still running. Stop it before sending a new message.',
						retryable: false,
						retry_after_seconds: null,
						run_id: err.existingRunId || null,
						node: null,
					});
				} else if ((err as Error).name !== 'AbortError') {
					setStreamError({
						code: 'INTERNAL',
						message: err instanceof Error ? err.message : String(err),
						retryable: true,
						retry_after_seconds: null,
						run_id: null,
						node: null,
					});
				}
			} finally {
				abortRef.current = null;
				runIdRef.current = null;
				setIsStreaming(false);
				chatActivityStore.setRunning(threadId, false);

				// Backend always finishes producing the response (even when the
				// frontend aborts the SSE), so we always flag unread if the user
				// isn't currently on this chat — the response will be there when
				// they reopen it.
				if (window.location.pathname !== `/${threadId}`) {
					chatActivityStore.setUnread(threadId, true);
				}

				// Promote the live turn into the canonical history cache, then
				// clear live state in the same render-batch window. We deliberately
				// DO NOT refetch from the backend here — that would replace the
				// just-seeded cache with the server's normalized version (real DB
				// ids, whitespace tweaks), which forces React to unmount and
				// remount the assistant message. The remount re-parses the
				// markdown and shifts layout by a few pixels → visible jerk at
				// stream end. The fresh-from-server copy will arrive naturally on
				// the next visit via React Query's stale-on-refetch behavior.
				const seedUser = liveUserRef.current;
				const seedAssistant = liveAssistantRef.current;
				if (seedUser || seedAssistant) {
					qc.setQueryData<ChatHistoryResponse>(
						chatHistoryQueryKey(threadId),
						(prev) => {
							const base = prev ?? { thread_id: threadId, messages: [] };
							const additions: HistoryMessage[] = [];
							if (seedUser) additions.push(seedUser);
							if (seedAssistant) additions.push(seedAssistant);
							return { ...base, messages: [...base.messages, ...additions] };
						},
					);
				}
				setLiveUser(null);
				setLiveAssistant(null);
			}
		},
		[threadId, handleEvent, isStreaming, qc],
	);

	const abort = useCallback(() => {
		// Tell the backend to stop (saves tokens + ends the run cleanly).
		// Fire-and-forget — we close the local SSE connection right after so
		// the UI returns to idle even if /cancel is slow or fails.
		const runId = runIdRef.current;
		if (runId) void cancelRun(runId);
		abortRef.current?.abort();
	}, []);

	// Cleanup-on-unmount: if the user leaves this chat mid-stream, abort the
	// client-side SSE. The backend keeps running and persists the full response
	// regardless, so reopening the chat shows the completed turn — the finally
	// block above flags it unread for that exact reason.
	useEffect(() => {
		return () => {
			abortRef.current?.abort();
		};
	}, []);

	return {
		messages,
		sendMessage,
		abort,
		isStreaming,
		isLoading: history.isLoading,
		error: history.error,
		streamError,
	};
}

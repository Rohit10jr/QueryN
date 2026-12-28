// Long-term memory queries — list / create / update / delete the memories the
// agent has learned about the user. Backed by the Django /api/memories/ API.

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/lib/api';

export interface Memory {
	id: string;
	content: string;
	category: string;
	source: 'agent' | 'user';
	created_at?: string;
	updated_at?: string;
}

export const MEMORIES_QUERY_KEY = ['memories'] as const;

interface MemoriesResponse {
	memories: Memory[];
	/** False when no embedding model is set up: nothing is learned or recalled. */
	enabled?: boolean;
}

const fetchMemories = () => api.get<MemoriesResponse>('/memories/');

export function useMemoriesQuery() {
	return useQuery({
		queryKey: MEMORIES_QUERY_KEY,
		queryFn: fetchMemories,
		select: (res) => res.memories,
	});
}

/** Whether memory is on for this installation. Unknown counts as on. */
export function useMemoryEnabled(): boolean {
	const query = useQuery({
		queryKey: MEMORIES_QUERY_KEY,
		queryFn: fetchMemories,
		select: (res) => res.enabled !== false,
	});
	return query.data ?? true;
}

export function useMemoryMutations() {
	const qc = useQueryClient();
	const invalidate = () => qc.invalidateQueries({ queryKey: MEMORIES_QUERY_KEY });

	const createMutation = useMutation({
		mutationFn: (vars: { content: string; category?: string }) =>
			api.post<{ memory: Memory }>('/memories/', vars),
		onSuccess: invalidate,
	});

	const updateMutation = useMutation({
		mutationFn: (vars: { memoryId: string; content: string }) =>
			api.patch<{ memory: Memory }>(`/memories/${vars.memoryId}/`, {
				content: vars.content,
			}),
		onSuccess: invalidate,
	});

	const deleteMutation = useMutation({
		mutationFn: (vars: { memoryId: string }) =>
			api.delete<void>(`/memories/${vars.memoryId}/`),
		onSuccess: invalidate,
	});

	return { createMutation, updateMutation, deleteMutation };
}

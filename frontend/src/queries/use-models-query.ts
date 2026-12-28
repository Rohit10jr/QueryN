import { useQuery } from '@tanstack/react-query';
import { api } from '@/lib/api';

/** A chat model an admin has enabled. `id` is what the agent routes accept as `model`. */
export interface ChatModel {
	id: string;
	model: string;
	name: string;
	provider: string;
	provider_label: string;
	context_window: number | null;
	max_output_tokens: number | null;
}

export interface ModelsResponse {
	models: ChatModel[];
	/** The model a new chat starts on; null when nothing is set up. */
	default: string | null;
}

export const MODELS_QUERY_KEY = ['models'] as const;

export const useModelsQuery = () => {
	return useQuery<ModelsResponse>({
		queryKey: MODELS_QUERY_KEY,
		queryFn: () => api.get<ModelsResponse>('/models/'),
		staleTime: 60_000,
	});
};

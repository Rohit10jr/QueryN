// Admin-only API for model providers, enabled models and default models.
// Every call returns the whole state, so the page re-renders from one object.
import { api, ApiError } from './api';

export interface AdminModel {
	id: string;
	name: string;
	context_window: number | null;
	max_output_tokens: number | null;
	enabled: boolean;
	/** Added by the admin by typing its id, not listed by the provider. */
	custom: boolean;
	/** Enabled, but the provider no longer lists it. */
	unlisted: boolean;
}

export type KeySource = 'saved' | 'environment' | 'none';

export interface AdminProvider {
	provider: string;
	label: string;
	installed: boolean;
	can_list_models: boolean;
	key_source: KeySource;
	/** A few characters of the key. The key itself is never sent to the browser. */
	key_preview: string;
	models: AdminModel[];
}

export interface AvailableProvider {
	provider: string;
	label: string;
	added: boolean;
	key_in_environment: boolean;
	can_list_models: boolean;
}

export type BackgroundMode = 'single' | 'per_job';

export interface ModelDefaults {
	chat_model: string;
	background_mode: BackgroundMode;
	background_model: string;
	title_model: string;
	summary_model: string;
	memory_model: string;
}

export interface EnabledModel {
	id: string;
	model: string;
	name: string;
	provider: string;
	provider_label: string;
	context_window: number | null;
	max_output_tokens: number | null;
}

export interface EmbeddingProvider {
	provider: string;
	label: string;
	/** The provider has a key (saved or in the environment) that can be shared. */
	has_provider_key: boolean;
}

/** The embedding model behind long-term memory. No provider means memory is off. */
export interface EmbeddingState {
	provider: string;
	model: string;
	same_key: boolean;
	key_source: 'provider' | 'environment' | 'own' | 'none';
	key_preview: string;
	enabled: boolean;
	/** The vector size a model has to produce. */
	dimensions: number;
	/** While memories exist, the only model that can be chosen. Empty when free. */
	locked_to: string;
	providers: EmbeddingProvider[];
}

export interface EmbeddingChoice {
	provider: string;
	model?: string;
	same_key?: boolean;
	api_key?: string;
}

export interface ModelAdminState {
	available_providers: AvailableProvider[];
	providers: AdminProvider[];
	settings: ModelDefaults;
	enabled_models: EnabledModel[];
	default_model: string | null;
	embedding: EmbeddingState;
}

export interface ProviderChange {
	/** A new key. An empty string removes the saved key so the environment's is used. */
	api_key?: string;
	enabled_models?: string[];
	add_models?: string[];
	remove_models?: string[];
}

const BASE = '/admin/models/';

export const modelAdminApi = {
	get: () => api.get<ModelAdminState>(BASE),
	addProvider: (provider: string, apiKey?: string) =>
		api.post<ModelAdminState>(`${BASE}providers/`, {
			provider,
			...(apiKey ? { api_key: apiKey } : {}),
		}),
	changeProvider: (provider: string, change: ProviderChange) =>
		api.patch<ModelAdminState>(`${BASE}providers/${provider}/`, change),
	refreshProvider: (provider: string) =>
		api.post<ModelAdminState>(`${BASE}providers/${provider}/refresh/`),
	removeProvider: (provider: string) => api.delete<ModelAdminState>(`${BASE}providers/${provider}/`),
	saveDefaults: (defaults: Partial<ModelDefaults>) =>
		api.put<ModelAdminState>(`${BASE}settings/`, defaults),
	/** Saved only if the model answers and its vectors are of the right size. */
	saveEmbedding: (choice: EmbeddingChoice) => api.put<ModelAdminState>(`${BASE}embedding/`, choice),
	listEmbeddingModels: (choice: EmbeddingChoice) =>
		api.post<{ models: { id: string; name: string }[] }>(`${BASE}embedding/models/`, choice),
};

/** The server's explanation of a failed call, as text for the admin. */
export function errorMessage(error: unknown): string {
	if (error instanceof ApiError) {
		const body = error.body as { error?: string } | null;
		if (body?.error) return body.error;
		if (error.status === 403) return 'Only an admin can change the model settings.';
		return error.message;
	}
	return error instanceof Error ? error.message : 'Something went wrong.';
}

export type UserRole = 'admin' | 'user' | 'viewer';

export const USER_ROLES = ['admin', 'user', 'viewer'] as const satisfies readonly UserRole[];

export const LLM_PROVIDERS = [
	'openai',
	'anthropic',
	'google',
	'mistral',
	'openrouter',
	'ollama',
	'bedrock',
	'vertex',
	'azure',
] as const;

export type LlmProvider = (typeof LLM_PROVIDERS)[number];

export type LlmSelectedModel = {
	provider: LlmProvider;
	modelId: string;
};

export const ALLOWED_IMAGE_MEDIA_TYPES = ['image/png', 'image/jpeg', 'image/gif', 'image/webp'] as const;
export type ImageMediaType = (typeof ALLOWED_IMAGE_MEDIA_TYPES)[number];

export type ImageUploadData = {
	mediaType: ImageMediaType;
	data: string;
};

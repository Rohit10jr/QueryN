import fixtures from './fixtures/static.json' with { type: 'json' };
import type { Page, Route } from '@playwright/test';

/**
 * A stand-in for the admin's model routes that keeps state, so a test can add
 * a provider, enable a model and see the page follow. Register it after
 * `mockApi`: it also answers `whoami` as an admin.
 */

interface Model {
	id: string;
	name: string;
	context_window: number | null;
	max_output_tokens: number | null;
	enabled: boolean;
	custom: boolean;
	unlisted: boolean;
}

interface Provider {
	provider: string;
	label: string;
	apiKey: string;
	models: Model[];
}

const LABELS: Record<string, string> = {
	groq: 'Groq',
	openai: 'OpenAI',
	anthropic: 'Anthropic',
	google_genai: 'Google',
};

/** Providers whose key sits in the server's environment in this stand-in. */
const KEY_IN_ENVIRONMENT = ['google_genai'];

/** What each provider "lists" when asked with a key. */
const LISTED: Record<string, Omit<Model, 'enabled' | 'custom' | 'unlisted'>[]> = {
	groq: [
		{ id: 'test-model-large', name: 'test-model-large', context_window: 131072, max_output_tokens: 65536 },
		{ id: 'test-model-small', name: 'test-model-small', context_window: 131072, max_output_tokens: 8192 },
	],
	openai: [
		{ id: 'test-chat-a', name: 'test-chat-a', context_window: null, max_output_tokens: null },
		{ id: 'test-chat-b', name: 'test-chat-b', context_window: null, max_output_tokens: null },
	],
	anthropic: [
		{ id: 'test-writer-1', name: 'Test Writer 1', context_window: 200000, max_output_tokens: 64000 },
	],
	google_genai: [
		{ id: 'test-flash', name: 'Test Flash', context_window: 1048576, max_output_tokens: 65536 },
	],
};

/** A key the stand-in's providers reject. */
export const REJECTED_KEY = 'a-key-the-provider-rejects';

const json = (route: Route, body: unknown, status = 200) =>
	route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });

export interface ModelAdminMock {
	/** Every request body sent to the admin routes, in order. */
	sent: { key: string; body: unknown }[];
}

export async function mockModelAdmin(
	page: Page,
	{ isAdmin = true, start = 'groq' }: { isAdmin?: boolean; start?: 'groq' | 'empty' } = {},
): Promise<ModelAdminMock> {
	const providers: Provider[] = [];
	const settings = {
		chat_model: '',
		background_mode: 'single',
		background_model: '',
		title_model: '',
		summary_model: '',
		memory_model: '',
	};
	const sent: ModelAdminMock['sent'] = [];

	const listed = (slug: string): Model[] =>
		LISTED[slug].map((m) => ({ ...m, enabled: false, custom: false, unlisted: false }));

	if (start === 'groq') {
		providers.push({
			provider: 'groq',
			label: LABELS.groq,
			apiKey: 'test-key-ending-in-9f3a',
			models: listed('groq').map((m) => ({ ...m, enabled: true })),
		});
		settings.chat_model = 'groq:test-model-large';
	}

	const enabledModels = () =>
		providers.flatMap((p) =>
			p.models
				.filter((m) => m.enabled)
				.map((m) => ({
					id: `${p.provider}:${m.id}`,
					model: m.id,
					name: m.name,
					provider: p.provider,
					provider_label: p.label,
					context_window: m.context_window,
					max_output_tokens: m.max_output_tokens,
				})),
		);

	const state = () => {
		const enabled = enabledModels();
		const usable = new Set(enabled.map((m) => m.id));
		for (const field of ['chat_model', 'background_model', 'title_model', 'summary_model', 'memory_model'] as const) {
			if (settings[field] && !usable.has(settings[field])) settings[field] = '';
		}
		return {
			available_providers: Object.entries(LABELS).map(([provider, label]) => ({
				provider,
				label,
				added: providers.some((p) => p.provider === provider),
				key_in_environment: KEY_IN_ENVIRONMENT.includes(provider),
				can_list_models: true,
			})),
			providers: providers.map((p) => ({
				provider: p.provider,
				label: p.label,
				installed: true,
				can_list_models: true,
				key_source: p.apiKey ? 'saved' : KEY_IN_ENVIRONMENT.includes(p.provider) ? 'environment' : 'none',
				key_preview: p.apiKey ? `…${p.apiKey.slice(-4)}` : '…env1',
				models: p.models,
			})),
			settings,
			enabled_models: enabled,
			default_model: settings.chat_model || enabled[0]?.id || null,
		};
	};

	await page.route('**/api/whoami/', (route) => json(route, { ...fixtures.user, is_admin: isAdmin }));

	await page.route('**/api/models/', (route) => {
		const s = state();
		return json(route, { models: s.enabled_models, default: s.default_model });
	});

	await page.route('**/api/admin/models/**', (route) => {
		const request = route.request();
		const method = request.method();
		const path = new URL(request.url()).pathname.replace(/^\/api\/admin\/models\//, '');
		const body = (request.postDataJSON() ?? {}) as Record<string, unknown>;
		if (!isAdmin) {
			return json(route, { detail: 'You do not have permission to perform this action.' }, 403);
		}
		if (method !== 'GET') {
			sent.push({ key: `${method} ${path}`, body });
		}

		if (method === 'GET' && path === '') {
			return json(route, state());
		}
		if (method === 'POST' && path === 'providers/') {
			const slug = String(body.provider);
			const apiKey = String(body.api_key ?? '');
			if (apiKey === REJECTED_KEY) {
				return json(route, { error: 'The provider rejected this API key.' }, 400);
			}
			if (providers.some((p) => p.provider === slug)) {
				return json(route, { error: 'This provider has already been added.' }, 409);
			}
			providers.push({ provider: slug, label: LABELS[slug], apiKey, models: listed(slug) });
			return json(route, state(), 201);
		}
		if (method === 'PUT' && path === 'settings/') {
			Object.assign(settings, body);
			return json(route, state());
		}
		const match = path.match(/^providers\/([a-z_]+)\/(refresh\/)?$/);
		const provider = match && providers.find((p) => p.provider === match[1]);
		if (!match || !provider) {
			return json(route, { error: 'This provider has not been added.' }, 404);
		}
		if (method === 'DELETE') {
			providers.splice(providers.indexOf(provider), 1);
			return json(route, state());
		}
		if (method === 'POST' && match[2]) {
			// The provider now lists one more model.
			if (!provider.models.some((m) => m.id === 'test-model-new')) {
				provider.models.push({
					id: 'test-model-new',
					name: 'test-model-new',
					context_window: 32768,
					max_output_tokens: null,
					enabled: false,
					custom: false,
					unlisted: false,
				});
			}
			return json(route, state());
		}
		if (method === 'PATCH') {
			if (body.api_key === REJECTED_KEY) {
				return json(route, { error: 'The provider rejected this API key.' }, 400);
			}
			if (typeof body.api_key === 'string') {
				provider.apiKey = body.api_key;
			}
			for (const id of (body.add_models as string[] | undefined) ?? []) {
				const existing = provider.models.find((m) => m.id === id);
				if (existing) {
					existing.enabled = true;
					continue;
				}
				provider.models.push({
					id,
					name: id,
					context_window: null,
					max_output_tokens: null,
					enabled: true,
					custom: true,
					unlisted: false,
				});
			}
			const removed = (body.remove_models as string[] | undefined) ?? [];
			provider.models = provider.models.filter((m) => !(m.custom && removed.includes(m.id)));
			if (Array.isArray(body.enabled_models)) {
				const wanted = body.enabled_models as string[];
				const unknown = wanted.filter((id) => !provider.models.some((m) => m.id === id));
				if (unknown.length) {
					return json(route, { error: `Not a model of this provider: ${unknown.join(', ')}` }, 400);
				}
				provider.models = provider.models.map((m) => ({ ...m, enabled: wanted.includes(m.id) }));
			}
			return json(route, state());
		}
		return json(route, { error: 'Not handled by the stand-in.' }, 400);
	});

	return { sent };
}


import schemaProject from './fixtures/schema-project.json' with { type: 'json' };
import sqlAgentStream from './fixtures/sql-agent-stream.json' with { type: 'json' };
import fixtures from './fixtures/static.json' with { type: 'json' };
import threadHistory from './fixtures/thread-history.json' with { type: 'json' };
import type { Page, Route } from '@playwright/test';

export const ids = fixtures.ids;
export const testUser = fixtures.user;

const json = (route: Route, body: unknown, status = 200) =>
	route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });

/** One server-sent-events body, in the `data: <json>\n\n` framing the client parses. */
const sseBody = (events: unknown[]) => events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('');

/**
 * Answer every /api request from fixtures. Returns the list of requests that
 * had no fixture, so a test can assert the client called nothing unexpected.
 */
export async function mockApi(page: Page): Promise<string[]> {
	const unhandled: string[] = [];

	await page.route('**/api/**', (route) => {
		const request = route.request();
		const method = request.method();
		const path = new URL(request.url()).pathname.replace(/^\/api/, '');
		const key = `${method} ${path}`;

		if (key === 'POST /token/') {
			return json(route, {
				success: true,
				message: 'Login successful',
				access: 'test-access-token',
				refresh: 'test-refresh-token',
				user: testUser,
			});
		}
		if (key === 'POST /signup/') {
			return json(route, { message: 'Account created. Please check your email to verify.' }, 201);
		}
		if (key === 'POST /email/verify/') {
			return json(route, { message: 'Email verified successfully.' });
		}
		if (key === 'POST /logout/') {
			return json(route, { message: 'Logged out' });
		}
		if (key === 'PUT /update-profile/') {
			return json(route, { success: true, message: 'Profile updated', user: testUser });
		}
		if (key === 'GET /whoami/') {
			return json(route, testUser);
		}
		if (key === 'GET /connections/') {
			return json(route, fixtures.connections);
		}
		if (key === 'GET /threads/') {
			return json(route, fixtures.threads);
		}
		if (key === 'GET /schema-projects/') {
			return json(route, fixtures.schemaProjects);
		}
		if (key === 'GET /memories/') {
			return json(route, fixtures.memories);
		}
		if (key === 'GET /models/') {
			return json(route, fixtures.models);
		}
		if (key === 'GET /usage/') {
			return json(route, fixtures.usage);
		}
		if (key === `GET /threads/${ids.threadId}/history/`) {
			return json(route, threadHistory);
		}
		if (key === `GET /schema-project/${ids.schemaSlug}/`) {
			return json(route, schemaProject);
		}
		if (key === 'POST /sql-agent/') {
			return route.fulfill({
				status: 200,
				contentType: 'text/event-stream',
				body: sseBody(sqlAgentStream),
			});
		}

		unhandled.push(key);
		return json(route, { detail: `No fixture for ${key}` }, 404);
	});

	return unhandled;
}

/** Start the page already signed in, the way a returning user would be. */
export async function signIn(page: Page): Promise<void> {
	await page.addInitScript(() => {
		localStorage.setItem('auth.access', 'test-access-token');
		localStorage.setItem('auth.refresh', 'test-refresh-token');
	});
}

/**
 * Replace the browser's audio output with a counter, so a test can assert how
 * many notification sounds were started without producing any audio.
 */
export async function countSounds(page: Page): Promise<() => Promise<number>> {
	await page.addInitScript(() => {
		const state = window as unknown as { __sounds: number };
		state.__sounds = 0;
		const node = () => ({
			connect() {},
			start() {},
			stop() {},
			type: 'sine',
			frequency: { value: 0 },
			gain: { setValueAtTime() {}, linearRampToValueAtTime() {}, exponentialRampToValueAtTime() {} },
		});
		class FakeAudioContext {
			currentTime = 0;
			destination = {};
			constructor() {
				state.__sounds += 1;
			}
			createOscillator = node;
			createGain = node;
			close() {}
		}
		(window as unknown as { AudioContext: unknown }).AudioContext = FakeAudioContext;
	});
	return () => page.evaluate(() => (window as unknown as { __sounds: number }).__sounds);
}

/** Make the next SQL agent run fail with an error event instead of an answer. */
export async function failSqlAgent(page: Page): Promise<void> {
	await page.route('**/api/sql-agent/', (route) =>
		route.fulfill({
			status: 200,
			contentType: 'text/event-stream',
			body: sseBody([
				{
					type: 'error',
					code: 'INTERNAL',
					message: 'The model is unavailable.',
					retryable: true,
					retry_after_seconds: null,
					run_id: null,
					node: null,
				},
			]),
		}),
	);
}

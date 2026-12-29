import { readFileSync } from 'node:fs';

import { expect, test } from '@playwright/test';

import { SHOTS, evidence } from './evidence';
import { countSounds, failSqlAgent, ids, mockApi, signIn, testUser } from './mock-api';
import { REJECTED_KEY, mockModelAdmin } from './mock-model-admin';
import type { Page } from '@playwright/test';

test.describe('tab icon', () => {
	// The tab icon once drifted from the logo: a sharp diamond in the tab, a
	// rounded one in the app.
	const shape = (svg: string) => svg.match(/<rect x="9\.5"[^>]*transform="[^"]*"/)?.[0];

	test('it is the logo shown in the app', async ({ page }) => {
		const logo = readFileSync('src/components/icons/queryn-logo-plain.svg', 'utf8');
		await mockApi(page);
		await page.goto('/login');

		const href = await page.locator('link#favicon').getAttribute('href');
		const icon = await (await page.request.get(href!)).text();

		expect(shape(logo)).toBeTruthy();
		expect(shape(icon)).toBe(shape(logo));
	});

	test('offline, it turns grey and keeps the same shape', async ({ page, context }) => {
		const logo = readFileSync('src/components/icons/queryn-logo-plain.svg', 'utf8');
		await mockApi(page);
		await page.goto('/login');

		await context.setOffline(true);
		await expect(page.locator('link#favicon')).toHaveAttribute('href', /^data:image\/svg\+xml,/);
		const href = await page.locator('link#favicon').getAttribute('href');
		const icon = decodeURIComponent(href!.replace('data:image/svg+xml,', ''));

		expect(shape(icon)).toBe(shape(logo));
		expect(icon).toContain('#595959');
	});
});

test.describe('signed out', () => {
	test('sign up leads to the check-your-email screen', async ({ page }) => {
		const unhandled = await mockApi(page);
		await page.goto('/signup');
		await page.fill('[name=firstName]', testUser.first_name);
		await page.fill('[name=lastName]', testUser.last_name);
		await page.fill('[name=email]', testUser.email);
		await page.fill('[name=password]', 'Test-Pass-0000!');
		await page.fill('[name=confirmPassword]', 'Test-Pass-0000!');
		await evidence(page, 'signup--anonymous');
		await page.click('button[type=submit]');

		await expect(page).toHaveURL(/\/verify-email-sent/);
		await expect(page.getByText(testUser.email)).toBeVisible();
		await evidence(page, 'verify-email-sent--anonymous');
		expect(unhandled).toEqual([]);
	});

	test('the emailed link verifies the address', async ({ page }) => {
		const unhandled = await mockApi(page);
		const verify = page.waitForRequest((r) => r.url().endsWith('/api/email/verify/'));
		await page.goto('/verify-email?uid=MQ&token=test-token');

		expect((await verify).postDataJSON()).toEqual({ uid: 'MQ', token: 'test-token' });
		await expect(page.getByText(/verified/i).first()).toBeVisible();
		await evidence(page, 'verify-email--anonymous');
		expect(unhandled).toEqual([]);
	});

	test('log in lands on the home screen', async ({ page }) => {
		const unhandled = await mockApi(page);
		await page.goto('/login');
		await page.fill('[name=email]', testUser.email);
		await page.fill('[name=password]', 'Test-Pass-0000!');
		await evidence(page, 'login--anonymous');
		await page.click('button[type=submit]');

		await expect(page).toHaveURL('/');
		await expect(page.getByText(`${testUser.first_name} ${testUser.last_name}, what do you want to know?`)).toBeVisible();
		await evidence(page, 'home--user');
		expect(unhandled).toEqual([]);
	});

	test('the password reset pages render without a session', async ({ page }) => {
		const unhandled = await mockApi(page);

		await page.goto('/forgot-password');
		await expect(page.locator('[name=email]')).toBeVisible();
		await evidence(page, 'forgot-password--anonymous');

		await page.goto('/reset-password?uid=MQ&token=test-token');
		await expect(page.locator('input[type=password]').first()).toBeVisible();
		await evidence(page, 'reset-password--anonymous');
		expect(unhandled).toEqual([]);
	});

	test('a protected page redirects to log in', async ({ page }) => {
		await mockApi(page);
		await page.goto('/connections');
		await expect(page).toHaveURL(/\/login/);
	});
});

test.describe('signed in', () => {
	test.beforeEach(async ({ page }) => {
		await signIn(page);
	});

	test('the home screen describes the agent that is selected', async ({ page }) => {
		await mockApi(page);
		await page.goto('/');
		const name = `${testUser.first_name} ${testUser.last_name}`;

		await expect(page.getByRole('heading', { name: `${name}, what do you want to know?` })).toBeVisible();
		await expect(page.getByText('Pick a database and ask about your data in plain words.')).toBeVisible();
		await expect(page.getByText('Designing a new database? Try the Schema agent.')).toBeVisible();

		await page.getByRole('button', { name: /SQL Agent/ }).click();
		await page.getByRole('menuitem', { name: /Schema Agent/ }).click();

		await expect(page.getByRole('heading', { name: `${name}, what do you want to build?` })).toBeVisible();
		await expect(
			page.getByText('Describe your idea and get the tables, and the SQL to create them.'),
		).toBeVisible();
		await expect(page.getByText('Already have data? Try the SQL agent.')).toBeVisible();
		await evidence(page, 'home-schema-agent--user');

		// The choice is remembered, so a reload opens on the same agent and text.
		await page.reload();
		await expect(page.getByRole('heading', { name: `${name}, what do you want to build?` })).toBeVisible();
	});

	test('asking the SQL agent streams tool calls and an answer', async ({ page }) => {
		const unhandled = await mockApi(page);
		await page.goto('/');
		await page.getByText('Select database').click();
		await page.getByText('Netflix (sample)').first().click();
		await page.locator('textarea').first().fill('How many titles are movies vs TV shows? Show a chart.');
		const sent = page.waitForRequest((r) => r.url().endsWith('/api/sql-agent/'));
		await page.keyboard.press('Enter');

		expect((await sent).postDataJSON()).toMatchObject({
			connection_id: ids.connectionId,
			model: 'groq:test-model-large',
		});
		await expect(page).toHaveURL(`/${ids.threadId}`);
		await expect(page.getByText('run_sql_query').first()).toBeVisible();
		await expect(page.getByText(/6,131/).last()).toBeVisible();
		await evidence(page, 'chat-answer--user');
		expect(unhandled).toEqual([]);
	});

	test('the model picker lists the models the server offers and sends the chosen one', async ({ page }) => {
		const unhandled = await mockApi(page);
		await page.goto('/');

		const picker = page.getByRole('button', { name: 'Model' });
		await expect(picker).toHaveText(/test-model-large/);
		await picker.click();
		await expect(page.getByText('Groq · 131K context · default')).toBeVisible();
		await evidence(page, 'model-picker--user');
		await page.getByRole('menuitem', { name: /test-model-small/ }).click();
		await expect(picker).toHaveText(/test-model-small/);

		await page.getByText('Select database').click();
		await page.getByText('Netflix (sample)').first().click();
		await page.locator('textarea').first().fill('How many titles?');
		const sent = page.waitForRequest((r) => r.url().endsWith('/api/sql-agent/'));
		await page.keyboard.press('Enter');

		expect((await sent).postDataJSON()).toMatchObject({ model: 'groq:test-model-small' });
		expect(unhandled).toEqual([]);
	});

	test('a saved model that is no longer offered falls back to the default', async ({ page }) => {
		await mockApi(page);
		await page.addInitScript(() => localStorage.setItem('chat.model', 'a-model-that-was-removed'));
		await page.goto('/');

		await expect(page.getByRole('button', { name: 'Model' })).toHaveText(/test-model-large/);
	});

	test('a model saved under its old, bare id is still selected', async ({ page }) => {
		await mockApi(page);
		await page.addInitScript(() => localStorage.setItem('chat.model', 'test-model-small'));
		await page.goto('/');

		await expect(page.getByRole('button', { name: 'Model' })).toHaveText(/test-model-small/);
	});

	test('when the model list cannot be loaded the composer says so and offers a retry', async ({ page }) => {
		await mockApi(page);
		let fail = true;
		await page.route('**/api/models/', (route) =>
			fail
				? route.fulfill({ status: 500, contentType: 'application/json', body: '{}' })
				: route.fallback(),
		);
		await page.goto('/');

		await expect(page.getByText('The list of models could not be loaded.')).toBeVisible({ timeout: 20_000 });
		await expect(page.getByText('No model is set up yet.')).toBeHidden();
		fail = false;
		await page.getByRole('button', { name: 'Try again' }).click();
		await expect(page.getByRole('button', { name: 'Model' })).toHaveText(/test-model-large/);
	});

	test('with no model set up the composer says so and cannot send', async ({ page }) => {
		await mockApi(page);
		await page.route('**/api/models/', (route) =>
			route.fulfill({
				status: 200,
				contentType: 'application/json',
				body: JSON.stringify({ models: [], default: null }),
			}),
		);
		await page.goto('/');

		await expect(page.getByText('No model is set up yet.')).toBeVisible();
		await expect(page.getByRole('button', { name: 'Model' })).toBeDisabled();
		await page.getByText('Select database').click();
		await page.getByText('Netflix (sample)').first().click();
		await page.locator('textarea').first().fill('How many titles?');
		await expect(page.getByTitle('Send')).toBeDisabled();
		await evidence(page, 'model-none-set-up--user');
	});

	test('an admin sees the providers, their models and the defaults', async ({ page }) => {
		const unhandled = await mockApi(page);
		await mockModelAdmin(page);
		await page.goto('/settings/models');

		const groq = page.getByRole('region', { name: 'Groq' });
		await expect(groq.getByText('Key …9f3a · 2 of 2 models enabled')).toBeVisible();
		await expect(groq.getByLabel('test-model-large')).toBeChecked();
		await expect(groq.getByText('131K context · 66K output')).toBeVisible();
		await expect(page.getByLabel('Chat model')).toHaveValue('groq:test-model-large');
		await expect(page.getByRole('link', { name: 'Models' })).toBeVisible();
		expect(unhandled).toEqual([]);
		await evidence(page, 'settings-models--admin');
	});

	test('an admin adds a provider, enables a model and it appears in the chat picker', async ({ page }) => {
		await mockApi(page);
		const admin = await mockModelAdmin(page);
		await page.goto('/settings/models');

		await page.getByLabel('Provider', { exact: true }).selectOption('anthropic');
		await page.getByLabel('API key', { exact: true }).fill('a-key-ending-in-77aa');
		await evidence(page, 'settings-models-add-provider--admin');
		await page.getByRole('button', { name: 'Add', exact: true }).click();

		const anthropic = page.getByRole('region', { name: 'Anthropic' });
		await expect(anthropic.getByText('Key …77aa · 0 of 1 models enabled')).toBeVisible();
		await expect(page.getByLabel('API key', { exact: true })).toHaveValue('');
		// The box follows the server's answer, so it is clicked and then awaited.
		await anthropic.getByLabel('Test Writer 1').click();
		await expect(anthropic.getByLabel('Test Writer 1')).toBeChecked();
		await expect(anthropic.getByText('1 of 1 models enabled')).toBeVisible();
		expect(admin.sent.at(-1)).toEqual({
			key: 'PATCH providers/anthropic/',
			body: { enabled_models: ['test-writer-1'] },
		});

		await page.goto('/');
		await page.getByRole('button', { name: 'Model' }).click();
		await expect(page.getByRole('menuitem', { name: /Test Writer 1/ })).toBeVisible();
	});

	test('a key the provider rejects is reported and the provider is not added', async ({ page }) => {
		await mockApi(page);
		await mockModelAdmin(page);
		await page.goto('/settings/models');

		await page.getByLabel('Provider', { exact: true }).selectOption('openai');
		await page.getByLabel('API key', { exact: true }).fill(REJECTED_KEY);
		await page.getByRole('button', { name: 'Add', exact: true }).click();

		await expect(page.getByText('The provider rejected this API key.')).toBeVisible();
		await expect(page.getByRole('region', { name: 'OpenAI' })).toHaveCount(0);
		await evidence(page, 'settings-models-rejected-key--admin');
	});

	test('a provider whose key is in the environment can be added without typing one', async ({ page }) => {
		await mockApi(page);
		const admin = await mockModelAdmin(page);
		await page.goto('/settings/models');

		await expect(page.getByRole('button', { name: 'Add', exact: true })).toBeDisabled();
		await page.getByLabel('Provider', { exact: true }).selectOption('google_genai');
		await page.getByRole('button', { name: 'Add', exact: true }).click();

		await expect(
			page.getByRole('region', { name: 'Google' }).getByText('Key from the environment'),
		).toBeVisible();
		expect(admin.sent[0]).toEqual({ key: 'POST providers/', body: { provider: 'google_genai' } });
	});

	test('an admin adds a model by its id, changes a key and removes a provider', async ({ page }) => {
		await mockApi(page);
		const admin = await mockModelAdmin(page);
		await page.goto('/settings/models');
		const groq = page.getByRole('region', { name: 'Groq' });

		await groq.getByLabel('Model id to add to Groq').fill('vendor/typed-by-hand');
		await groq.getByRole('button', { name: 'Add model' }).click();
		await expect(groq.getByText('added by id')).toBeVisible();
		await groq.getByRole('button', { name: 'Remove vendor/typed-by-hand' }).click();
		await expect(groq.getByText('added by id')).toHaveCount(0);

		await groq.getByRole('button', { name: 'Change key' }).click();
		await groq.getByLabel('New API key for Groq').fill('another-key-ending-in-b2c4');
		await groq.getByRole('button', { name: 'Save key' }).click();
		await expect(groq.getByText('Key …b2c4')).toBeVisible();

		await groq.getByRole('button', { name: 'Remove Groq' }).click();
		await page.getByRole('button', { name: 'Remove', exact: true }).click();
		await expect(page.getByText('No provider has been added yet.')).toBeVisible();
		expect(admin.sent.map((s) => s.key)).toEqual([
			'PATCH providers/groq/',
			'PATCH providers/groq/',
			'PATCH providers/groq/',
			'DELETE providers/groq/',
		]);
	});

	test('refreshing a provider shows the models it lists now and keeps what is enabled', async ({ page }) => {
		await mockApi(page);
		await mockModelAdmin(page);
		await page.goto('/settings/models');
		const groq = page.getByRole('region', { name: 'Groq' });

		await groq.getByRole('button', { name: 'Refresh models' }).click();

		await expect(groq.getByText('2 of 3 models enabled')).toBeVisible();
		await expect(groq.getByLabel('test-model-new')).not.toBeChecked();
		await expect(groq.getByText('33K context')).toBeVisible();
	});

	test('a rejected new key is reported, the old key stays and a closed form forgets what was typed', async ({
		page,
	}) => {
		await mockApi(page);
		await mockModelAdmin(page);
		await page.goto('/settings/models');
		const groq = page.getByRole('region', { name: 'Groq' });

		await groq.getByRole('button', { name: 'Change key' }).click();
		await groq.getByLabel('New API key for Groq').fill(REJECTED_KEY);
		await groq.getByRole('button', { name: 'Save key' }).click();

		await expect(groq.getByText('The provider rejected this API key.')).toBeVisible();
		await expect(groq.getByText('Key …9f3a')).toBeVisible();
		await groq.getByRole('button', { name: 'Change key' }).click();
		await groq.getByRole('button', { name: 'Change key' }).click();
		await expect(groq.getByLabel('New API key for Groq')).toHaveValue('');
	});

	test('the empty chat model option names the model the server would really use', async ({ page }) => {
		await mockApi(page);
		await mockModelAdmin(page);
		await page.goto('/settings/models');

		await page.getByLabel('Chat model').selectOption('groq:test-model-small');
		await expect(page.getByLabel('Chat model')).toHaveValue('groq:test-model-small');

		await expect(page.getByLabel('Chat model').locator('option').first()).toHaveText(
			'First enabled model (test-model-large)',
		);
	});

	test('while one change is on its way no other change can be started', async ({ page }) => {
		await mockApi(page);
		await mockModelAdmin(page);
		let release: () => void = () => {};
		const held = new Promise<void>((resolve) => (release = resolve));
		await page.route('**/api/admin/models/providers/groq/refresh/', async (route) => {
			await held;
			await route.fallback();
		});
		await page.goto('/settings/models');
		const groq = page.getByRole('region', { name: 'Groq' });

		await groq.getByRole('button', { name: 'Refresh models' }).click();

		await expect(groq.getByLabel('test-model-large')).toBeDisabled();
		await expect(groq.getByRole('button', { name: 'Remove Groq' })).toBeDisabled();
		await expect(groq.getByRole('button', { name: 'Change key' })).toBeDisabled();
		await expect(page.getByLabel('Chat model')).toBeDisabled();
		release();
		await expect(groq.getByLabel('test-model-large')).toBeEnabled();
	});

	test('an admin sets the default chat model and a model for each background job', async ({ page }) => {
		await mockApi(page);
		const admin = await mockModelAdmin(page);
		await page.goto('/settings/models');

		await page.getByLabel('Chat model').selectOption('groq:test-model-small');
		await expect(page.getByLabel('Chat model')).toHaveValue('groq:test-model-small');
		await page.getByLabel('A model for each').click();
		await expect(page.getByLabel('A model for each')).toBeChecked();
		await page.getByLabel(/^Titles/).selectOption('groq:test-model-small');
		await expect(page.getByLabel(/^Summaries/)).toHaveValue('');

		expect(admin.sent).toEqual([
			{ key: 'PUT settings/', body: { chat_model: 'groq:test-model-small' } },
			{ key: 'PUT settings/', body: { background_mode: 'per_job' } },
			{ key: 'PUT settings/', body: { title_model: 'groq:test-model-small' } },
		]);
		await page.getByLabel(/^Memory/).scrollIntoViewIfNeeded();
		await evidence(page, 'settings-models-per-job--admin');
	});

	test('an admin turns memory on with the chat provider\'s key', async ({ page }) => {
		await mockApi(page);
		const admin = await mockModelAdmin(page);
		await page.goto('/settings/models');

		await expect(page.getByText('Memory is off. Everything else works without it.')).toBeVisible();
		await page.getByLabel('Embedding provider').selectOption('google_genai');
		await expect(page.getByLabel('Use the same API key as the chat provider')).toBeChecked();
		await expect(page.getByLabel('Embedding API key')).toHaveCount(0);
		await page.getByRole('button', { name: 'List models' }).click();
		await page.getByRole('button', { name: 'test-embedding', exact: true }).click();
		await page.getByRole('button', { name: 'Save', exact: true }).click();

		await expect(page.getByText('Memory is on, using test-embedding.')).toBeVisible();
		expect(admin.sent.at(-1)).toEqual({
			key: 'PUT embedding/',
			body: { provider: 'google_genai', model: 'test-embedding', same_key: true },
		});
		await page.getByText('Memory is on, using test-embedding.').scrollIntoViewIfNeeded();
		await evidence(page, 'settings-models-memory--admin');
	});

	test('a provider that is not a chat provider needs its own embedding key', async ({ page }) => {
		await mockApi(page);
		const admin = await mockModelAdmin(page);
		await page.goto('/settings/models');

		await page.getByLabel('Embedding provider').selectOption('openai');
		await expect(page.getByLabel('Use the same API key as the chat provider')).toBeDisabled();
		await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeDisabled();
		await page.getByLabel('Embedding API key').fill('an-embedding-key-ending-in-4d4d');
		await page.getByLabel('Embedding model').fill('test-embed-small');
		await page.getByRole('button', { name: 'Save', exact: true }).click();

		await expect(page.getByText('Memory is on, using test-embed-small.')).toBeVisible();
		expect(admin.sent.at(-1)?.body).toEqual({
			provider: 'openai',
			model: 'test-embed-small',
			same_key: false,
			api_key: 'an-embedding-key-ending-in-4d4d',
		});
		// The key is not kept in the form once it is saved.
		await expect(page.getByLabel('Embedding API key')).toHaveValue('');
		await expect(page.getByLabel('Embedding API key')).toHaveAttribute('placeholder', /Saved key …4d4d/);
	});

	test('an embedding model of the wrong size is rejected and the admin is told why', async ({ page }) => {
		await mockApi(page);
		await mockModelAdmin(page);
		await page.goto('/settings/models');

		await page.getByLabel('Embedding provider').selectOption('openai');
		await page.getByLabel('Embedding API key').fill('an-embedding-key-ending-in-4d4d');
		await page.getByLabel('Embedding model').fill('test-embed-fixed');
		await page.getByRole('button', { name: 'Save', exact: true }).click();

		await expect(page.getByRole('alert')).toHaveText(
			'This model produces vectors of 1024 numbers. Memory needs 1536, so choose a model that produces that size or can be asked for it.',
		);
		await expect(page.getByText('Memory is off. Everything else works without it.')).toBeVisible();
		await page.getByRole('alert').scrollIntoViewIfNeeded();
		await evidence(page, 'settings-models-memory-wrong-size--admin');
	});

	test('while memories exist another embedding model is refused, and memory can be turned off', async ({
		page,
	}) => {
		await mockApi(page);
		const admin = await mockModelAdmin(page, { memoriesExist: true });
		await page.goto('/settings/models');

		await expect(page.getByText('the model cannot be changed while memories exist')).toBeVisible();
		await page.getByLabel('Embedding provider').selectOption('openai');
		await page.getByLabel('Embedding API key').fill('an-embedding-key-ending-in-4d4d');
		await page.getByLabel('Embedding model').fill('test-embed-small');
		await page.getByRole('button', { name: 'Save', exact: true }).click();
		await expect(page.getByRole('alert')).toContainText('not supported yet');
		await page.getByRole('alert').scrollIntoViewIfNeeded();
		await evidence(page, 'settings-models-memory-locked--admin');

		await page.getByLabel('Embedding provider').selectOption('');
		await page.getByRole('button', { name: 'Turn memory off' }).click();
		await expect(page.getByText('Memory is off. Everything else works without it.')).toBeVisible();
		expect(admin.sent.at(-1)).toEqual({ key: 'PUT embedding/', body: { provider: '' } });
	});

	test('with memory off the Memory page says so and nothing can be added', async ({ page }) => {
		await mockApi(page);
		await page.route('**/api/memories/', (route) =>
			route.fulfill({
				status: 200,
				contentType: 'application/json',
				body: JSON.stringify({
					memories: [{ id: 'm1', content: 'Prefers PostgreSQL', category: 'general', source: 'user' }],
					enabled: false,
				}),
			}),
		);
		await page.goto('/settings/memory');

		await expect(page.getByRole('status')).toContainText('Memory is off');
		await expect(page.getByRole('status')).toContainText('An admin can turn it on');
		await expect(page.getByPlaceholder('Add something you want the assistant to remember…')).toBeDisabled();
		await expect(page.getByText('Prefers PostgreSQL')).toBeVisible();
		await evidence(page, 'settings-memory-off--user');
	});

	test('someone who is not an admin has no Models page and no link to it', async ({ page }) => {
		await mockApi(page);
		const admin = await mockModelAdmin(page, { isAdmin: false });
		const adminCalls: string[] = [];
		page.on('request', (r) => {
			if (r.url().includes('/api/admin/')) adminCalls.push(r.url());
		});
		await page.goto('/settings/models');

		await expect(page.getByText('Only an admin can set up model providers.')).toBeVisible();
		await expect(page.getByRole('link', { name: 'Models' })).toHaveCount(0);
		await expect(page.getByRole('link', { name: 'Memory' })).toBeVisible();
		expect(adminCalls).toEqual([]);
		expect(admin.sent).toEqual([]);
		await evidence(page, 'settings-models--user');
	});

	test('with no model set up an admin is sent to the Models page', async ({ page }) => {
		await mockApi(page);
		await mockModelAdmin(page, { start: 'empty' });
		await page.goto('/');

		await page.getByRole('link', { name: 'Set one up in Settings, under Models.' }).click();

		await expect(page).toHaveURL(/\/settings\/models$/);
		await expect(page.getByText('No provider has been added yet.')).toBeVisible();
		await expect(page.getByText('Enable at least one model above first.')).toBeVisible();
		await evidence(page, 'model-none-set-up--admin');
	});

	const askSqlAgent = async (page: Page) => {
		await page.goto('/');
		await page.getByText('Select database').click();
		await page.getByText('Netflix (sample)').first().click();
		await page.locator('textarea').first().fill('How many titles are movies vs TV shows?');
		const answered = page.waitForResponse((r) => r.url().endsWith('/api/sql-agent/'));
		await page.keyboard.press('Enter');
		await answered;
	};

	test('a finished answer plays the notification sound once', async ({ page }) => {
		await mockApi(page);
		const sounds = await countSounds(page);
		await askSqlAgent(page);

		await expect(page.getByText(/6,131/).last()).toBeVisible();
		await expect.poll(sounds).toBe(1);
	});

	test('no sound plays when the setting is off', async ({ page }) => {
		await mockApi(page);
		const sounds = await countSounds(page);

		await page.goto('/settings/account');
		const toggle = page.locator('#sound-notification');
		await expect(toggle).toBeChecked();
		await toggle.click();
		await expect(toggle).not.toBeChecked();

		await askSqlAgent(page);
		await expect(page.getByText(/6,131/).last()).toBeVisible();
		expect(await sounds()).toBe(0);
	});

	test('no sound plays when the run fails', async ({ page }) => {
		await mockApi(page);
		await failSqlAgent(page);
		const sounds = await countSounds(page);
		await askSqlAgent(page);

		await expect(page.getByText('The model is unavailable.')).toBeVisible();
		expect(await sounds()).toBe(0);
	});

	test('an existing chat reloads from history', async ({ page }) => {
		const unhandled = await mockApi(page);
		await page.goto(`/${ids.threadId}`);

		await expect(page.getByText('How many titles are movies vs TV shows? Show a chart.')).toBeVisible();
		await expect(page.getByText('get_table_schema').first()).toBeVisible();
		await expect(page.getByText(/6,131/).last()).toBeVisible();
		await expect(page.getByText('Movies vs TV Shows Count')).toBeVisible();
		await evidence(page, 'chat-history--user');
		expect(unhandled).toEqual([]);
	});

	test('connections lists the sample database', async ({ page }) => {
		const unhandled = await mockApi(page);
		await page.goto('/connections');

		await expect(page.getByRole('heading', { name: 'Database connections' })).toBeVisible();
		await expect(page.getByText('Netflix (sample)')).toBeVisible();
		await evidence(page, 'connections--user');
		expect(unhandled).toEqual([]);
	});

	test('a database password is shown masked, in the list and in the edit dialog', async ({ page }) => {
		const unhandled = await mockApi(page);
		await page.goto('/connections');

		const masked = 'postgresql://analyst:***@db.example.com:5432/warehouse';
		await expect(page.getByText(masked)).toBeVisible();

		const row = page.locator('div.border', { hasText: 'Warehouse' }).first();
		await row.getByTitle('Edit').click();
		await expect(page.getByLabel('DSN')).toHaveValue(masked);
		await expect(page.getByText('The password is hidden.')).toBeVisible();
		await evidence(page, 'connection-edit-dialog--user');
		expect(unhandled).toEqual([]);
	});

	test('the connection dialog advises a read-only user for database servers only', async ({ page }) => {
		const unhandled = await mockApi(page);
		await page.goto('/connections');
		const advice = page.getByText('connect with a database user that has read-only permission');

		await page.getByRole('button', { name: 'New connection' }).first().click();
		await expect(page.getByLabel('DSN')).toBeVisible();
		await expect(advice).toBeVisible();
		await evidence(page, 'connection-add-dialog--user');

		await page.getByLabel('DSN').fill('sqlite:///data/shop.db');
		await expect(advice).toBeHidden();

		await page.getByText('CSV file').click();
		await expect(page.getByLabel('DSN')).toBeHidden();
		await expect(advice).toBeHidden();
		await evidence(page, 'connection-add-dialog-file--user');
		await page.keyboard.press('Escape');

		const server = page.locator('div.border', { hasText: 'Warehouse' }).first();
		await server.getByTitle('Edit').click();
		await expect(advice).toBeVisible();
		await page.keyboard.press('Escape');

		const file = page.locator('div.border', { hasText: 'Netflix (sample)' }).first();
		await file.getByTitle('Edit').click();
		await expect(page.getByLabel('DSN')).toHaveValue(/^sqlite/);
		await expect(advice).toBeHidden();
		expect(unhandled).toEqual([]);
	});

	test('a schema project shows its tables and diagram', async ({ page }) => {
		const unhandled = await mockApi(page);
		await page.goto(`/schema/${ids.schemaSlug}`);

		// Tables tab is the default view.
		await expect(page.getByText('members').first()).toBeVisible();
		await evidence(page, 'schema-project--user');

		await page.getByRole('button', { name: 'ER Diagram' }).click();
		await expect(page.locator('.react-flow__node').first()).toBeVisible();
		await evidence(page, 'schema-diagram--user');
		expect(unhandled).toEqual([]);
	});

	test('the profile can be edited from account settings', async ({ page }) => {
		const unhandled = await mockApi(page);
		await page.goto('/settings/account');
		await page.getByRole('button', { name: 'Edit' }).click();

		const dialog = page.getByRole('dialog');
		await expect(dialog.getByText('Edit Profile')).toBeVisible();
		await expect(dialog.locator('#edit-profile-firstname')).toHaveValue(testUser.first_name);
		await expect(dialog.getByText('Role')).toHaveCount(0);
		await evidence(page, 'edit-profile-dialog--user');

		await dialog.locator('#edit-profile-lastname').fill('Tester');
		const saved = page.waitForRequest((r) => r.url().endsWith('/api/update-profile/'));
		await dialog.getByRole('button', { name: 'Save changes' }).click();

		expect((await saved).postDataJSON()).toEqual({ first_name: testUser.first_name, last_name: 'Tester' });
		await expect(dialog).toBeHidden();
		expect(unhandled).toEqual([]);
	});

	test('settings search finds a setting and opens its page', async ({ page }) => {
		const unhandled = await mockApi(page);
		await page.goto('/settings/usage');
		const search = page.getByPlaceholder('Search settings...');

		await expect(search).toBeVisible();
		await page.keyboard.press('/');
		await expect(search).toBeFocused();

		await search.fill('dark mode');
		await expect(page.getByRole('link', { name: /Theme/ })).toBeVisible();
		await evidence(page, 'settings-search-results--user');

		await search.fill('zzzz');
		await expect(page.getByText('No results found')).toBeVisible();
		await evidence(page, 'settings-search-empty--user');

		await search.fill('sound');
		await page.keyboard.press('Enter');
		await expect(page).toHaveURL(/\/settings\/account/);
		await expect(search).toHaveValue('');
		await expect(page.getByText('Sound notification')).toBeVisible();
		expect(unhandled).toEqual([]);
	});

	test('settings pages render', async ({ page }) => {
		const unhandled = await mockApi(page);

		await page.goto('/settings/account');
		await expect(page.getByText(testUser.email).first()).toBeVisible();
		await evidence(page, 'settings-account--user');

		await page.goto('/settings/memory');
		await expect(page).toHaveURL(/\/settings\/memory/);
		await expect(page.locator('main, body').first()).toContainText(/memor/i);
		await evidence(page, 'settings-memory--user');

		await page.goto('/settings/usage');
		await expect(page.locator('main, body').first()).toContainText(/4,719|4719/);
		await evidence(page, 'settings-usage--user');
		expect(unhandled).toEqual([]);
	});
});

test('every evidence screenshot name is taken exactly once', () => {
	const source = readFileSync(new URL(import.meta.url), 'utf8');
	for (const shot of SHOTS) {
		const uses = source.split(`evidence(page, '${shot}')`).length - 1;
		expect(uses, shot).toBe(1);
	}
});

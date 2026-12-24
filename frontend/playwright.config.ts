import { defineConfig, devices } from '@playwright/test';

// Browser smoke tests. Every /api call is answered by fixtures (see
// e2e/mock-api.ts), so the suite needs no backend, database or API keys.
export default defineConfig({
	testDir: './e2e',
	fullyParallel: true,
	forbidOnly: !!process.env.CI,
	retries: process.env.CI ? 1 : 0,
	reporter: process.env.CI ? 'github' : 'list',
	use: {
		baseURL: 'http://localhost:3000',
		trace: 'off',
		...devices['Desktop Chrome'],
		viewport: { width: 1280, height: 800 },
		deviceScaleFactor: 2,
	},
	webServer: {
		command: 'npm run dev',
		url: 'http://localhost:3000',
		reuseExistingServer: !process.env.CI,
		timeout: 60_000,
	},
});

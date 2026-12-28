import path from 'node:path';

import type { Page } from '@playwright/test';

/**
 * Save a screenshot as `<screen>--<role>.png` when EVIDENCE_DIR is set, and do
 * nothing otherwise. The same name twice would let one check overwrite
 * another's picture, so every (screen, role) pair is claimed in SHOTS below
 * and a pair that is not listed there is rejected.
 */
export const SHOTS = [
	'signup--anonymous',
	'verify-email-sent--anonymous',
	'verify-email--anonymous',
	'login--anonymous',
	'home--user',
	'home-schema-agent--user',
	'chat-answer--user',
	'chat-history--user',
	'connections--user',
	'connection-edit-dialog--user',
	'connection-add-dialog--user',
	'model-picker--user',
	'model-none-set-up--user',
	'connection-add-dialog-file--user',
	'schema-project--user',
	'schema-diagram--user',
	'settings-account--user',
	'edit-profile-dialog--user',
	'settings-search-results--user',
	'settings-search-empty--user',
	'forgot-password--anonymous',
	'reset-password--anonymous',
	'settings-memory--user',
	'settings-usage--user',
	'settings-models--admin',
	'settings-models-add-provider--admin',
	'settings-models-rejected-key--admin',
	'settings-models-per-job--admin',
	'settings-models--user',
	'model-none-set-up--admin',
	'settings-models-memory--admin',
	'settings-models-memory-wrong-size--admin',
	'settings-models-memory-locked--admin',
	'settings-memory-off--user',
] as const;

export type Shot = (typeof SHOTS)[number];

export async function evidence(page: Page, shot: Shot): Promise<void> {
	const dir = process.env.EVIDENCE_DIR;
	if (!dir) {
		return;
	}
	await page.screenshot({ path: path.resolve(dir, `${shot}.png`), animations: 'disabled' });
}

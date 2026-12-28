export interface SettingsSearchEntry {
	page: string;
	pageLabel: string;
	section?: string;
	title: string;
	description?: string;
	keywords?: string[];
	/** Found by admins only. */
	adminOnly?: boolean;
}

export const settingsSearchIndex: SettingsSearchEntry[] = [
	// ── Account ──────────────────────────────────────────────
	{
		page: '/settings/account',
		pageLabel: 'Account',
		title: 'Profile',
		description: 'Manage your name, email, and sign out.',
		keywords: ['name', 'email', 'sign out', 'logout', 'avatar'],
	},
	{
		page: '/settings/account',
		pageLabel: 'Account',
		section: 'General Settings',
		title: 'Sound notification',
		description: 'Play a sound when the agent finishes responding.',
		keywords: ['audio', 'alert', 'notification sound'],
	},
	{
		page: '/settings/account',
		pageLabel: 'Account',
		section: 'General Settings',
		title: 'Theme',
		description: 'Choose how Queryn looks.',
		keywords: ['dark mode', 'light mode', 'appearance', 'color scheme'],
	},
	{
		page: '/settings/account',
		pageLabel: 'Account',
		section: 'Security',
		title: 'Password',
		description: 'Change the password used to sign in to your account.',
		keywords: ['change password', 'security', 'credentials'],
	},
	{
		page: '/settings/account',
		pageLabel: 'Account',
		title: 'Danger Zone',
		description: 'Permanently delete all your non-starred conversations and schema projects.',
		keywords: ['delete all', 'remove', 'clear history'],
	},

	// ── Usage & Costs ────────────────────────────────────────
	{
		page: '/settings/usage',
		pageLabel: 'Usage & Costs',
		title: 'Tokens',
		description: 'Tokens used across all chats.',
		keywords: ['token usage', 'input tokens', 'output tokens'],
	},

	// ── Memory (user-level) ──────────────────────────────────
	{
		page: '/settings/memory',
		pageLabel: 'Memory',
		title: 'Memory',
		description: 'What the assistant remembers about you across conversations — add, edit, or remove anything.',
		keywords: [
			'remember',
			'learn',
			'personalization',
			'preferences',
			'remembered facts',
			'long-term memory',
		],
	},
	// ── Models (admins) ──────────────────────────────────────
	{
		page: '/settings/models',
		pageLabel: 'Models',
		title: 'Model providers',
		description: 'Add a provider with its API key and choose which models people can use.',
		keywords: ['api key', 'provider', 'llm', 'openai', 'anthropic', 'groq', 'google', 'mistral'],
		adminOnly: true,
	},
	{
		page: '/settings/models',
		pageLabel: 'Models',
		section: 'Default models',
		title: 'Default models',
		description: 'The chat model a new chat starts on, and the model for titles, summaries and memory.',
		keywords: ['default', 'background', 'title', 'summary', 'memory'],
		adminOnly: true,
	},
];

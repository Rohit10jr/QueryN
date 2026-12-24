export interface PosthogConfig {
	key: string;
	host: string;
}

/**
 * Read the PostHog configuration from environment variables.
 * There are no defaults: analytics stays off unless both POSTHOG_KEY and
 * POSTHOG_HOST are set, so events can never go to an account that isn't ours.
 */
export const getPosthogConfig = (env: Record<string, unknown>): PosthogConfig | null => {
	const key = env.POSTHOG_KEY;
	const host = env.POSTHOG_HOST;
	if (typeof key !== 'string' || !key || typeof host !== 'string' || !host) {
		return null;
	}
	return { key, host };
};

// State of PostHog analytics in this project: kept, but switched off.
// Nothing is sent anywhere. The provider in `contexts/posthog.provider.tsx`
// has no source for a key and host yet, so it runs without a client.
// To use PostHog analytics: supply POSTHOG_KEY and POSTHOG_HOST, read them
// with `getPosthogConfig` below, and pass the result to that provider.
// Whether to keep PostHog at all has not been decided.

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

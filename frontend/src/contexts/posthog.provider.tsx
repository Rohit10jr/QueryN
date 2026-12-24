import { PostHogProvider as PostHogProviderOriginal, usePostHog as usePostHogOriginal } from 'posthog-js/react';
import { createContext, useContext, useEffect } from 'react';
import type { PostHog } from 'posthog-js';
import type { ReactNode } from 'react';

interface PostHogConfig {
	isEnabled: boolean;
	key: string;
	host: string;
}

// Analytics is off: there is no source for the PostHog key and host yet.
// Give this a real value (for example from build-time env vars) to turn
// tracking on; everything below already handles the enabled case.
const POSTHOG_CONFIG: PostHogConfig | null = null as PostHogConfig | null;

/**
 * Context to track whether PostHog is configured.
 * This allows usePostHog to safely return `undefined` when outside PostHogProvider.
 */
const PostHogEnabledContext = createContext<boolean>(false);

/**
 * Provides a PostHog client if configured via environment variables.
 */
export function PostHogProvider({ children }: { children: ReactNode }) {
	const posthogConfig = POSTHOG_CONFIG;

	useEffect(() => {
		if (!posthogConfig?.isEnabled) {
			console.log('[Tracking] - Disabled');
		}
	}, [posthogConfig]);

	if (!posthogConfig?.isEnabled) {
		return <PostHogEnabledContext.Provider value={false}>{children}</PostHogEnabledContext.Provider>;
	}

	return (
		<PostHogEnabledContext.Provider value={true}>
			<PostHogProviderOriginal
				apiKey={posthogConfig.key}
				options={{
					api_host: posthogConfig.host,
					defaults: '2025-05-24',
					debug: import.meta.env.MODE === 'development',
					autocapture: false,
					capture_pageview: true,
					capture_heatmaps: false,
					capture_performance: false,
					capture_dead_clicks: false,
					capture_exceptions: false,
					disable_scroll_properties: true,
					disable_session_recording: true,
				}}
			>
				{children}
			</PostHogProviderOriginal>
		</PostHogEnabledContext.Provider>
	);
}

/**
 * Safe hook to get the PostHog client.
 * Use this instead of importing usePostHog from 'posthog-js/react' directly.
 */
export function usePostHog(): PostHog | undefined {
	const isEnabled = useContext(PostHogEnabledContext);
	const posthog = usePostHogOriginal();

	if (!isEnabled) {
		return undefined;
	}

	return posthog;
}

import { createLocalStorage } from '@/lib/local-storage';

export const soundNotificationStorage = createLocalStorage<boolean>('sound-notification-enabled', true);

/** Two short rising tones, synthesised so no audio file has to be shipped. */
const playNotificationSound = () => {
	const ctx = new AudioContext();
	const now = ctx.currentTime;

	const playTone = (frequency: number, startTime: number, duration: number) => {
		const oscillator = ctx.createOscillator();
		const gain = ctx.createGain();

		oscillator.connect(gain);
		gain.connect(ctx.destination);

		oscillator.type = 'sine';
		oscillator.frequency.value = frequency;

		gain.gain.setValueAtTime(0, startTime);
		gain.gain.linearRampToValueAtTime(0.15, startTime + 0.02);
		gain.gain.exponentialRampToValueAtTime(0.001, startTime + duration);

		oscillator.start(startTime);
		oscillator.stop(startTime + duration);
	};

	playTone(587, now, 0.15);
	playTone(880, now + 0.1, 0.2);

	setTimeout(() => ctx.close(), 500);
};

/**
 * Decides whether one agent run should end with the notification sound.
 *
 * It lives outside React on purpose: a new chat starts streaming on the home
 * page and navigates to the chat page mid-answer, so no single component is
 * mounted for the whole run. The stream hooks call `observe` for every event
 * and `finish` once the stream closes normally.
 *
 * The sound means "your answer is ready", so it is skipped when the run
 * reported an error or was cancelled. A stream the user stops throws instead
 * of closing normally, so `finish` is never reached for it.
 */
export const createStreamEndNotifier = () => {
	let failed = false;
	return {
		observe(event: { type: string }) {
			if (event.type === 'error' || event.type === 'cancelled') {
				failed = true;
			}
		},
		finish() {
			if (failed || !soundNotificationStorage.get()) {
				return;
			}
			try {
				playNotificationSound();
			} catch {
				// Audio is unavailable or blocked by the browser: the answer still shows.
			}
		},
	};
};

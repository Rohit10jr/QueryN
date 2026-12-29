/**
 * The QueryN mark: the rounded diamond with a rounded hole, copied from the
 * app's logo (frontend/src/components/icons/queryn-logo-plain.svg).
 */
export function LogoMark({ size = 24 }: { size?: number }) {
	return (
		<svg width={size} height={size} viewBox="0 0 64 64" fill="none" aria-hidden="true">
			<defs>
				<linearGradient id="qn-mark" x1="10" y1="6" x2="54" y2="58" gradientUnits="userSpaceOnUse">
					<stop stopColor="#4F46E5" />
					<stop offset="0.55" stopColor="#3B82F6" />
					<stop offset="1" stopColor="#06B6D4" />
				</linearGradient>
				<mask id="qn-mark-hole">
					<rect width="64" height="64" fill="white" />
					<rect x="22.5" y="22.5" width="19" height="19" rx="5" transform="rotate(45 32 32)" fill="black" />
				</mask>
			</defs>
			<rect
				x="9.5"
				y="9.5"
				width="45"
				height="45"
				rx="13"
				transform="rotate(45 32 32)"
				fill="url(#qn-mark)"
				mask="url(#qn-mark-hole)"
			/>
		</svg>
	);
}

/** The mark and the name, with the N in the logo's colours as in the app's full logo. */
export function Wordmark({ size = 26 }: { size?: number }) {
	return (
		<span className="flex items-center gap-2 text-xl font-semibold tracking-tight">
			<LogoMark size={size} />
			<span>
				Query<span className="logo-n">N</span>
			</span>
		</span>
	);
}

export function GithubIcon({ size = 16 }: { size?: number }) {
	return (
		<svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
			<path d="M12 .5a11.5 11.5 0 0 0-3.64 22.41c.58.1.79-.25.79-.56v-2c-3.2.7-3.88-1.36-3.88-1.36-.52-1.33-1.28-1.69-1.28-1.69-1.05-.71.08-.7.08-.7 1.16.08 1.77 1.19 1.77 1.19 1.03 1.77 2.7 1.26 3.36.96.1-.75.4-1.26.73-1.55-2.55-.29-5.24-1.28-5.24-5.68 0-1.26.45-2.28 1.19-3.09-.12-.29-.52-1.46.11-3.05 0 0 .97-.31 3.18 1.18a11 11 0 0 1 5.78 0c2.2-1.49 3.17-1.18 3.17-1.18.63 1.59.23 2.76.11 3.05.74.81 1.19 1.83 1.19 3.09 0 4.41-2.69 5.38-5.25 5.67.41.36.78 1.06.78 2.14v3.17c0 .31.21.67.8.56A11.5 11.5 0 0 0 12 .5Z" />
		</svg>
	);
}

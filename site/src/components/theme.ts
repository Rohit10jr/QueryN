import { useEffect, useState } from 'react';

const KEY = 'queryn-site-theme';

/**
 * Light or dark. The device's setting decides until the visitor uses the
 * switch; after that their choice is kept. The first paint is set by the
 * script in index.html and login.html, which reads the same key.
 */
export function useTheme() {
	const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'));

	useEffect(() => {
		document.documentElement.classList.toggle('dark', dark);
	}, [dark]);

	// Follow a change of the device's setting, unless the visitor has chosen.
	useEffect(() => {
		const device = matchMedia('(prefers-color-scheme: dark)');
		const follow = () => {
			if (!saved()) setDark(device.matches);
		};
		device.addEventListener('change', follow);
		return () => device.removeEventListener('change', follow);
	}, []);

	function toggle() {
		const next = !dark;
		try {
			localStorage.setItem(KEY, next ? 'dark' : 'light');
		} catch {
			// Private browsing: the choice lasts for this visit only.
		}
		setDark(next);
	}

	return { dark, toggle };
}

function saved(): string | null {
	try {
		return localStorage.getItem(KEY);
	} catch {
		return null;
	}
}

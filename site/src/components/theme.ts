import { useEffect, useState } from 'react';

const KEY = 'queryn-site-theme';

/** Light or dark, kept for the next visit. The first paint is set in index.html. */
export function useTheme() {
	const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'));

	useEffect(() => {
		document.documentElement.classList.toggle('dark', dark);
	}, [dark]);

	function toggle() {
		setDark((was) => {
			try {
				localStorage.setItem(KEY, was ? 'light' : 'dark');
			} catch {
				// Private browsing: the choice lasts for this visit only.
			}
			return !was;
		});
	}

	return { dark, toggle };
}

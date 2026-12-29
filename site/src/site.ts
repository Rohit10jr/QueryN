export const GITHUB_URL = 'https://github.com/Rohit10jr/QueryN';
export const README_URL = `${GITHUB_URL}#quick-start`;
export const BACKEND_README_URL = `${GITHUB_URL}/blob/main/backend/README.md`;
export const LICENSE_URL = `${GITHUB_URL}/blob/main/LICENSE`;
export const ISSUES_URL = `${GITHUB_URL}/issues`;

/** For links that leave the site: they open in a new tab. */
export const NEW_TAB = { target: '_blank', rel: 'noreferrer' } as const;

/** The page that says sign-in is off on this site. */
export const SIGN_IN_URL = '/login.html';

export const NAV_LINKS = [
	{ label: 'How it works', href: '/#how' },
	{ label: 'SQL agent', href: '/#sql' },
	{ label: 'Schema agent', href: '/#schema' },
	{ label: 'FAQ', href: '/#faq' },
];

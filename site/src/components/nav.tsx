import { Menu, Moon, Sun, X } from 'lucide-react';
import { useEffect, useState } from 'react';

import { GITHUB_URL, NAV_LINKS, NEW_TAB, SIGN_IN_URL } from '../site';
import { GithubIcon, Wordmark } from './logo';
import { useTheme } from './theme';
import { ButtonLink } from './ui';

/** Every section of the page, in order. Some have a header link, some do not. */
const SECTIONS = ['how', 'sql', 'schema', 'both', 'security', 'faq'];

/**
 * The id of the section being read: the last one whose top has passed a line
 * a third of the way down the screen. Empty above the first section.
 */
function useCurrentSection() {
	const [current, setCurrent] = useState('');

	useEffect(() => {
		let queued = false;
		const update = () => {
			queued = false;
			const line = window.innerHeight / 3;
			let found = '';
			for (const id of SECTIONS) {
				const top = document.getElementById(id)?.getBoundingClientRect().top;
				if (top !== undefined && top <= line) found = id;
			}
			setCurrent(found);
		};
		const onScroll = () => {
			if (queued) return;
			queued = true;
			requestAnimationFrame(update);
		};
		update();
		window.addEventListener('scroll', onScroll, { passive: true });
		window.addEventListener('resize', onScroll);
		return () => {
			window.removeEventListener('scroll', onScroll);
			window.removeEventListener('resize', onScroll);
		};
	}, []);

	return current;
}

/** True once the page has moved off the very top. */
function useScrolled() {
	const [scrolled, setScrolled] = useState(false);

	useEffect(() => {
		const update = () => setScrolled(window.scrollY > 4);
		update();
		window.addEventListener('scroll', update, { passive: true });
		return () => window.removeEventListener('scroll', update);
	}, []);

	return scrolled;
}

export function Nav() {
	const [open, setOpen] = useState(false);
	const { dark, toggle } = useTheme();
	const current = useCurrentSection();
	// The line under the header separates it from the page passing beneath, so
	// it is only drawn once there is something beneath. The open menu needs it too.
	const scrolled = useScrolled();
	const isCurrent = (href: string) => href.split('#')[1] === current;

	return (
		<header
			className={`sticky top-0 z-40 border-b bg-background/85 backdrop-blur transition-colors duration-200 ${
				scrolled || open ? 'border-border' : 'border-transparent'
			}`}
		>
			{/* Three columns, so the links sit in the middle whatever the sides hold. */}
			<div className="wrap grid h-18 grid-cols-[1fr_auto_1fr] items-center gap-6">
				<a href="/" className="justify-self-start" aria-label="QueryN home">
					<Wordmark />
				</a>

				<nav aria-label="Sections" className="hidden items-center gap-7 md:flex">
					{NAV_LINKS.map((link) => (
						<a
							key={link.href}
							href={link.href}
							aria-current={isCurrent(link.href) ? 'location' : undefined}
							className={`text-sm transition hover:text-foreground ${
								isCurrent(link.href) ? 'font-medium text-foreground' : 'text-muted-foreground'
							}`}
						>
							{link.label}
						</a>
					))}
				</nav>

				<div className="col-start-3 flex items-center gap-4 justify-self-end">
					{/* Quiet on purpose: an icon the size of the text beside it, no border. */}
					<button
						type="button"
						onClick={toggle}
						aria-label={dark ? 'Use the light theme' : 'Use the dark theme'}
						title={dark ? 'Light theme' : 'Dark theme'}
						className="inline-flex size-8 cursor-pointer items-center justify-center rounded-md text-muted-foreground transition hover:bg-muted hover:text-foreground"
					>
						{dark ? <Sun size={16} /> : <Moon size={16} />}
					</button>
					<a
						href={GITHUB_URL}
						{...NEW_TAB}
						className="hidden items-center gap-2 text-sm font-medium text-muted-foreground transition hover:text-foreground sm:flex"
					>
						<GithubIcon /> GitHub
					</a>
					<div className="hidden sm:block">
						<ButtonLink href={SIGN_IN_URL}>Get started</ButtonLink>
					</div>
					<button
						type="button"
						onClick={() => setOpen((was) => !was)}
						aria-expanded={open}
						aria-controls="mobile-menu"
						aria-label={open ? 'Close the menu' : 'Open the menu'}
						className="inline-flex size-10 items-center justify-center rounded-lg border border-border md:hidden"
					>
						{open ? <X size={20} /> : <Menu size={20} />}
					</button>
				</div>
			</div>

			{open ? (
				<nav id="mobile-menu" aria-label="Sections" className="border-t border-border px-5 py-3 md:hidden">
					{NAV_LINKS.map((link) => (
						<a
							key={link.href}
							href={link.href}
							onClick={() => setOpen(false)}
							aria-current={isCurrent(link.href) ? 'location' : undefined}
							className={`block rounded-md px-2 py-2.5 text-base hover:bg-muted ${isCurrent(link.href) ? 'font-medium' : ''}`}
						>
							{link.label}
						</a>
					))}
					<a
						href={GITHUB_URL}
						{...NEW_TAB}
						className="flex items-center gap-2 rounded-md px-2 py-2.5 text-base hover:bg-muted"
					>
						<GithubIcon /> GitHub
					</a>
					<ButtonLink href={SIGN_IN_URL} size="lg" className="mt-3 w-full">
						Get started
					</ButtonLink>
				</nav>
			) : null}
		</header>
	);
}

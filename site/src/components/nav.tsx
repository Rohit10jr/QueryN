import { Menu, Moon, Sun, X } from 'lucide-react';
import { useState } from 'react';

import { GITHUB_URL, NAV_LINKS } from '../site';
import { GithubIcon, LogoMark } from './logo';
import { useTheme } from './theme';
import { ButtonLink } from './ui';

export function Nav() {
	const [open, setOpen] = useState(false);
	const { dark, toggle } = useTheme();

	return (
		<header className="sticky top-0 z-40 border-b border-border bg-background/85 backdrop-blur">
			<div className="mx-auto flex h-16 w-full max-w-6xl items-center gap-6 px-5">
				<a href="#top" className="flex items-center gap-2.5 text-lg font-semibold tracking-tight">
					<LogoMark size={26} />
					QueryN
				</a>

				<nav aria-label="Sections" className="hidden flex-1 items-center gap-1 md:flex">
					{NAV_LINKS.map((link) => (
						<a
							key={link.href}
							href={link.href}
							className="rounded-md px-3 py-1.5 text-sm text-muted-foreground transition hover:bg-muted hover:text-foreground"
						>
							{link.label}
						</a>
					))}
				</nav>

				<div className="ml-auto flex items-center gap-2">
					<button
						type="button"
						onClick={toggle}
						aria-label={dark ? 'Use the light theme' : 'Use the dark theme'}
						className="inline-flex size-9 items-center justify-center rounded-lg text-muted-foreground transition hover:bg-muted hover:text-foreground"
					>
						{dark ? <Sun size={18} /> : <Moon size={18} />}
					</button>
					{/* Wrapped, because the button's own display would win over "hidden". */}
					<div className="hidden items-center gap-2 sm:flex">
						<ButtonLink href={GITHUB_URL} variant="outline">
							<GithubIcon /> GitHub
						</ButtonLink>
						<ButtonLink href="#run">Run it yourself</ButtonLink>
					</div>
					<button
						type="button"
						onClick={() => setOpen((was) => !was)}
						aria-expanded={open}
						aria-controls="mobile-menu"
						aria-label={open ? 'Close the menu' : 'Open the menu'}
						className="inline-flex size-9 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted md:hidden"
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
							className="block rounded-md px-2 py-2.5 text-[15px] hover:bg-muted"
						>
							{link.label}
						</a>
					))}
					<a href={GITHUB_URL} className="flex items-center gap-2 rounded-md px-2 py-2.5 text-[15px] hover:bg-muted">
						<GithubIcon /> GitHub
					</a>
				</nav>
			) : null}
		</header>
	);
}

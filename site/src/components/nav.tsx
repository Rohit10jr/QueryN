import { Menu, X } from 'lucide-react';
import { useState } from 'react';

import { GITHUB_URL, NAV_LINKS, SIGN_IN_URL } from '../site';
import { GithubIcon, LogoMark } from './logo';
import { ButtonLink } from './ui';

export function Nav() {
	const [open, setOpen] = useState(false);

	return (
		<header className="sticky top-0 z-40 border-b border-border bg-background/85 backdrop-blur">
			{/* Three columns, so the links sit in the middle whatever the sides hold. */}
			<div className="mx-auto grid h-18 w-full max-w-6xl grid-cols-[1fr_auto_1fr] items-center gap-6 px-5">
				<a href="/" className="flex items-center gap-2.5 justify-self-start text-xl font-semibold tracking-tight">
					<LogoMark size={26} />
					QueryN
				</a>

				<nav aria-label="Sections" className="hidden items-center gap-7 md:flex">
					{NAV_LINKS.map((link) => (
						<a key={link.href} href={link.href} className="text-sm text-muted-foreground transition hover:text-foreground">
							{link.label}
						</a>
					))}
				</nav>

				<div className="col-start-3 flex items-center gap-5 justify-self-end">
					<a
						href={GITHUB_URL}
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
							className="block rounded-md px-2 py-2.5 text-base hover:bg-muted"
						>
							{link.label}
						</a>
					))}
					<a href={GITHUB_URL} className="flex items-center gap-2 rounded-md px-2 py-2.5 text-base hover:bg-muted">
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

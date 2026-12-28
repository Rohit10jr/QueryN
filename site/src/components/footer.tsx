import { BACKEND_README_URL, GITHUB_URL, ISSUES_URL, LICENSE_URL, NAV_LINKS, README_URL } from '../site';
import { LogoMark } from './logo';

const PROJECT_LINKS = [
	{ label: 'GitHub', href: GITHUB_URL },
	{ label: 'Quick start', href: README_URL },
	{ label: 'Backend guide', href: BACKEND_README_URL },
	{ label: 'Report a problem', href: ISSUES_URL },
	{ label: 'Apache 2.0 licence', href: LICENSE_URL },
];

function LinkColumn({ title, links }: { title: string; links: { label: string; href: string }[] }) {
	return (
		<div>
			<h3 className="text-sm font-medium">{title}</h3>
			<ul className="mt-3 space-y-2">
				{links.map((link) => (
					<li key={link.href}>
						<a href={link.href} className="text-sm text-muted-foreground hover:text-foreground">
							{link.label}
						</a>
					</li>
				))}
			</ul>
		</div>
	);
}

export function Footer() {
	return (
		<footer className="border-t border-border bg-panel">
			<div className="mx-auto grid w-full max-w-6xl gap-10 px-5 py-12 sm:grid-cols-[1.4fr_1fr_1fr]">
				<div>
					<a href="#top" className="flex items-center gap-2.5 text-lg font-semibold tracking-tight">
						<LogoMark size={24} />
						QueryN
					</a>
					<p className="mt-3 max-w-xs text-sm leading-relaxed text-muted-foreground">
						Ask your database in plain words. Open source, and you run it yourself.
					</p>
				</div>
				<LinkColumn title="On this page" links={NAV_LINKS} />
				<LinkColumn title="Project" links={PROJECT_LINKS} />
			</div>
		</footer>
	);
}

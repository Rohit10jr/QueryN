import { BACKEND_README_URL, GITHUB_URL, ISSUES_URL, LICENSE_URL, NAV_LINKS, NEW_TAB } from '../site';
import { Wordmark } from './logo';

const PROJECT_LINKS = [
	{ label: 'GitHub', href: GITHUB_URL },
	{ label: 'Setup guide', href: BACKEND_README_URL },
	{ label: 'Report a problem', href: ISSUES_URL },
	{ label: 'Apache 2.0 licence', href: LICENSE_URL },
];

function LinkColumn({
	title,
	links,
	newTab = false,
}: {
	title: string;
	links: { label: string; href: string }[];
	newTab?: boolean;
}) {
	return (
		<div>
			<h3 className="text-sm font-medium">{title}</h3>
			<ul className="mt-3 space-y-2">
				{links.map((link) => (
					<li key={link.href}>
						<a
							href={link.href}
							{...(newTab ? NEW_TAB : {})}
							className="text-sm text-muted-foreground hover:text-foreground"
						>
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
			<div className="wrap grid gap-10 py-12 sm:grid-cols-[1.4fr_1fr_1fr]">
				<div>
					<a href="/" className="inline-block" aria-label="QueryN home">
						<Wordmark size={24} />
					</a>
					<p className="mt-3 max-w-xs text-sm text-muted-foreground">
						Ask your database in plain words. Open source, and you run it yourself.
					</p>
				</div>
				<LinkColumn title="On this page" links={NAV_LINKS} />
				<LinkColumn title="Project" links={PROJECT_LINKS} newTab />
			</div>
		</footer>
	);
}

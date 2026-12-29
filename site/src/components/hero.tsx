import { ArrowRight, Database, Wrench } from 'lucide-react';
import type { ReactNode } from 'react';

/** The frame the product pictures sit in: a plain app window. */
export function AppWindow({ children }: { children: ReactNode }) {
	return (
		<div className="overflow-hidden rounded-2xl border border-border bg-panel text-left shadow-xl shadow-black/5">
			<div className="flex items-center gap-1.5 border-b border-border bg-card px-4 py-2.5">
				<span className="size-2.5 rounded-full bg-muted" />
				<span className="size-2.5 rounded-full bg-muted" />
				<span className="size-2.5 rounded-full bg-muted" />
				<span className="ml-3 text-xs text-muted-foreground">QueryN</span>
				<span className="ml-auto rounded-md border border-border px-1.5 py-0.5 text-xs text-muted-foreground">
					Example
				</span>
			</div>
			{children}
		</div>
	);
}

const AGENTS = [
	{
		href: '#sql',
		icon: <Database size={20} />,
		label: 'SQL agent',
		title: 'Ask your data',
		line: 'Ask about a database or a spreadsheet. Get the SQL, the rows, and a chart.',
		link: 'See the SQL agent',
	},
	{
		href: '#schema',
		icon: <Wrench size={20} />,
		label: 'Schema agent',
		title: 'Design a schema',
		line: 'Describe the database you need. Get the tables, the diagram, and the SQL to create it.',
		link: 'See the Schema agent',
	},
];

export function Hero() {
	return (
		<section className="wrap relative pt-20 pb-6 sm:pt-28">
			<div aria-hidden className="hero-dots" />
			<div className="mx-auto max-w-3xl text-center">
				<h1 className="heading-1">
					Talk to your database.
					<br />
					Design your next one.
				</h1>
				<p className="mx-auto mt-8 max-w-xl text-base text-muted-foreground">
					Ask questions about your data in plain words, or describe a new database and get the tables and the
					SQL. Open source. Self-hosted. Your own model keys.
				</p>
			</div>

			<div className="mx-auto mt-12 grid max-w-3xl gap-5 sm:grid-cols-2">
				{AGENTS.map((agent) => (
					<a
						key={agent.href}
						href={agent.href}
						className="group flex flex-col rounded-2xl border border-border bg-card p-6 transition duration-200 hover:-translate-y-0.5 hover:border-ring hover:shadow-lg hover:shadow-black/5 motion-reduce:hover:translate-y-0"
					>
						<span className="flex items-center gap-3">
							<span className="inline-flex size-10 items-center justify-center rounded-xl bg-muted">{agent.icon}</span>
							<span className="text-sm font-medium text-muted-foreground">{agent.label}</span>
						</span>
						<span className="heading-6 mt-5 block">{agent.title}</span>
						<span className="mt-2 block text-sm text-muted-foreground">{agent.line}</span>
						<span className="mt-6 inline-flex items-center gap-1.5 text-sm font-medium">
							{agent.link}
							<ArrowRight size={15} className="transition group-hover:translate-x-0.5" />
						</span>
					</a>
				))}
			</div>
		</section>
	);
}

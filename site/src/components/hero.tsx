import { ArrowDown, ArrowRight } from 'lucide-react';
import { useState } from 'react';

import { GITHUB_URL } from '../site';
import { SchemaAgentDemo, SqlAgentDemo } from './demo';
import { GithubIcon } from './logo';
import { ButtonLink } from './ui';

const DEMOS = [
	{ id: 'sql', label: 'SQL agent', hint: 'Ask about data you have' },
	{ id: 'schema', label: 'Schema agent', hint: 'Design a new database' },
] as const;

type DemoId = (typeof DEMOS)[number]['id'];

export function Hero() {
	const [demo, setDemo] = useState<DemoId>('sql');

	return (
		<section className="mx-auto w-full max-w-6xl px-5 pt-16 pb-10 sm:pt-24">
			<div className="mx-auto max-w-3xl text-center">
				<h1 className="text-4xl font-medium tracking-tight sm:text-6xl sm:leading-[1.05]">
					Ask your database in plain words.
				</h1>
				<p className="mx-auto mt-6 max-w-xl text-lg leading-relaxed text-muted-foreground">
					QueryN writes the SQL, runs it and shows you the rows and a chart. Open source, and it runs on your
					own machine with your own model keys.
				</p>
				<div className="mt-8 flex flex-wrap items-center justify-center gap-3">
					<ButtonLink href="#run" size="lg">
						Run it yourself <ArrowRight size={16} />
					</ButtonLink>
					<ButtonLink href={GITHUB_URL} variant="outline" size="lg">
						<GithubIcon /> View on GitHub
					</ButtonLink>
				</div>
				<a
					href="#how"
					className="mt-6 inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
				>
					See how it works <ArrowDown size={14} />
				</a>
			</div>

			<div className="mx-auto mt-14 max-w-3xl">
				<div role="tablist" aria-label="Pick an agent to see" className="mb-4 flex justify-center gap-2">
					{DEMOS.map((item) => (
						<button
							key={item.id}
							type="button"
							role="tab"
							id={`tab-${item.id}`}
							aria-selected={demo === item.id}
							aria-controls="demo-panel"
							onClick={() => setDemo(item.id)}
							className={`rounded-lg border px-4 py-2 text-left transition ${
								demo === item.id
									? 'border-ring bg-card shadow-sm'
									: 'border-transparent text-muted-foreground hover:bg-muted'
							}`}
						>
							<span className="block text-sm font-medium">{item.label}</span>
							<span className="block text-xs text-muted-foreground">{item.hint}</span>
						</button>
					))}
				</div>

				<div
					id="demo-panel"
					role="tabpanel"
					aria-labelledby={`tab-${demo}`}
					className="overflow-hidden rounded-2xl border border-border bg-panel text-left shadow-xl shadow-black/5"
				>
					<div className="flex items-center gap-1.5 border-b border-border bg-card px-4 py-2.5" aria-hidden="true">
						<span className="size-2.5 rounded-full bg-muted" />
						<span className="size-2.5 rounded-full bg-muted" />
						<span className="size-2.5 rounded-full bg-muted" />
						<span className="ml-3 text-xs text-muted-foreground">QueryN</span>
					</div>
					{/* The key replays the steps when the other agent is picked. */}
					<div key={demo}>{demo === 'sql' ? <SqlAgentDemo /> : <SchemaAgentDemo />}</div>
				</div>
				<p className="mt-3 text-center text-xs text-muted-foreground">
					An illustration of the app, using its sample database.
				</p>
			</div>
		</section>
	);
}

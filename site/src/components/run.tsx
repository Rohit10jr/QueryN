import { Check, Copy } from 'lucide-react';
import { useState } from 'react';

import { BACKEND_README_URL, GITHUB_URL, README_URL } from '../site';
import { Section } from './ui';

const NEEDS = ['Python 3.12', 'Node.js', 'PostgreSQL 16 with pgvector', 'A key from one model provider'];

const PARTS = [
	{
		title: '1. Get the code',
		lines: ['git clone https://github.com/Rohit10jr/QueryN.git', 'cd QueryN'],
	},
	{
		title: '2. Start the backend',
		lines: [
			'cd backend',
			'python -m venv .venv && source .venv/bin/activate',
			'pip install -r requirements.txt',
			'cp .env.example .env   # then fill in the values',
			'python manage.py migrate',
			'python manage.py runserver',
		],
	},
	{
		title: '3. Start the app',
		lines: ['cd frontend', 'npm install', 'npm run dev'],
	},
];

function Commands({ title, lines }: { title: string; lines: string[] }) {
	const [copied, setCopied] = useState(false);

	async function copy() {
		try {
			await navigator.clipboard.writeText(lines.join('\n'));
			setCopied(true);
			setTimeout(() => setCopied(false), 1500);
		} catch {
			// No clipboard access: the commands can still be selected by hand.
		}
	}

	return (
		<div className="overflow-hidden rounded-xl border border-border bg-card">
			<div className="flex items-center justify-between border-b border-border bg-muted py-1.5 pr-1.5 pl-4">
				<h3 className="text-sm font-medium">{title}</h3>
				<button
					type="button"
					onClick={copy}
					className="inline-flex h-7 items-center gap-1.5 rounded-md px-2 text-xs text-muted-foreground transition hover:bg-background hover:text-foreground"
				>
					{copied ? <Check size={13} /> : <Copy size={13} />}
					{copied ? 'Copied' : 'Copy'}
				</button>
			</div>
			<pre className="overflow-x-auto px-4 py-3 font-mono text-[13px] leading-7">
				<code>{lines.join('\n')}</code>
			</pre>
		</div>
	);
}

export function RunIt() {
	return (
		<div className="border-y border-border bg-panel">
			<Section
				id="run"
				title="Run it yourself"
				lead="There is no hosted QueryN. You run it, so your database and your keys stay with you."
			>
				<div className="grid gap-10 lg:grid-cols-[1fr_1.6fr]">
					<div className="min-w-0">
						<h3 className="font-medium">You need</h3>
						<ul className="mt-4 space-y-2.5">
							{NEEDS.map((need) => (
								<li key={need} className="flex items-center gap-3 text-[15px]">
									<span className="size-1.5 rounded-full bg-brand" />
									{need}
								</li>
							))}
						</ul>
						<p className="mt-6 text-[15px] leading-relaxed text-muted-foreground">
							Then open <code className="font-mono text-[13px] text-foreground">localhost:3000</code>, sign up,
							and add your model key under Settings, Models.
						</p>
						<p className="mt-4 text-[15px] leading-relaxed text-muted-foreground">
							The{' '}
							<a href={README_URL} className="text-foreground underline underline-offset-4">
								quick start
							</a>{' '}
							and the{' '}
							<a href={BACKEND_README_URL} className="text-foreground underline underline-offset-4">
								backend guide
							</a>{' '}
							cover the database, the settings file and Docker. The code is on{' '}
							<a href={GITHUB_URL} className="text-foreground underline underline-offset-4">
								GitHub
							</a>
							.
						</p>
					</div>
					<div className="min-w-0 space-y-4">
						{PARTS.map((part) => (
							<Commands key={part.title} {...part} />
						))}
					</div>
				</div>
			</Section>
		</div>
	);
}

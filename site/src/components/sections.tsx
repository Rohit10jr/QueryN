import {
	ArrowRight,
	Brain,
	ChartColumn,
	Check,
	Database,
	KeyRound,
	ListChecks,
	MessagesSquare,
	Repeat,
	ShieldCheck,
	Users,
	Wrench,
} from 'lucide-react';
import type { ReactNode } from 'react';

import { GITHUB_URL } from '../site';
import { GithubIcon } from './logo';
import { Section } from './ui';

const AGENTS = [
	{
		icon: <Database size={20} />,
		name: 'SQL agent',
		line: 'For a database you already have.',
		points: [
			'Reads your tables and columns before it writes a query',
			'Shows the SQL it ran, the rows and a plain answer',
			'Draws a bar, line, doughnut or scatter chart when you ask for one',
		],
	},
	{
		icon: <Wrench size={20} />,
		name: 'Schema agent',
		line: 'For a database you are about to build.',
		points: [
			'Turns a description of your idea into tables and relations',
			'Shows the design as a diagram you can read at a glance',
			'Gives you the SQL to create it, and changes it when you ask',
		],
	},
];

export function Agents() {
	return (
		<Section
			id="agents"
			title="Two agents, one chat."
			lead="Pick the agent under the message box. Both answer in the same chat window."
		>
			<div className="grid gap-5 md:grid-cols-2">
				{AGENTS.map((agent) => (
					<article key={agent.name} className="rounded-2xl border border-border bg-card p-6 sm:p-8">
						<span className="inline-flex size-10 items-center justify-center rounded-xl bg-muted">{agent.icon}</span>
						<h3 className="mt-5 text-xl font-medium">{agent.name}</h3>
						<p className="mt-1 text-muted-foreground">{agent.line}</p>
						<ul className="mt-5 space-y-3">
							{agent.points.map((point) => (
								<li key={point} className="flex gap-3 text-[15px] leading-relaxed">
									<Check size={16} className="mt-1 shrink-0 text-brand" />
									{point}
								</li>
							))}
						</ul>
					</article>
				))}
			</div>
		</Section>
	);
}

const STEPS = [
	{
		title: 'Connect a database',
		text: 'Add a connection on the Connections page, or start with the sample database that comes with every account.',
	},
	{
		title: 'Ask in plain words',
		text: 'Type the question the way you would ask a colleague. No table names needed.',
	},
	{
		title: 'Watch it work',
		text: 'The agent lists the tables, reads the columns it needs, writes a query and runs it. Every step is shown.',
	},
	{
		title: 'Get the answer',
		text: 'You get the SQL, the rows, a chart if you asked for one, and a short answer in words.',
	},
];

export function HowItWorks() {
	return (
		<div className="border-y border-border bg-panel">
			<Section id="how" title="How it works" lead="From a question to a chart in four steps.">
				<ol className="grid gap-x-8 gap-y-10 sm:grid-cols-2 lg:grid-cols-4">
					{STEPS.map((step, index) => (
						<li key={step.title}>
							<span className="font-mono text-sm text-brand tabular-nums">0{index + 1}</span>
							<h3 className="mt-3 text-lg font-medium">{step.title}</h3>
							<p className="mt-2 text-[15px] leading-relaxed text-muted-foreground">{step.text}</p>
						</li>
					))}
				</ol>
			</Section>
		</div>
	);
}

const FEATURES: { icon: ReactNode; title: string; text: string }[] = [
	{
		icon: <ShieldCheck size={18} />,
		title: 'Read-only by design',
		text: 'Every query is checked before it runs. Anything that would change or delete data is refused.',
	},
	{
		icon: <KeyRound size={18} />,
		title: 'Your model, your keys',
		text: 'An admin picks the provider and the models: Groq, OpenAI, Anthropic, Google Gemini, Mistral, DeepSeek or xAI.',
	},
	{
		icon: <ChartColumn size={18} />,
		title: 'Charts with the answer',
		text: 'Ask for a chart and it is drawn from the same rows as the answer, so the two always agree.',
	},
	{
		icon: <ListChecks size={18} />,
		title: 'Every step in the open',
		text: 'See each tool the agent used and the exact SQL it ran. Copy the query and run it yourself.',
	},
	{
		icon: <Repeat size={18} />,
		title: 'It stops when it is stuck',
		text: 'A repeated query is not run twice, and each question has a limit on steps. No runaway loops.',
	},
	{
		icon: <Brain size={18} />,
		title: 'Memory you control',
		text: 'It can remember facts about you and your data between chats. Read, edit or delete them at any time.',
	},
	{
		icon: <MessagesSquare size={18} />,
		title: 'Chats you can find again',
		text: 'Search past chats, star the ones that matter and pick up where you stopped.',
	},
	{
		icon: <Users size={18} />,
		title: 'Accounts and usage',
		text: 'Each person signs in with their own account. Token use is counted per person.',
	},
];

const DATABASES = ['PostgreSQL', 'MySQL', 'SQL Server', 'Snowflake'];

export function Features() {
	return (
		<Section id="features" title="Features" lead="What is in the box today.">
			<div className="mb-8 flex flex-wrap items-center gap-2">
				<span className="mr-1 text-sm text-muted-foreground">Works with</span>
				{DATABASES.map((name) => (
					<span
						key={name}
						className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5 text-sm font-medium"
					>
						<Database size={13} className="text-muted-foreground" />
						{name}
					</span>
				))}
			</div>
			<div className="grid gap-px overflow-hidden rounded-2xl border border-border bg-border sm:grid-cols-2 lg:grid-cols-4">
				{FEATURES.map((feature) => (
					<article key={feature.title} className="bg-card p-6">
						<span className="inline-flex size-9 items-center justify-center rounded-lg bg-muted">{feature.icon}</span>
						<h3 className="mt-4 font-medium">{feature.title}</h3>
						<p className="mt-2 text-sm leading-relaxed text-muted-foreground">{feature.text}</p>
					</article>
				))}
			</div>
		</Section>
	);
}

export function Closing() {
	return (
		<section className="mx-auto w-full max-w-6xl px-5 pb-20">
			<div className="rounded-2xl bg-primary px-6 py-12 text-center text-primary-foreground sm:py-16">
				<h2 className="text-3xl font-medium tracking-tight sm:text-4xl">Ask your first question.</h2>
				<p className="mx-auto mt-4 max-w-md opacity-80">
					Clone the code, add a model key and start with the sample database.
				</p>
				<div className="mt-8 flex flex-wrap justify-center gap-3">
					<a
						href="#run"
						className="inline-flex h-11 items-center gap-2 rounded-lg bg-primary-foreground px-5 text-[15px] font-medium text-primary transition hover:opacity-90"
					>
						Run it yourself <ArrowRight size={16} />
					</a>
					<a
						href={GITHUB_URL}
						className="inline-flex h-11 items-center gap-2 rounded-lg border border-current/25 px-5 text-[15px] font-medium transition hover:bg-current/10"
					>
						<GithubIcon /> View on GitHub
					</a>
				</div>
			</div>
		</section>
	);
}


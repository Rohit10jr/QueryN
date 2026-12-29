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
} from 'lucide-react';
import type { ReactNode } from 'react';

import { GITHUB_URL, SIGN_IN_URL } from '../site';
import { SchemaAgentDemo } from './demo';
import { AppWindow } from './hero';
import { GithubIcon } from './logo';
import { ButtonLink, Section, SectionHead } from './ui';

const SCHEMA_POINTS = [
	'Turns a description of your idea into tables and relations',
	'Shows the design as a diagram you can read at a glance',
	'Gives you the SQL to create it, and changes it when you ask',
];

/** The second agent, with its own picture. */
export function SchemaAgent() {
	return (
		<div className="border-y border-border bg-panel">
			<section
				id="schema"
				className="mx-auto grid w-full max-w-6xl items-center gap-x-14 gap-y-10 px-5 py-20 lg:grid-cols-[0.8fr_1.2fr]"
			>
				<div>
					<SectionHead
						title="Starting from nothing? Use the Schema agent."
						lead="Describe the database you want to build. It designs the tables and writes the SQL to create them."
					/>
					<ul className="mt-8 space-y-3">
						{SCHEMA_POINTS.map((point) => (
							<li key={point} className="flex gap-3 text-base">
								<Check size={16} className="mt-1 shrink-0 text-brand" />
								{point}
							</li>
						))}
					</ul>
				</div>
				<div className="min-w-0">
					<AppWindow>
						<SchemaAgentDemo />
					</AppWindow>
				</div>
			</section>
		</div>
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
		<div>
			<Section id="how" title="How it works" lead="From a question to a chart in four steps.">
				<ol className="grid gap-x-8 gap-y-10 sm:grid-cols-2 lg:grid-cols-4">
					{STEPS.map((step, index) => (
						<li key={step.title}>
							<span className="font-mono text-sm text-brand tabular-nums">0{index + 1}</span>
							<h3 className="heading-6 mt-3">{step.title}</h3>
							<p className="mt-2 text-sm text-muted-foreground">{step.text}</p>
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
		text: 'See each tool the agent used and the exact SQL it ran, so you can check the answer.',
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
						<h3 className="mt-4 text-base font-medium">{feature.title}</h3>
						<p className="mt-2 text-sm text-muted-foreground">{feature.text}</p>
					</article>
				))}
			</div>
		</Section>
	);
}

export function Closing() {
	return (
		<section className="mx-auto w-full max-w-6xl px-5 py-20 text-center">
			<h2 className="heading-3">Ask your first question.</h2>
			<p className="mx-auto mt-5 max-w-md text-base text-muted-foreground">
				Clone the code, add a model key and start with the sample database.
			</p>
			<div className="mt-8 flex flex-wrap items-center justify-center gap-x-6 gap-y-3">
				<ButtonLink href={SIGN_IN_URL} size="lg">
					Get started <ArrowRight size={16} />
				</ButtonLink>
				<a
					href={GITHUB_URL}
					className="inline-flex items-center gap-2 text-sm font-medium text-muted-foreground hover:text-foreground"
				>
					<GithubIcon /> View on GitHub
				</a>
			</div>
		</section>
	);
}

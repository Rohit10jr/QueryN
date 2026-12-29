import {
	ArrowRight,
	Brain,
	Database,
	Download,
	EyeOff,
	FileSpreadsheet,
	FolderClosed,
	KeyRound,
	Languages,
	ListChecks,
	Lock,
	MessagesSquare,
	PencilLine,
	Repeat,
	ShieldCheck,
	Users,
} from 'lucide-react';
import type { ReactNode } from 'react';

import { GITHUB_URL, NEW_TAB, SIGN_IN_URL } from '../site';
import { SchemaAgentDemo, SqlAgentDemo } from './demo';
import {
	AgentPickerDrawing,
	AnswerDrawing,
	AskDrawing,
	ChartTypesDrawing,
	ConnectionsDrawing,
	ErDrawing,
	FilesDrawing,
	RefusedDrawing,
	SqlSeedDrawing,
	TablesDrawing,
} from './drawings';
import { AppWindow } from './hero';
import { Reveal } from './reveal';
import { GithubIcon } from './logo';
import { ButtonLink, Section, SectionHead } from './ui';

type Card = { title: string; text: string };

/** A card with a drawing on top and its title and line under it. */
function DrawingCards({ cards }: { cards: (Card & { drawing: ReactNode; fill?: boolean })[] }) {
	return (
		<div className="grid gap-5 md:grid-cols-3">
			{cards.map((card, index) => (
				<Reveal
					as="article"
					key={card.title}
					delay={index * 50}
					quiet
					className="overflow-hidden rounded-2xl border border-border bg-tile"
				>
					<div
						className={`flex h-56 items-center justify-center border-b border-border bg-well ${card.fill ? '' : 'px-5'}`}
						aria-hidden="true"
					>
						{card.drawing}
					</div>
					<div className="p-6">
						<h3 className="heading-6">{card.title}</h3>
						<p className="mt-2 text-sm text-muted-foreground">{card.text}</p>
					</div>
				</Reveal>
			))}
		</div>
	);
}

/** Plain cards, for the features that need no picture. */
type TextCard = Card & { icon: ReactNode };

/**
 * Short points with an icon, set straight on the page with no box around
 * them: boxes are kept for things that hold a picture or lead somewhere.
 * `divided` draws a thin line between the columns.
 */
function TextCards({
	cards,
	columns,
	divided = false,
}: {
	cards: TextCard[];
	columns: 2 | 4;
	divided?: boolean;
}) {
	return (
		<div
			className={`grid sm:grid-cols-2 ${columns === 4 ? 'lg:grid-cols-4' : ''} ${
				divided ? 'gap-y-10 lg:gap-0' : 'gap-x-10 gap-y-10'
			}`}
		>
			{cards.map((card, index) => (
				<Reveal
					as="article"
					key={card.title}
					delay={index * 50}
					quiet
					className={
						divided ? `sm:px-6 lg:border-l lg:border-border ${index === 0 ? 'lg:border-l-0 lg:pl-0' : ''}` : ''
					}
				>
					<span className="inline-flex size-9 items-center justify-center rounded-lg border border-border bg-card">
						{card.icon}
					</span>
					<h3 className="mt-4 text-base font-medium">{card.title}</h3>
					<p className="mt-2 text-sm text-muted-foreground">{card.text}</p>
				</Reveal>
			))}
		</div>
	);
}


const STEPS = [
	{
		title: 'Choose your agent',
		text: 'The SQL agent answers questions about data you have. The Schema agent designs a new database.',
		drawing: <AgentPickerDrawing />,
	},
	{
		title: 'Connect your data',
		text: 'For the SQL agent, add a database or upload a CSV or Excel file. The Schema agent needs nothing: go straight to step 3.',
		drawing: <ConnectionsDrawing />,
	},
	{
		title: 'Ask in plain words',
		text: 'Type the question the way you would ask a colleague. No table names needed.',
		drawing: <AskDrawing />,
	},
	{
		title: 'Get the answer',
		text: 'You get the SQL, the rows, a chart if you asked for one, and a short answer in words.',
		drawing: <AnswerDrawing />,
	},
];

export function HowItWorks() {
	return (
		<Section id="how" title="How it works" lead="From a question to an answer in four steps.">
			<ol className="grid gap-8 sm:grid-cols-2">
				{STEPS.map((step, index) => (
					<Reveal
						as="li"
						key={step.title}
						delay={(index % 2) * 80}
						className="overflow-hidden rounded-2xl border border-border bg-tile"
					>
						<div className="flex h-52 items-center justify-center border-b border-border bg-well px-6" aria-hidden="true">
							{step.drawing}
						</div>
						<div className="p-6">
							<h3 className="heading-6">
								{index + 1}. {step.title}
							</h3>
							<p className="mt-2 text-sm text-muted-foreground">{step.text}</p>
						</div>
					</Reveal>
				))}
			</ol>
		</Section>
	);
}

const SOURCES = ['PostgreSQL', 'MySQL', 'SQL Server', 'SQLite', 'CSV', 'Excel'];

/** The first agent: its picture beside its heading, then what it gives you. */
export function SqlAgentFeatures() {
	return (
		<div className="border-y border-border bg-panel">
			<section id="sql" className="wrap section">
				<div className="grid items-center gap-x-14 gap-y-10 lg:grid-cols-[1.25fr_0.75fr]">
					<div className="lg:order-2">
						<SectionHead title="SQL agent" lead="For data you already have, in a database or in a file." />
						<Reveal delay={80}>
						<p className="mt-8 text-sm text-muted-foreground">Works with</p>
						<div className="mt-3 flex flex-wrap gap-2">
							{SOURCES.map((name) => (
								<span
									key={name}
									className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5 text-sm font-medium"
								>
									{name === 'CSV' || name === 'Excel' ? (
										<FileSpreadsheet size={13} className="text-muted-foreground" />
									) : (
										<Database size={13} className="text-muted-foreground" />
									)}
									{name}
								</span>
							))}
						</div>
						</Reveal>
					</div>
					<Reveal className="min-w-0 lg:order-1">
						<AppWindow>
							<SqlAgentDemo />
						</AppWindow>
					</Reveal>
				</div>
				<div className="mt-16">
				<DrawingCards
					cards={[
						{
							title: 'Files as well as databases',
							text: 'Upload a CSV or Excel file and ask about it the same way. Each Excel sheet becomes a table.',
							drawing: <FilesDrawing />,
						},
						{
							title: 'Read-only by design',
							text: 'Every query is checked before it runs. Anything that would change or delete data is refused.',
							drawing: <RefusedDrawing />,
						},
						{
							title: 'Charts with the answer',
							text: 'Ask for a chart and it is drawn from the same rows as the answer, so the two always agree.',
							drawing: <ChartTypesDrawing />,
						},
					]}
				/>
				</div>
				<div className="mt-12">
					<TextCards
						columns={2}
						cards={[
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
						]}
					/>
				</div>
			</section>
		</div>
	);
}

/** The second agent: its picture first, then what it gives you. */
export function SchemaAgent() {
	return (
		<section id="schema" className="wrap section">
			<div className="grid items-center gap-x-14 gap-y-10 lg:grid-cols-[0.75fr_1.25fr]">
				<SectionHead
					title="Schema agent"
					lead="For a database you are about to build. Describe it in a sentence; the agent designs the tables and writes the SQL to create them."
				/>
				<Reveal className="min-w-0" delay={80}>
					<AppWindow>
						<SchemaAgentDemo />
					</AppWindow>
				</Reveal>
			</div>
			<div className="mt-16">
				<DrawingCards
					cards={[
						{
							title: 'Tables view',
							text: 'Every table as a card, with its columns and their types.',
							drawing: <TablesDrawing />,
						},
						{
							title: 'ER diagram',
							text: 'The tables and the links between their keys, on a canvas you can zoom.',
							drawing: <ErDrawing />,
							fill: true,
						},
						{
							title: 'SQL and seed data',
							text: 'The CREATE TABLE script, plus sample rows to fill the tables.',
							drawing: <SqlSeedDrawing />,
						},
					]}
				/>
			</div>
			<div className="mt-12">
				<TextCards
					columns={4}
					cards={[
						{
							icon: <Languages size={18} />,
							title: 'Six SQL dialects',
							text: 'Plain, Postgres, MySQL, T-SQL, Snowflake and SQLite.',
						},
						{
							icon: <Download size={18} />,
							title: 'Download the script',
							text: 'Take the design with you as a .sql file.',
						},
						{
							icon: <PencilLine size={18} />,
							title: 'Edit or refine',
							text: 'Change the SQL yourself, or ask the agent to change it in the chat.',
						},
						{
							icon: <FolderClosed size={18} />,
							title: 'Saved schemas',
							text: 'Each design stays in the sidebar to come back to.',
						},
					]}
				/>
			</div>
		</section>
	);
}

export function BothAgents() {
	return (
		// No line below: Security follows on the same grey band.
		<div className="border-t border-border bg-panel">
			<Section id="both" title="For both agents" lead="What you get whichever agent you use.">
				<TextCards
					divided
					columns={4}
					cards={[
						{
							icon: <KeyRound size={18} />,
							title: 'Your model, your keys',
							text: 'An admin picks the provider and the models: Groq, OpenAI, Anthropic, Google Gemini, Mistral, DeepSeek or xAI.',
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
					]}
				/>
			</Section>
		</div>
	);
}

const SECURITY_POINTS: TextCard[] = [
	{
		icon: <Lock size={18} />,
		title: 'Passwords stored encrypted',
		text: 'Saved database connections are encrypted before they are stored, with a key that only your server holds.',
	},
	{
		icon: <KeyRound size={18} />,
		title: 'Model keys stored encrypted',
		text: 'The provider keys an admin saves are encrypted the same way.',
	},
	{
		icon: <EyeOff size={18} />,
		title: 'Passwords stay on the server',
		text: 'A saved connection is shown with its password replaced by ***. The password is never sent back to the browser.',
	},
	{
		icon: <ShieldCheck size={18} />,
		title: 'Read-only, twice',
		text: 'Each query is checked before it runs. On PostgreSQL, MySQL and SQLite the database session is set to read-only as well.',
	},
];
const SECURITY_LEAD =
	'Your database password and your model keys are the most sensitive things QueryN holds. Here is how it treats them.';

/** How passwords, keys and your data are protected. True of both agents. */
/**
 * How passwords, keys and your data are protected. True of both agents.
 * One panel for the whole topic, its four points divided by lines: it reads
 * as one statement with four parts, and looks nothing like the FAQ below.
 */
export function Security() {
	return (
		// The same grey band as the section above, with no line between the two.
		<div className="border-b border-border bg-panel">
			<Section id="security" title="Security" lead={SECURITY_LEAD}>
				<Reveal delay={80} className="grid overflow-hidden rounded-2xl border border-border bg-card sm:grid-cols-2">
					{SECURITY_POINTS.map((point, index) => (
						<div
							key={point.title}
							className={`flex gap-4 border-border p-7 ${index % 2 === 1 ? 'sm:border-l' : ''} ${
								index < 2 ? 'border-b' : 'max-sm:border-b max-sm:last:border-b-0'
							}`}
						>
							<span className="inline-flex size-9 shrink-0 items-center justify-center rounded-lg border border-border bg-tile">
								{point.icon}
							</span>
							<div>
								<h3 className="text-base font-medium">{point.title}</h3>
								<p className="mt-1.5 text-sm text-muted-foreground">{point.text}</p>
							</div>
						</div>
					))}
				</Reveal>
			</Section>
		</div>
	);
}

export function Closing() {
	return (
		<section className="wrap section text-center">
			<Reveal>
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
					{...NEW_TAB}
					className="inline-flex items-center gap-2 text-sm font-medium text-muted-foreground hover:text-foreground"
				>
					<GithubIcon /> View on GitHub
				</a>
			</div>
			</Reveal>
		</section>
	);
}

import { ArrowUp, Bot, ChartColumn, Database, KeyRound, Sparkles, Table2, Wrench } from 'lucide-react';
import type { CSSProperties, ReactNode } from 'react';

/**
 * Hand-built pictures of the two agents at work, drawn with the app's own
 * shapes: the navy question bubble, the tool blocks, the chart, the answer.
 * The data is an illustration, in the shape of the Netflix sample database.
 */

const step = (i: number) => ({ '--i': i }) as CSSProperties;

function Question({ children }: { children: ReactNode }) {
	return (
		<div className="step flex justify-end" style={step(0)}>
			<p className="max-w-[85%] rounded-2xl bg-primary px-4 py-2.5 text-[15px] text-primary-foreground">{children}</p>
		</div>
	);
}

function ToolBlock({
	i,
	icon,
	name,
	children,
}: {
	i: number;
	icon: ReactNode;
	name: string;
	children: ReactNode;
}) {
	return (
		<div className="step overflow-hidden rounded-xl border border-border bg-panel" style={step(i)}>
			<div className="flex items-center gap-2 border-b border-border bg-muted px-3.5 py-2 font-mono text-[13px]">
				{icon}
				{name}
			</div>
			<div className="px-3.5 py-3">{children}</div>
		</div>
	);
}

function Answer({ i, children }: { i: number; children: ReactNode }) {
	return (
		<p className="step rounded-2xl bg-muted px-4 py-3 text-[15px] leading-relaxed" style={step(i)}>
			{children}
		</p>
	);
}

function Composer({ placeholder, chips }: { placeholder: string; chips: { icon: ReactNode; label: string }[] }) {
	return (
		<div className="border-t border-border bg-card p-3" aria-hidden="true">
			<div className="rounded-2xl border border-border bg-panel p-3">
				<p className="px-1 text-sm text-muted-foreground">{placeholder}</p>
				<div className="mt-3 flex items-center gap-2 overflow-hidden">
					{chips.map((chip) => (
						<span
							key={chip.label}
							className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-2.5 py-1 text-xs font-medium whitespace-nowrap"
						>
							{chip.icon}
							{chip.label}
						</span>
					))}
					<span className="ml-auto inline-flex size-7 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
						<ArrowUp size={14} />
					</span>
				</div>
			</div>
		</div>
	);
}

function Turn({ children }: { children: ReactNode }) {
	return (
		<div className="flex gap-3">
			<span className="mt-0.5 inline-flex size-8 shrink-0 items-center justify-center rounded-full bg-muted">
				<Bot size={16} />
			</span>
			<div className="min-w-0 flex-1 space-y-3">{children}</div>
		</div>
	);
}

const COUNTRIES = [
	{ name: 'United States', titles: 2818 },
	{ name: 'India', titles: 972 },
	{ name: 'United Kingdom', titles: 419 },
	{ name: 'Japan', titles: 245 },
	{ name: 'South Korea', titles: 199 },
];
const TICKS = [3000, 2000, 1000, 0];

function BarChart({ i }: { i: number }) {
	return (
		<figure className="step rounded-xl border border-border bg-card p-4" style={step(i)}>
			<figcaption className="flex items-center gap-2 text-sm font-medium">
				<ChartColumn size={15} className="text-muted-foreground" />
				Titles by country
			</figcaption>
			<div className="mt-4 flex gap-3">
				<div className="flex h-40 flex-col justify-between text-right font-mono text-[11px] text-muted-foreground tabular-nums">
					{TICKS.map((tick) => (
						<span key={tick} className="leading-none">
							{tick.toLocaleString('en-US')}
						</span>
					))}
				</div>
				<div className="min-w-0 flex-1">
					<div className="relative h-40 border-b border-border">
						{[0, 1, 2].map((line) => (
							<span
								key={line}
								className="absolute inset-x-0 border-t border-dashed border-border"
								style={{ top: `${(line * 100) / 3}%` }}
							/>
						))}
						<div className="absolute inset-0 flex items-end gap-[6%] px-[3%]">
							{COUNTRIES.map((country, n) => (
								<div
									key={country.name}
									className="bar flex-1 rounded-t-md bg-brand"
									style={{ height: `${(country.titles / 3000) * 100}%`, '--i': i, '--n': n } as CSSProperties}
									title={`${country.name}: ${country.titles.toLocaleString('en-US')}`}
								/>
							))}
						</div>
					</div>
					<div className="mt-2 flex gap-[6%] px-[3%]">
						{COUNTRIES.map((country) => (
							<span key={country.name} className="flex-1 text-center text-[11px] leading-tight text-muted-foreground">
								{country.name}
							</span>
						))}
					</div>
				</div>
			</div>
		</figure>
	);
}

export function SqlAgentDemo() {
	return (
		<>
			<div className="space-y-4 p-4 sm:p-6">
				<Question>Which five countries have the most titles? Show a bar chart.</Question>
				<Turn>
					<ToolBlock i={1} icon={<Database size={14} />} name="run_sql_query">
						<pre className="overflow-x-auto font-mono text-[13px] leading-relaxed">
							<code>
								<span className="text-brand">SELECT</span> country, <span className="text-brand">COUNT</span>(*){' '}
								<span className="text-brand">AS</span> titles{'\n'}
								<span className="text-brand">FROM</span> netflix_shows{'\n'}
								<span className="text-brand">GROUP BY</span> country{'\n'}
								<span className="text-brand">ORDER BY</span> titles <span className="text-brand">DESC</span>{' '}
								<span className="text-brand">LIMIT</span> 5;
							</code>
						</pre>
					</ToolBlock>
					<BarChart i={2} />
					<Answer i={3}>
						The United States leads with 2,818 titles, almost three times India's 972. The United Kingdom, Japan
						and South Korea follow.
					</Answer>
				</Turn>
			</div>
			<Composer
				placeholder="Ask a question about your data..."
				chips={[
					{ icon: <Database size={13} />, label: 'SQL Agent' },
					{ icon: <Table2 size={13} />, label: 'Netflix (sample)' },
					{ icon: <Sparkles size={13} />, label: 'Your model' },
				]}
			/>
		</>
	);
}

const TABLES = [
	{
		name: 'members',
		columns: [
			{ name: 'id', type: 'serial', key: 'pk' },
			{ name: 'name', type: 'text' },
			{ name: 'email', type: 'text' },
		],
	},
	{
		name: 'loans',
		columns: [
			{ name: 'id', type: 'serial', key: 'pk' },
			{ name: 'member_id', type: 'int', key: 'fk' },
			{ name: 'book_id', type: 'int', key: 'fk' },
			{ name: 'due_on', type: 'date' },
		],
	},
	{
		name: 'books',
		columns: [
			{ name: 'id', type: 'serial', key: 'pk' },
			{ name: 'title', type: 'text' },
			{ name: 'author', type: 'text' },
		],
	},
];

function Diagram({ i }: { i: number }) {
	return (
		<div
			className="step grid gap-3 rounded-xl border border-border bg-card p-4 sm:grid-cols-3 sm:items-start"
			style={step(i)}
		>
			{TABLES.map((table) => (
				<div key={table.name} className="overflow-hidden rounded-lg border border-border bg-panel">
					<div className="flex items-center gap-2 border-b border-border bg-muted px-3 py-1.5 font-mono text-[13px] font-medium">
						<Table2 size={13} />
						{table.name}
					</div>
					<ul className="px-3 py-2 font-mono text-xs leading-6">
						{table.columns.map((column) => (
							<li key={column.name} className="flex items-center gap-2">
								{column.key ? (
									<KeyRound
										size={11}
										className={column.key === 'pk' ? 'text-brand' : 'text-muted-foreground'}
										aria-label={column.key === 'pk' ? 'Primary key' : 'Foreign key'}
									/>
								) : (
									<span className="w-[11px]" />
								)}
								<span>{column.name}</span>
								<span className="ml-auto text-muted-foreground">{column.type}</span>
							</li>
						))}
					</ul>
				</div>
			))}
		</div>
	);
}

export function SchemaAgentDemo() {
	return (
		<>
			<div className="space-y-4 p-4 sm:p-6">
				<Question>A small library: members borrow books and each loan has a due date.</Question>
				<Turn>
					<Diagram i={1} />
					<ToolBlock i={2} icon={<Wrench size={14} />} name="SQL to create it">
						<pre className="overflow-x-auto font-mono text-[13px] leading-relaxed">
							<code>
								<span className="text-brand">CREATE TABLE</span> loans ({'\n'}
								{'  '}id <span className="text-brand">SERIAL PRIMARY KEY</span>,{'\n'}
								{'  '}member_id <span className="text-brand">INT REFERENCES</span> members(id),{'\n'}
								{'  '}book_id <span className="text-brand">INT REFERENCES</span> books(id),{'\n'}
								{'  '}due_on <span className="text-brand">DATE NOT NULL</span>
								{'\n'});
							</code>
						</pre>
					</ToolBlock>
					<Answer i={3}>
						Three tables. A loan links one member to one book, so a member can borrow many books and a book can
						be lent many times.
					</Answer>
				</Turn>
			</div>
			<Composer
				placeholder="Describe the database you want..."
				chips={[
					{ icon: <Wrench size={13} />, label: 'Schema Agent' },
					{ icon: <Sparkles size={13} />, label: 'Your model' },
				]}
			/>
		</>
	);
}

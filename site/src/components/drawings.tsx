import {
	ArrowDown,
	ArrowUp,
	Ban,
	Check,
	ChevronDown,
	Database,
	Download,
	FileSpreadsheet,
	KeyRound,
	Table2,
} from 'lucide-react';
import type { ReactNode } from 'react';

/**
 * Small drawings of parts of the app, for the steps and the feature cards.
 * Like the two big pictures, they are built from the app's own shapes and are
 * examples, not screenshots. Text inside them is 12px throughout.
 */

function Chip({ children }: { children: ReactNode }) {
	return (
		<span className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-2 py-1 text-xs font-medium whitespace-nowrap">
			{children}
		</span>
	);
}

function Mono({ children, className = '' }: { children: ReactNode; className?: string }) {
	return <span className={`font-mono text-xs ${className}`}>{children}</span>;
}

const Keyword = ({ children }: { children: ReactNode }) => <span className="text-brand">{children}</span>;

// ── How it works ────────────────────────────────────────────────────────

const SOURCES = [
	{ icon: <Database size={14} />, name: 'Sales', kind: 'PostgreSQL', picked: true },
	{ icon: <FileSpreadsheet size={14} />, name: 'budget-2026.xlsx', kind: 'Excel file' },
	{ icon: <FileSpreadsheet size={14} />, name: 'survey.csv', kind: 'CSV file' },
];

export function ConnectionsDrawing() {
	return (
		<ul className="w-full max-w-64 space-y-1.5">
			{SOURCES.map((source) => (
				<li
					key={source.name}
					className={`flex items-center gap-2.5 rounded-lg border bg-card px-3 py-2 text-xs ${
						source.picked ? 'border-ring shadow-sm' : 'border-border'
					}`}
				>
					<span className="text-muted-foreground">{source.icon}</span>
					<span className="font-medium">{source.name}</span>
					<span className="ml-auto text-muted-foreground">{source.kind}</span>
					{source.picked ? <Check size={13} className="text-brand" /> : null}
				</li>
			))}
		</ul>
	);
}

export function AskDrawing() {
	return (
		<div className="w-full max-w-72 rounded-xl border border-border bg-card p-3">
			<p className="text-xs">
				Which categories sold best last quarter?
				<span className="ml-0.5 inline-block h-3 w-px translate-y-0.5 bg-foreground" />
			</p>
			<div className="mt-3 flex items-center gap-1.5">
				<Chip>
					<Database size={12} /> SQL Agent
				</Chip>
				<Chip>
					<Table2 size={12} /> Sales
				</Chip>
				<span className="ml-auto inline-flex size-6 items-center justify-center rounded-md bg-primary text-primary-foreground">
					<ArrowUp size={12} />
				</span>
			</div>
		</div>
	);
}

const TOOLS = ['list_tables', 'get_table_schema', 'run_sql_query'];

export function StepsDrawing() {
	return (
		<ol className="w-full max-w-60 space-y-1.5">
			{TOOLS.map((tool) => (
				<li key={tool} className="flex items-center gap-2.5 rounded-lg border border-border bg-card px-3 py-2">
					<span className="inline-flex size-4 items-center justify-center rounded-full bg-brand text-white">
						<Check size={10} strokeWidth={3} />
					</span>
					<Mono>{tool}</Mono>
				</li>
			))}
		</ol>
	);
}

export function AnswerDrawing() {
	return (
		<div className="w-full max-w-64 space-y-2">
			<div className="flex h-20 items-end gap-2 rounded-lg border border-border bg-card px-4 pt-3">
				{[100, 69, 56, 36, 24].map((height) => (
					<span key={height} className="flex-1 rounded-t bg-brand" style={{ height: `${height}%` }} />
				))}
			</div>
			<p className="rounded-lg bg-muted px-3 py-2 text-xs">Electronics sold best, with $412,000.</p>
		</div>
	);
}

// ── SQL agent features ──────────────────────────────────────────────────

export function FilesDrawing() {
	return (
		<div className="flex w-full max-w-60 flex-col items-center gap-1.5">
			<div className="flex w-full items-center gap-2.5 rounded-lg border border-dashed border-ring bg-card px-3 py-2 text-xs">
				<FileSpreadsheet size={14} className="text-muted-foreground" />
				<span className="font-medium">budget-2026.xlsx</span>
				<span className="ml-auto text-muted-foreground">3 sheets</span>
			</div>
			<ArrowDown size={14} className="text-muted-foreground" />
			<div className="flex w-full gap-1.5">
				{['income', 'costs', 'plan'].map((sheet) => (
					<span
						key={sheet}
						className="flex flex-1 items-center justify-center gap-1 rounded-md border border-border bg-card py-1.5"
					>
						<Table2 size={11} className="text-muted-foreground" />
						<Mono>{sheet}</Mono>
					</span>
				))}
			</div>
		</div>
	);
}

export function RefusedDrawing() {
	return (
		<div className="w-full max-w-64 overflow-hidden rounded-lg border border-border bg-card">
			<div className="border-b border-border px-3 py-2">
				<Mono>
					<Keyword>DELETE FROM</Keyword> orders;
				</Mono>
			</div>
			<p className="flex items-center gap-2 px-3 py-2 text-xs text-destructive">
				<Ban size={13} className="shrink-0" />
				Refused: only queries that read data can run.
			</p>
		</div>
	);
}

export function ChartTypesDrawing() {
	const box = 'flex flex-col items-center gap-1.5 rounded-lg border border-border bg-card px-2 pt-3 pb-2 text-xs';
	return (
		<div className="grid w-full max-w-64 grid-cols-4 gap-1.5">
			<div className={box}>
				<svg viewBox="0 0 32 24" className="h-7 w-full text-brand" aria-hidden="true">
					<rect x="3" y="8" width="6" height="16" rx="1" fill="currentColor" />
					<rect x="13" y="2" width="6" height="22" rx="1" fill="currentColor" />
					<rect x="23" y="13" width="6" height="11" rx="1" fill="currentColor" />
				</svg>
				Bar
			</div>
			<div className={box}>
				<svg viewBox="0 0 32 24" className="h-7 w-full text-brand" aria-hidden="true">
					<polyline
						points="2,20 10,12 17,15 30,4"
						fill="none"
						stroke="currentColor"
						strokeWidth="2.2"
						strokeLinecap="round"
						strokeLinejoin="round"
					/>
				</svg>
				Line
			</div>
			<div className={box}>
				<svg viewBox="0 0 32 24" className="h-7 w-full text-brand" aria-hidden="true">
					<circle cx="16" cy="12" r="8" fill="none" stroke="currentColor" strokeOpacity="0.3" strokeWidth="5" />
					<circle
						cx="16"
						cy="12"
						r="8"
						fill="none"
						stroke="currentColor"
						strokeWidth="5"
						strokeDasharray="31 50.3"
						transform="rotate(-90 16 12)"
					/>
				</svg>
				Doughnut
			</div>
			<div className={box}>
				<svg viewBox="0 0 32 24" className="h-7 w-full text-brand" aria-hidden="true" fill="currentColor">
					<circle cx="5" cy="19" r="2" />
					<circle cx="11" cy="13" r="2" />
					<circle cx="16" cy="16" r="2" />
					<circle cx="21" cy="8" r="2" />
					<circle cx="27" cy="5" r="2" />
				</svg>
				Scatter
			</div>
		</div>
	);
}

// ── Schema agent features ───────────────────────────────────────────────

function MiniTable({ name, columns }: { name: string; columns: [string, string, boolean?][] }) {
	return (
		<div className="min-w-0 flex-1 overflow-hidden rounded-lg border border-border bg-card">
			<div className="border-b border-border bg-muted px-2.5 py-1">
				<Mono className="font-medium">{name}</Mono>
			</div>
			<ul className="px-2.5 py-1.5">
				{columns.map(([column, type, key]) => (
					<li key={column} className="flex items-center gap-1.5 leading-5">
						{key ? <KeyRound size={10} className="text-brand" /> : <span className="w-2.5" />}
						<Mono>{column}</Mono>
						<Mono className="ml-auto text-muted-foreground">{type}</Mono>
					</li>
				))}
			</ul>
		</div>
	);
}

export function TablesDrawing() {
	return (
		<div className="flex w-full max-w-72 gap-2">
			<MiniTable
				name="members"
				columns={[
					['id', 'serial', true],
					['name', 'text'],
					['email', 'text'],
				]}
			/>
			<MiniTable
				name="books"
				columns={[
					['id', 'serial', true],
					['title', 'text'],
					['author', 'text'],
				]}
			/>
		</div>
	);
}

export function ErDrawing() {
	const node = 'rounded-md border border-border bg-card px-2.5 py-1.5 font-mono text-xs font-medium';
	const link = 'h-px flex-1 bg-ring';
	return (
		<div className="w-full max-w-72">
			<div className="flex items-center">
				<span className={node}>members</span>
				<span className={link} />
				<span className={`${node} border-ring shadow-sm`}>loans</span>
				<span className={link} />
				<span className={node}>books</span>
			</div>
			<div className="mt-2 flex justify-between px-1 text-xs text-muted-foreground">
				<span>one member, many loans</span>
				<span>one book, many loans</span>
			</div>
		</div>
	);
}

export function SqlSeedDrawing() {
	return (
		<div className="w-full max-w-72 overflow-hidden rounded-lg border border-border bg-card">
			<div className="flex items-center gap-1.5 border-b border-border bg-muted px-2.5 py-1.5">
				<Chip>
					Postgres <ChevronDown size={11} />
				</Chip>
				<span className="ml-auto inline-flex items-center gap-1 text-xs text-muted-foreground">
					<Download size={12} /> Download .sql
				</span>
			</div>
			<pre className="px-3 py-2 font-mono text-xs leading-5">
				<code>
					<Keyword>CREATE TABLE</Keyword> books (...);{'\n'}
					<Keyword>INSERT INTO</Keyword> books <Keyword>VALUES</Keyword>
					{'\n'}
					{'  '}(1, 'Dune', 'F. Herbert');
				</code>
			</pre>
		</div>
	);
}


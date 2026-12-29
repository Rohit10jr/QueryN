import {
	ArrowUp,
	Ban,
	Check,
	ChevronDown,
	Database,
	Download,
	FileSpreadsheet,
	KeyRound,
	Link2,
	Maximize,
	Minus,
	Plus,
	Table2,
	Wrench,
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

const AGENTS = [
	{ icon: <Database size={16} />, name: 'SQL Agent', hint: 'Ask about data you have', picked: true },
	{ icon: <Wrench size={16} />, name: 'Schema Agent', hint: 'Design a new database' },
];

export function AgentPickerDrawing() {
	return (
		<ul className="w-full max-w-sm rounded-xl border border-border bg-card p-1.5 shadow-sm">
			{AGENTS.map((agent) => (
				<li
					key={agent.name}
					className={`flex items-center gap-3 rounded-lg px-3 py-2.5 ${agent.picked ? 'bg-muted' : ''}`}
				>
					<span className="text-muted-foreground">{agent.icon}</span>
					<span>
						<span className="block text-sm font-medium">{agent.name}</span>
						<span className="block text-xs text-muted-foreground">{agent.hint}</span>
					</span>
					{agent.picked ? <Check size={16} className="ml-auto text-brand" /> : null}
				</li>
			))}
		</ul>
	);
}

const SOURCES = [
	{ icon: <Database size={16} />, name: 'Sales', kind: 'PostgreSQL', picked: true },
	{ icon: <FileSpreadsheet size={16} />, name: 'budget-2026.xlsx', kind: 'Excel file' },
	{ icon: <FileSpreadsheet size={16} />, name: 'survey.csv', kind: 'CSV file' },
];

export function ConnectionsDrawing() {
	return (
		<ul className="w-full max-w-sm space-y-2">
			{SOURCES.map((source) => (
				<li
					key={source.name}
					className={`flex items-center gap-3 rounded-lg border bg-card px-3.5 py-2.5 text-sm ${
						source.picked ? 'border-ring shadow-sm' : 'border-border'
					}`}
				>
					<span className="text-muted-foreground">{source.icon}</span>
					<span className="font-medium">{source.name}</span>
					<span className="ml-auto text-xs text-muted-foreground">{source.kind}</span>
					{source.picked ? <Check size={15} className="text-brand" /> : null}
				</li>
			))}
		</ul>
	);
}

export function AskDrawing() {
	return (
		<div className="w-full max-w-sm rounded-2xl border border-border bg-card p-4 shadow-sm">
			<p className="text-sm">
				Which categories sold best last quarter?
				<span className="ml-0.5 inline-block h-4 w-px translate-y-0.5 bg-foreground" />
			</p>
			<div className="mt-5 flex items-center gap-2">
				<Chip>
					<Database size={12} /> SQL Agent
				</Chip>
				<Chip>
					<Table2 size={12} /> Sales
				</Chip>
				<span className="ml-auto inline-flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
					<ArrowUp size={15} />
				</span>
			</div>
		</div>
	);
}

export function AnswerDrawing() {
	return (
		<div className="w-full max-w-sm space-y-2.5">
			<div className="flex h-28 items-end gap-3 rounded-xl border border-border bg-card px-5 pt-4">
				{[100, 69, 56, 36, 24].map((height) => (
					<span key={height} className="flex-1 rounded-t-md bg-brand" style={{ height: `${height}%` }} />
				))}
			</div>
			<p className="rounded-xl bg-muted px-3.5 py-2.5 text-sm">Electronics sold best, with $412,000.</p>
		</div>
	);
}

// ── SQL agent features ──────────────────────────────────────────────────

const SOURCE_TYPES = [
	{ icon: <Database size={14} />, label: 'Database', hint: 'PostgreSQL, MySQL, …' },
	{ icon: <Database size={14} />, label: 'SQLite file', hint: '.sqlite / .db' },
	{ icon: <FileSpreadsheet size={14} />, label: 'CSV file', hint: 'One table' },
	{ icon: <FileSpreadsheet size={14} />, label: 'Excel file', hint: 'One table per sheet', picked: true },
];

/** The choice of source in the app's "add a connection" form, with one picked. */
export function FilesDrawing() {
	return (
		<ul className="w-full space-y-1.5">
			{SOURCE_TYPES.map((source) => (
				<li
					key={source.label}
					className={`flex items-center gap-2.5 rounded-lg border bg-card px-3 py-2 ${
						source.picked ? 'border-ring shadow-sm' : 'border-border'
					}`}
				>
					<span
						className={`flex size-3.5 shrink-0 items-center justify-center rounded-full border ${
							source.picked ? 'border-brand' : 'border-ring'
						}`}
					>
						{source.picked ? <span className="size-1.5 rounded-full bg-brand" /> : null}
					</span>
					<span className="text-muted-foreground">{source.icon}</span>
					<span className="text-xs font-medium whitespace-nowrap">{source.label}</span>
					<span className="ml-auto text-xs whitespace-nowrap text-muted-foreground">{source.hint}</span>
				</li>
			))}
		</ul>
	);
}

export function RefusedDrawing() {
	return (
		<div className="w-full overflow-hidden rounded-lg border border-border bg-card">
			<div className="border-b border-border px-3 py-2.5">
				<Mono>
					<Keyword>DELETE FROM</Keyword> orders;
				</Mono>
			</div>
			<p className="flex items-center gap-2 px-3 py-2.5 text-xs text-destructive">
				<Ban size={13} className="shrink-0" />
				Refused: only queries that read data can run.
			</p>
		</div>
	);
}

export function ChartTypesDrawing() {
	const box = 'flex flex-col items-center gap-1.5 rounded-lg border border-border bg-card px-1 pt-4 pb-2.5 text-xs';
	return (
		<div className="grid w-full grid-cols-4 gap-2">
			<div className={box}>
				<svg viewBox="0 0 32 24" className="h-9 w-full text-brand" aria-hidden="true">
					<rect x="3" y="8" width="6" height="16" rx="1" fill="currentColor" />
					<rect x="13" y="2" width="6" height="22" rx="1" fill="currentColor" />
					<rect x="23" y="13" width="6" height="11" rx="1" fill="currentColor" />
				</svg>
				Bar
			</div>
			<div className={box}>
				<svg viewBox="0 0 32 24" className="h-9 w-full text-brand" aria-hidden="true">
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
				<svg viewBox="0 0 32 24" className="h-9 w-full text-brand" aria-hidden="true">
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
				<svg viewBox="0 0 32 24" className="h-9 w-full text-brand" aria-hidden="true" fill="currentColor">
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
		<div className="flex w-full gap-2">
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

type ErColumn = [name: string, type: string, mark?: 'pk' | 'fk'];

/** A table as the app's diagram draws it. Rows are 20px high so the arrows can aim at them. */
function ErTable({ name, columns, className }: { name: string; columns: ErColumn[]; className: string }) {
	return (
		<div className={`absolute overflow-hidden rounded-md border border-border bg-card shadow-sm ${className}`}>
			<div className="flex h-6 items-center justify-center border-b border-border bg-muted font-mono text-xs font-semibold">
				{name}
			</div>
			<ul className="py-1">
				{columns.map(([column, type, mark]) => (
					<li key={column} className="flex h-5 items-center gap-1 px-2 font-mono text-[11px]">
						{mark === 'pk' ? <KeyRound size={10} className="shrink-0 text-amber-500" /> : null}
						{mark === 'fk' ? <Link2 size={10} className="shrink-0 text-blue-500" /> : null}
						{column}
						<span className="ml-auto text-muted-foreground">{type}</span>
					</li>
				))}
			</ul>
		</div>
	);
}

/**
 * The ER diagram, after the app's own: a dotted canvas, key and link icons,
 * dashed arrows from each primary key to the foreign key that points at it,
 * and the zoom buttons in the corner.
 */
export function ErDrawing() {
	return (
		<div className="er-canvas relative h-full w-full">
			<div className="absolute top-[46%] left-1/2 h-[156px] w-[288px] -translate-x-1/2 -translate-y-1/2">
				<svg viewBox="0 0 288 156" className="absolute inset-0 size-full text-muted-foreground" aria-hidden="true">
					<defs>
						<marker id="er-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
							<path d="M0 0 L8 4 L0 8 Z" fill="currentColor" />
						</marker>
					</defs>
					<path className="er-edge" d="M110 38 C138 38, 132 80, 158 80" markerEnd="url(#er-arrow)" />
					<path className="er-edge" d="M110 122 C138 122, 132 100, 158 100" markerEnd="url(#er-arrow)" />
				</svg>
				<ErTable
					name="members"
					className="top-0 left-0 w-[110px]"
					columns={[
						['id', 'serial', 'pk'],
						['name', 'text'],
					]}
				/>
				<ErTable
					name="books"
					className="top-[84px] left-0 w-[110px]"
					columns={[
						['id', 'serial', 'pk'],
						['title', 'text'],
					]}
				/>
				<ErTable
					name="loans"
					className="top-[22px] left-[160px] w-[128px]"
					columns={[
						['id', 'serial', 'pk'],
						['member_id', 'int', 'fk'],
						['book_id', 'int', 'fk'],
						['due_on', 'date'],
					]}
				/>
			</div>
			<div className="absolute bottom-2 left-2.5 flex overflow-hidden rounded-md border border-border bg-card text-muted-foreground shadow-sm">
				<span className="flex size-5 items-center justify-center border-r border-border">
					<Plus size={11} />
				</span>
				<span className="flex size-5 items-center justify-center border-r border-border">
					<Minus size={11} />
				</span>
				<span className="flex size-5 items-center justify-center">
					<Maximize size={10} />
				</span>
			</div>
		</div>
	);
}

export function SqlSeedDrawing() {
	return (
		<div className="w-full overflow-hidden rounded-lg border border-border bg-card">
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


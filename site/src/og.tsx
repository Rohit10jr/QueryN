import { ChartColumn, Database } from 'lucide-react';
import { createRoot } from 'react-dom/client';

import { LogoMark } from './components/logo';
import './styles.css';

/**
 * The picture shown when the site's address is shared (public/og.png).
 * This page is not part of the built site. To make the picture again, run
 * `npm run dev`, open /og.html at 1200 by 630 and save a screenshot of it.
 */

const BARS = [
	{ name: 'Electronics', height: 92 },
	{ name: 'Home', height: 64 },
	{ name: 'Apparel', height: 51 },
	{ name: 'Beauty', height: 33 },
	{ name: 'Toys', height: 22 },
];

function Picture() {
	return (
		<div className="flex h-[630px] w-[1200px] items-center gap-12 bg-panel px-18">
			<div className="w-[580px] shrink-0">
				<div className="flex items-center gap-3 text-3xl font-semibold tracking-tight">
					<LogoMark size={44} />
					<span>
						Query<span className="logo-n">N</span>
					</span>
				</div>
				<h1 className="mt-12 text-[54px] leading-[1.06] font-semibold tracking-[-0.045em] whitespace-nowrap">
					Talk to your database.
					<br />
					Design your next one.
				</h1>
				<p className="mt-8 text-2xl text-muted-foreground">Open source. Self-hosted. Your own model keys.</p>
			</div>

			<div className="min-w-0 flex-1 space-y-4">
				<div className="ml-auto w-fit rounded-2xl bg-primary px-5 py-3 text-lg text-primary-foreground">
					Which categories sold best last quarter?
				</div>
				<div className="overflow-hidden rounded-2xl border border-border bg-card shadow-xl shadow-black/5">
					<div className="flex items-center gap-2 border-b border-border bg-muted px-5 py-2.5 font-mono text-sm">
						<Database size={15} /> run_sql_query
					</div>
					<div className="p-5">
						<p className="flex items-center gap-2 text-base font-medium">
							<ChartColumn size={17} className="text-muted-foreground" /> Revenue by category
						</p>
						<div className="mt-4 flex h-44 items-end gap-4 border-b border-border px-2">
							{BARS.map((bar) => (
								<span key={bar.name} className="flex-1 rounded-t-lg bg-chart" style={{ height: `${bar.height}%` }} />
							))}
						</div>
						<div className="mt-2 flex gap-4 px-2">
							{BARS.map((bar) => (
								<span key={bar.name} className="flex-1 text-center text-sm text-muted-foreground">
									{bar.name}
								</span>
							))}
						</div>
					</div>
				</div>
			</div>
		</div>
	);
}

createRoot(document.getElementById('app')!).render(<Picture />);

import { ArrowDown, ArrowRight } from 'lucide-react';
import type { ReactNode } from 'react';

import { SIGN_IN_URL } from '../site';
import { SqlAgentDemo } from './demo';
import { ButtonLink } from './ui';

/** The frame the product pictures sit in: a plain app window. */
export function AppWindow({ children }: { children: ReactNode }) {
	return (
		<div className="overflow-hidden rounded-2xl border border-border bg-panel text-left shadow-xl shadow-black/5">
			<div className="flex items-center gap-1.5 border-b border-border bg-card px-4 py-2.5" aria-hidden="true">
				<span className="size-2.5 rounded-full bg-muted" />
				<span className="size-2.5 rounded-full bg-muted" />
				<span className="size-2.5 rounded-full bg-muted" />
				<span className="ml-3 text-xs text-muted-foreground">QueryN</span>
			</div>
			{children}
		</div>
	);
}

export function Hero() {
	return (
		<section className="mx-auto w-full max-w-6xl px-5 pt-20 pb-10 sm:pt-24">
			<div className="mx-auto max-w-3xl text-center">
				<h1 className="heading-1">Ask your database in plain words.</h1>
				<p className="mx-auto mt-6 max-w-xl text-base text-muted-foreground">
					QueryN writes the SQL, runs it and shows you the rows and a chart. Open source, and it runs on your
					own machine with your own model keys.
				</p>
				<div className="mt-8 flex flex-wrap items-center justify-center gap-x-6 gap-y-3">
					<ButtonLink href={SIGN_IN_URL} size="lg">
						Get started <ArrowRight size={16} />
					</ButtonLink>
					<a
						href="#how"
						className="inline-flex items-center gap-1.5 text-sm font-medium text-muted-foreground hover:text-foreground"
					>
						See how it works <ArrowDown size={14} />
					</a>
				</div>
			</div>

			<div className="mx-auto mt-14 max-w-3xl">
				<AppWindow>
					<SqlAgentDemo />
				</AppWindow>
				<p className="mt-3 text-center text-xs text-muted-foreground">
					An illustration of the app, using its sample database.
				</p>
			</div>
		</section>
	);
}

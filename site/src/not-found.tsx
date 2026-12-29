import { ArrowLeft } from 'lucide-react';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import { Wordmark } from './components/logo';
import { ButtonLink } from './components/ui';
import { GITHUB_URL, NEW_TAB } from './site';
import './styles.css';

/** Shown for any address that does not exist. */
function NotFound() {
	return (
		<main className="flex min-h-screen flex-col items-center justify-center bg-panel px-5 py-12">
			<div className="w-full max-w-md text-center">
				<a href="/" className="inline-block" aria-label="QueryN home">
					<Wordmark />
				</a>
				<div className="mt-8 rounded-2xl border border-border bg-card p-8">
					<h1>
						<span className="heading-1 block">404</span>
						<span className="heading-6 mt-3 block text-muted-foreground">Page not found</span>
					</h1>
					<ButtonLink href="/" size="lg" className="mt-8 w-full">
						<ArrowLeft size={16} /> Back to home
					</ButtonLink>
				</div>
				<p className="mt-6 text-sm text-muted-foreground">
					Looking for the code? It is on{' '}
					<a href={GITHUB_URL} {...NEW_TAB} className="text-foreground underline underline-offset-4">
						GitHub
					</a>
					.
				</p>
			</div>
		</main>
	);
}

createRoot(document.getElementById('app')!).render(
	<StrictMode>
		<NotFound />
	</StrictMode>,
);

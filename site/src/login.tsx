import { ArrowUpRight, ChevronLeft } from 'lucide-react';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import { LogoMark } from './components/logo';
import { ButtonLink } from './components/ui';
import { README_URL } from './site';
import './styles.css';

/** Where "Get started" leads: this site has no accounts, and says so. */
function SignInOff() {
	return (
		<main className="flex min-h-screen flex-col items-center justify-center bg-panel px-5 py-12">
			<div className="w-full max-w-md">
				<a
					href="/"
					className="inline-flex items-center gap-1 text-sm font-medium text-muted-foreground hover:text-foreground"
				>
					<ChevronLeft size={16} /> Back to home
				</a>
				<div className="mt-4 rounded-2xl border border-border bg-card p-8">
					<LogoMark size={32} />
					<h1 className="heading-6 mt-6">Sign-in is off on this demo</h1>
					<p className="mt-3 text-sm text-muted-foreground">
						This is the public site. It doesn't create accounts or connect to a database. To use QueryN for
						real, clone it and run your own copy with your own database and model key.
					</p>
					<ButtonLink href={README_URL} target="_blank" rel="noreferrer" size="lg" className="mt-8 w-full">
						Clone it yourself <ArrowUpRight size={16} />
					</ButtonLink>
				</div>
			</div>
		</main>
	);
}

createRoot(document.getElementById('app')!).render(
	<StrictMode>
		<SignInOff />
	</StrictMode>,
);

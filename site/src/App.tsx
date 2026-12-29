import { Faq } from './components/faq';
import { Footer } from './components/footer';
import { Hero } from './components/hero';
import { Nav } from './components/nav';
import { BothAgents, Closing, HowItWorks, SchemaAgent, Security, SqlAgentFeatures } from './components/sections';

export function App() {
	return (
		<div id="top" className="flex min-h-screen flex-col">
			<a
				href="#main"
				className="sr-only focus:not-sr-only focus:absolute focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-primary focus:px-3 focus:py-2 focus:text-primary-foreground"
			>
				Skip to the content
			</a>
			<Nav />
			<main id="main" className="flex-1">
				<Hero />
				<HowItWorks />
				<SqlAgentFeatures />
				<SchemaAgent />
				<BothAgents />
				<Security />
				<Faq />
				<Closing />
			</main>
			<Footer />
		</div>
	);
}

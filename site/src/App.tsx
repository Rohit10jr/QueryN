import { useEffect } from 'react';

import { Faq } from './components/faq';
import { Footer } from './components/footer';
import { Hero } from './components/hero';
import { Nav } from './components/nav';
import { BothAgents, Closing, HowItWorks, SchemaAgent, Security, SqlAgentFeatures } from './components/sections';

export function App() {
	// The page is drawn by script, after the browser has already looked for the
	// section named in the address and not found it. So go there once it exists.
	useEffect(() => {
		const id = decodeURIComponent(window.location.hash.slice(1));
		if (id) document.getElementById(id)?.scrollIntoView({ behavior: 'instant' });
	}, []);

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

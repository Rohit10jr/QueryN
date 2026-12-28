import { ChevronDown } from 'lucide-react';

import { Section } from './ui';

const QUESTIONS = [
	{
		q: 'Is there a hosted version?',
		a: 'No. QueryN is something you run yourself, on your own machine or server. This site only shows what it does.',
	},
	{
		q: 'Can it change or delete my data?',
		a: 'No. Every query is checked before it runs and only queries that read data are allowed. For extra safety, connect with a database user that has read-only rights.',
	},
	{
		q: 'What does the model see?',
		a: 'The names of your tables and columns, the query, and the first rows of each result so it can describe them. All of that goes to the model provider you chose, with your own key.',
	},
	{
		q: 'Which models can I use?',
		a: 'Models from Groq, OpenAI, Anthropic, Google Gemini, Mistral, DeepSeek and xAI. An admin adds a key, picks which models people can choose, and sets the default.',
	},
	{
		q: 'Which databases does it work with?',
		a: 'PostgreSQL, MySQL, SQL Server and Snowflake.',
	},
	{
		q: 'What does it cost?',
		a: 'QueryN is free and open source under the Apache 2.0 licence. You pay your model provider for what you use; some have a free tier.',
	},
];

export function Faq() {
	return (
		<Section id="faq" title="Questions">
			<div className="max-w-3xl divide-y divide-border border-y border-border">
				{QUESTIONS.map((item) => (
					<details key={item.q} className="group">
						<summary className="flex cursor-pointer list-none items-center justify-between gap-4 py-4 text-[17px] font-medium [&::-webkit-details-marker]:hidden">
							{item.q}
							<ChevronDown
								size={18}
								className="shrink-0 text-muted-foreground transition group-open:rotate-180"
							/>
						</summary>
						<p className="pb-5 leading-relaxed text-muted-foreground">{item.a}</p>
					</details>
				))}
			</div>
		</Section>
	);
}

import { Plus } from 'lucide-react';
import { useState } from 'react';

import { Reveal } from './reveal';
import { SectionHead } from './ui';

const QUESTIONS = [
	{
		q: 'Can I try QueryN on this site?',
		a: 'No. This is the public site: it shows what QueryN does, but it does not create accounts or connect to a database. To use it, clone the code and run your own copy.',
	},
	{
		q: 'Can it change or delete my data?',
		a: 'No. Every query is checked before it runs and only queries that read data are allowed. For extra safety, connect with a database user that has read-only rights.',
	},
	{
		q: 'How are my passwords and keys stored?',
		a: 'Encrypted. Saved database connections and model provider keys are encrypted before they are stored, with a key that only your server holds. A saved password is never sent back to the browser.',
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
		q: 'Which databases and files does it work with?',
		a: 'PostgreSQL, MySQL and SQL Server databases, and uploaded CSV, Excel and SQLite files.',
	},
	{
		q: 'What does it cost?',
		a: 'QueryN is free and open source under the Apache 2.0 licence. You pay your model provider for what you use; some have a free tier.',
	},
];

/** The heading on the left, the questions on the right. One answer is open at a time. */
export function Faq() {
	const [open, setOpen] = useState<number | null>(null);

	return (
		<section id="faq" className="wrap section grid gap-x-16 gap-y-8 lg:grid-cols-[0.8fr_1.2fr]">
			<SectionHead title="FAQ" lead="The questions people ask first." />
			<Reveal className="border-t border-border" delay={80}>
				{QUESTIONS.map((item, index) => {
					const isOpen = open === index;
					return (
						<div key={item.q} data-open={isOpen} className="group border-b border-border">
							<h3>
								<button
									type="button"
									id={`faq-q-${index}`}
									aria-expanded={isOpen}
									aria-controls={`faq-a-${index}`}
									onClick={() => setOpen(isOpen ? null : index)}
									className="flex w-full cursor-pointer items-center justify-between gap-4 py-5 text-left text-base font-medium"
								>
									{item.q}
									<Plus
										size={16}
										className="shrink-0 text-muted-foreground transition duration-500 group-hover:text-foreground group-data-[open=true]:rotate-45 group-data-[open=true]:text-foreground"
									/>
								</button>
							</h3>
							<div
								id={`faq-a-${index}`}
								role="region"
								aria-labelledby={`faq-q-${index}`}
								className="faq-answer"
								inert={!isOpen}
							>
								<div>
									<p className="max-w-xl pb-5 text-sm text-muted-foreground">{item.a}</p>
								</div>
							</div>
						</div>
					);
				})}
			</Reveal>
		</section>
	);
}

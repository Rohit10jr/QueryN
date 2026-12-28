import { createFileRoute } from '@tanstack/react-router';
import { useRef, useState } from 'react';
import type { AgentType } from '@/components/agent-picker';
import type { ChatComposerSendOpts } from '@/components/chat-composer';
import { getInitialAgent } from '@/components/agent-picker';
import { useSession } from '@/lib/auth-client';
import { capitalize } from '@/lib/utils';
import { ChatComposer  } from '@/components/chat-composer';
import { AgentErrorBanner } from '@/components/chat/agent-error-banner';
import { useNewChatStream } from '@/queries/use-new-chat-stream';
import { useSchemaStream } from '@/queries/use-schema-stream';
import { MobileHeader } from '@/components/mobile-header';

export const Route = createFileRoute('/_sidebar-layout/_chat-layout/')({
	component: HomePage,
});

/** What the home screen says for each agent: the question, what to do, and the other agent. */
const HOME_TEXT: Record<AgentType, { question: string; main: string; other: string }> = {
	sql: {
		question: 'what do you want to know?',
		main: 'Pick a database and ask about your data in plain words.',
		other: 'Designing a new database? Try the Schema agent.',
	},
	schema: {
		question: 'what do you want to build?',
		main: 'Describe your idea and get the tables, and the SQL to create them.',
		other: 'Already have data? Try the SQL agent.',
	},
};

function HomePage() {
	const { data: session } = useSession();
	const username = session?.user?.name;

	// Two independent streaming hooks. The composer's agent picker decides
	// which one receives the next prompt; both keep their own loading state.
	const sqlNew = useNewChatStream();
	const schemaNew = useSchemaStream();

	const isStreaming = sqlNew.isStreaming || schemaNew.isStreaming;
	const streamError = sqlNew.streamError || schemaNew.streamError;
	const abort = () => {
		sqlNew.abort?.();
		schemaNew.abort?.();
	};

	// Cache the last submitted message so the error banner's Retry button
	// can resend the same prompt without the user retyping.
	const lastSentRef = useRef<{ text: string; opts: ChatComposerSendOpts } | null>(null);
	const handleSend = (text: string, opts: ChatComposerSendOpts) => {
		lastSentRef.current = { text, opts };
		if (opts.agent === 'schema') {
			void schemaNew.sendMessage(text, opts.model);
		} else {
			void sqlNew.sendMessage(text, {
				connectionId: opts.connectionId,
				model: opts.model,
			});
		}
	};
	const handleRetry = () => {
		if (lastSentRef.current) handleSend(lastSentRef.current.text, lastSentRef.current.opts);
	};

	// The same starting agent the composer's picker shows.
	const [agent, setAgent] = useState<AgentType>(getInitialAgent);
	const text = HOME_TEXT[agent];
	const greeting = `${username ? capitalize(username) : 'Hello'}, ${text.question}`;

	return (
		<div className='flex flex-col h-full flex-1 bg-panel min-w-72 overflow-hidden'>
			<MobileHeader />

			<div className='flex flex-1 flex-col items-center justify-center gap-4 p-4'>
				<h1 className='text-xl md:text-3xl tracking-tight text-center px-6 mb-2'>{greeting}</h1>
				<p className='text-base text-muted-foreground text-center max-w-md'>{text.main}</p>
				<p className='text-xs text-muted-foreground/80 text-center'>{text.other}</p>
			</div>

			{streamError && (
				<div className='pb-2 px-3'>
					<AgentErrorBanner error={streamError} onRetry={handleRetry} />
				</div>
			)}

			<ChatComposer
				onSend={handleSend}
				onAbort={abort}
				isStreaming={isStreaming}
				showAgentPicker
				onAgentChange={setAgent}
				showConnectionPicker
			/>
		</div>
	);
}

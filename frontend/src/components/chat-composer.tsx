import { useEffect, useRef, useState } from 'react';
import { Link } from '@tanstack/react-router';
import { ArrowUp, Square } from 'lucide-react';
import type { AgentType } from '@/components/agent-picker';
import { Button } from '@/components/ui/button';
import { ConnectionPicker } from '@/components/connection-picker';
import { ModelPicker, getStoredModel, persistModel, pickModel } from '@/components/model-picker';
import { AgentPicker, getInitialAgent, persistAgent  } from '@/components/agent-picker';
import { useSession } from '@/lib/auth-client';
import { cn } from '@/lib/utils';
import { useModelsQuery } from '@/queries/use-models-query';

export interface ChatComposerSendOpts {
	connectionId?: string;
	model: string;
	agent: AgentType;
}

interface ChatComposerProps {
	onSend: (text: string, opts: ChatComposerSendOpts) => void | Promise<void>;
	onAbort?: () => void;
	isStreaming: boolean;
	disabled?: boolean;
	placeholder?: string;
	/** When true, show the agent picker (home page only — existing chats have a fixed agent). */
	showAgentPicker?: boolean;
	/** Told whenever another agent is picked, so the page can describe it. */
	onAgentChange?: (agent: AgentType) => void;
	/** When true, show the database picker. Used for new SQL chats. Hidden when agent === 'schema'. */
	showConnectionPicker?: boolean;
}

export function ChatComposer({
	onSend,
	onAbort,
	isStreaming,
	disabled,
	placeholder = 'Ask a question about your data…',
	showAgentPicker = false,
	onAgentChange,
	showConnectionPicker = false,
}: ChatComposerProps) {
	const [value, setValue] = useState('');
	const [connectionId, setConnectionId] = useState<string | undefined>();
	// Persisted picks — survive navigations + reloads.
	const [storedModel, setStoredModel] = useState<string | null>(() => getStoredModel());
	const modelsQuery = useModelsQuery();
	const isAdmin = useSession().data?.user.isAdmin === true;
	const models = modelsQuery.data?.models ?? [];
	const defaultModel = modelsQuery.data?.default ?? null;
	// The saved pick only counts while an admin still has that model enabled.
	const model = pickModel(models, defaultModel, storedModel);
	const noModelSetUp = modelsQuery.isSuccess && models.length === 0;
	const [agent, setAgentState] = useState<AgentType>(() =>
		showAgentPicker ? getInitialAgent() : 'sql',
	);

	const setModel = (next: string) => {
		setStoredModel(next);
		persistModel(next);
	};
	const setAgent = (next: AgentType) => {
		setAgentState(next);
		persistAgent(next);
		onAgentChange?.(next);
	};

	const textareaRef = useRef<HTMLTextAreaElement>(null);

	useEffect(() => {
		const el = textareaRef.current;
		if (!el) return;
		el.style.height = 'auto';
		el.style.height = `${Math.min(el.scrollHeight, 240)}px`;
	}, [value]);

	// Schema agent doesn't use a database connection — hide the picker when it's selected.
	const connectionPickerVisible = showConnectionPicker && agent === 'sql';
	const connectionRequired = connectionPickerVisible;

	const canSubmit =
		!!value.trim() && !isStreaming && !!model && (!connectionRequired || !!connectionId);

	const handleSubmit = (e: React.FormEvent) => {
		e.preventDefault();
		if (!canSubmit || !model) return;
		const toSend = value;
		setValue('');
		onSend(toSend, { connectionId, model, agent });
	};

	const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
		if (e.key === 'Enter' && !e.shiftKey) {
			e.preventDefault();
			handleSubmit(e);
		}
	};

	const effectivePlaceholder =
		agent === 'schema'
			? 'Describe the app or database you want to design…'
			: connectionPickerVisible && !connectionId
				? 'Select a database to start a conversation.'
				: placeholder;

	return (
		<form onSubmit={handleSubmit} className='border-t border-border bg-background p-3'>
			<div
				className={cn(
					'max-w-3xl mx-auto rounded-2xl border border-border bg-panel',
					'focus-within:border-foreground transition-colors',
				)}
			>
				<textarea
					ref={textareaRef}
					value={value}
					onChange={(e) => setValue(e.target.value)}
					onKeyDown={handleKeyDown}
					placeholder={effectivePlaceholder}
					disabled={disabled}
					rows={1}
					className={cn(
						'block w-full resize-none bg-transparent px-4 py-3 text-sm',
						'outline-none placeholder:text-muted-foreground',
					)}
				/>
				<div className='flex items-center px-2 pb-2 gap-2 flex-wrap'>
					{showAgentPicker && (
						<AgentPicker value={agent} onChange={setAgent} disabled={isStreaming} />
					)}
					{connectionPickerVisible && (
						<ConnectionPicker
							value={connectionId}
							onChange={setConnectionId}
							disabled={isStreaming}
						/>
					)}
					<ModelPicker
						models={models}
						defaultId={defaultModel}
						value={model}
						onChange={setModel}
						disabled={isStreaming}
						loading={modelsQuery.isPending}
						failed={modelsQuery.isError}
					/>
					<div className='flex-1' />
					{isStreaming ? (
						<Button
							type='button'
							size='icon-sm'
							variant='outline'
							onClick={onAbort}
							title='Stop generation'
						>
							<Square className='size-3 fill-current' />
						</Button>
					) : (
						<Button type='submit' size='icon-sm' disabled={!canSubmit} title='Send'>
							<ArrowUp className='size-4' />
						</Button>
					)}
				</div>
				{modelsQuery.isError && (
					<p className='px-3 pb-2 text-xs text-amber-600'>
						The list of models could not be loaded.{' '}
						<button
							type='button'
							className='underline'
							onClick={() => modelsQuery.refetch()}
						>
							Try again
						</button>
					</p>
				)}
				{noModelSetUp && (
					<p className='px-3 pb-2 text-xs text-amber-600'>
						No model is set up yet.{' '}
						{isAdmin ? (
							<Link to='/settings/models' className='underline'>
								Set one up in Settings, under Models.
							</Link>
						) : (
							'An admin needs to enable one in Settings, under Models.'
						)}
					</p>
				)}
			</div>
		</form>
	);
}

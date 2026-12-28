import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { KeyRound, Plus, RefreshCw, Trash2, X } from 'lucide-react';
import type {
	AdminModel,
	AdminProvider,
	BackgroundMode,
	EnabledModel,
	ModelAdminState,
	ModelDefaults,
} from '@/lib/model-admin';
import {
	AlertDialog,
	AlertDialogAction,
	AlertDialogCancel,
	AlertDialogContent,
	AlertDialogDescription,
	AlertDialogFooter,
	AlertDialogHeader,
	AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { SettingsCard } from '@/components/ui/settings-card';
import { Skeleton } from '@/components/ui/skeleton';
import { useSession } from '@/lib/auth-client';
import { errorMessage, modelAdminApi } from '@/lib/model-admin';
import { cn } from '@/lib/utils';
import { MODELS_QUERY_KEY } from '@/queries/use-models-query';

export const MODEL_ADMIN_QUERY_KEY = ['model-admin'] as const;

const selectClass = cn(
	'h-9 w-full rounded-md border border-input bg-transparent px-2 text-sm',
	'focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:opacity-50',
);

function formatTokens(count: number): string {
	if (count >= 1_000_000) return `${+(count / 1_000_000).toFixed(1)}M`;
	if (count >= 1_000) return `${Math.round(count / 1_000)}K`;
	return String(count);
}

function limitsOf(model: AdminModel): string {
	const parts: string[] = [];
	if (model.context_window) parts.push(`${formatTokens(model.context_window)} context`);
	if (model.max_output_tokens) parts.push(`${formatTokens(model.max_output_tokens)} output`);
	if (model.custom) parts.push('added by id');
	if (model.unlisted) parts.push('no longer listed by the provider');
	return parts.join(' · ');
}

/**
 * One mutation for every change: each admin call returns the whole state, so
 * the page is redrawn from the answer and the chat's model picker is refreshed.
 */
function useModelAdmin() {
	const queryClient = useQueryClient();
	const query = useQuery({
		queryKey: MODEL_ADMIN_QUERY_KEY,
		queryFn: () => modelAdminApi.get(),
		retry: false,
	});
	const mutation = useMutation({
		mutationFn: (call: () => Promise<ModelAdminState>) => call(),
		onSuccess: (state) => {
			queryClient.setQueryData(MODEL_ADMIN_QUERY_KEY, state);
			queryClient.invalidateQueries({ queryKey: MODELS_QUERY_KEY });
		},
	});
	return { query, mutation };
}

type Change = ReturnType<typeof useModelAdmin>['mutation'];

export function SettingsModels() {
	const session = useSession();
	const isAdmin = session.data?.user.isAdmin === true;

	if (session.isPending) {
		return <Skeleton className='h-40 w-full rounded-xl' />;
	}
	if (!isAdmin) {
		return (
			<SettingsCard title='Models' titleSize='lg'>
				<p className='text-sm text-muted-foreground'>
					Only an admin can set up model providers. The models you can use are listed in the
					model picker of a chat.
				</p>
			</SettingsCard>
		);
	}
	return <ModelAdmin />;
}

function ModelAdmin() {
	const { query, mutation } = useModelAdmin();
	const state = query.data;

	if (query.isPending) {
		return <Skeleton className='h-64 w-full rounded-xl' />;
	}
	if (query.isError || !state) {
		return (
			<SettingsCard title='Models' titleSize='lg'>
				<p className='text-sm text-destructive'>
					The model settings could not be loaded: {errorMessage(query.error)}
				</p>
				<Button variant='outline' className='self-start' onClick={() => query.refetch()}>
					Try again
				</Button>
			</SettingsCard>
		);
	}

	return (
		<>
			<SettingsCard
				title='Model providers'
				titleSize='lg'
				description='Add a provider with its API key, then choose which of its models people can use.'
			>
				{state.providers.length === 0 && (
					<p className='text-sm text-muted-foreground'>
						No provider has been added yet. Until one is, nobody can chat.
					</p>
				)}
				{state.providers.map((provider) => (
					<ProviderSection key={provider.provider} provider={provider} change={mutation} />
				))}
				<AddProvider state={state} change={mutation} />
			</SettingsCard>

			<DefaultModels state={state} change={mutation} />
		</>
	);
}

// ── Adding a provider ───────────────────────────────────────────────

function AddProvider({ state, change }: { state: ModelAdminState; change: Change }) {
	const choices = state.available_providers.filter((p) => !p.added);
	const [provider, setProvider] = useState('');
	const [apiKey, setApiKey] = useState('');
	const [error, setError] = useState<string | null>(null);

	if (choices.length === 0) {
		return null;
	}
	const chosen = choices.find((p) => p.provider === provider);
	const canAdd = !!chosen && (!!apiKey.trim() || chosen.key_in_environment) && !change.isPending;

	const add = async (event: React.FormEvent) => {
		event.preventDefault();
		if (!chosen) return;
		setError(null);
		try {
			await change.mutateAsync(() => modelAdminApi.addProvider(chosen.provider, apiKey.trim()));
			setProvider('');
			setApiKey('');
		} catch (e) {
			setError(errorMessage(e));
		}
	};

	return (
		<form onSubmit={add} className='flex flex-col gap-2'>
			<div className='text-sm font-medium'>Add a provider</div>
			<div className='flex flex-col gap-2 md:flex-row'>
				<select
					aria-label='Provider'
					className={cn(selectClass, 'md:w-48')}
					value={provider}
					onChange={(e) => {
						setProvider(e.target.value);
						setError(null);
					}}
				>
					<option value=''>Choose a provider…</option>
					{choices.map((p) => (
						<option key={p.provider} value={p.provider}>
							{p.label}
						</option>
					))}
				</select>
				<div className='flex-1'>
					<Input
						type='password'
						aria-label='API key'
						placeholder={
							chosen?.key_in_environment ? 'Leave empty to use the key from the environment' : 'API key'
						}
						autoComplete='off'
						value={apiKey}
						onChange={(e) => setApiKey(e.target.value)}
					/>
				</div>
				<Button type='submit' disabled={!canAdd}>
					<Plus className='size-4' />
					{change.isPending ? 'Checking…' : 'Add'}
				</Button>
			</div>
			<p className='text-xs text-muted-foreground'>
				The key is checked with the provider before it is saved. It is stored encrypted and never
				shown again.
			</p>
			{error && <p className='text-sm text-destructive'>{error}</p>}
		</form>
	);
}

// ── One provider and its models ─────────────────────────────────────

function ProviderSection({ provider, change }: { provider: AdminProvider; change: Change }) {
	const [error, setError] = useState<string | null>(null);
	const [editingKey, setEditingKey] = useState(false);
	const [newKey, setNewKey] = useState('');
	const [modelId, setModelId] = useState('');
	const [confirmRemove, setConfirmRemove] = useState(false);

	const run = async (call: () => Promise<ModelAdminState>): Promise<boolean> => {
		setError(null);
		try {
			await change.mutateAsync(call);
			return true;
		} catch (e) {
			setError(errorMessage(e));
			return false;
		}
	};

	const enabledIds = provider.models.filter((m) => m.enabled).map((m) => m.id);
	const toggle = (model: AdminModel) =>
		run(() =>
			modelAdminApi.changeProvider(provider.provider, {
				enabled_models: model.enabled
					? enabledIds.filter((id) => id !== model.id)
					: [...enabledIds, model.id],
			}),
		);

	const saveKey = async (event: React.FormEvent) => {
		event.preventDefault();
		if (await run(() => modelAdminApi.changeProvider(provider.provider, { api_key: newKey.trim() }))) {
			setEditingKey(false);
			setNewKey('');
		}
	};

	const addModel = async (event: React.FormEvent) => {
		event.preventDefault();
		const id = modelId.trim();
		if (!id) return;
		if (await run(() => modelAdminApi.changeProvider(provider.provider, { add_models: [id] }))) {
			setModelId('');
		}
	};

	const keyText =
		provider.key_source === 'saved'
			? `Key ${provider.key_preview}`
			: provider.key_source === 'environment'
				? `Key from the environment (${provider.key_preview})`
				: 'No key';

	return (
		<section aria-label={provider.label} className='flex flex-col gap-3 border-b border-border pb-4'>
			<div className='flex flex-wrap items-center gap-2'>
				<div className='flex-1 min-w-0'>
					<div className='font-medium'>{provider.label}</div>
					<div
						className={cn(
							'text-xs',
							provider.key_source === 'none' ? 'text-destructive' : 'text-muted-foreground',
						)}
					>
						{keyText} · {enabledIds.length} of {provider.models.length} models enabled
					</div>
				</div>
				{provider.can_list_models && (
					<Button
						variant='outline'
						size='sm'
						disabled={change.isPending}
						onClick={() => run(() => modelAdminApi.refreshProvider(provider.provider))}
					>
						<RefreshCw className='size-3.5' />
						Refresh models
					</Button>
				)}
				<Button variant='outline' size='sm' onClick={() => setEditingKey((v) => !v)}>
					<KeyRound className='size-3.5' />
					Change key
				</Button>
				<Button
					variant='destructive-soft'
					size='sm'
					aria-label={`Remove ${provider.label}`}
					onClick={() => setConfirmRemove(true)}
				>
					<Trash2 className='size-3.5' />
				</Button>
			</div>

			{editingKey && (
				<form onSubmit={saveKey} className='flex flex-col gap-2 md:flex-row'>
					<div className='flex-1'>
						<Input
							type='password'
							aria-label={`New API key for ${provider.label}`}
							placeholder='New API key'
							autoComplete='off'
							value={newKey}
							onChange={(e) => setNewKey(e.target.value)}
						/>
					</div>
					<Button type='submit' disabled={!newKey.trim() || change.isPending}>
						{change.isPending ? 'Checking…' : 'Save key'}
					</Button>
				</form>
			)}

			{error && <p className='text-sm text-destructive'>{error}</p>}

			{provider.models.length === 0 ? (
				<p className='text-sm text-muted-foreground'>
					{provider.can_list_models
						? 'This key offers no chat models.'
						: 'The models of this provider cannot be listed. Add one by its id below.'}
				</p>
			) : (
				<ul className='flex flex-col'>
					{provider.models.map((model) => (
						<li key={model.id} className='flex items-center gap-3 py-1.5'>
							<input
								type='checkbox'
								id={`model-${provider.provider}-${model.id}`}
								className='size-4 accent-primary'
								checked={model.enabled}
								disabled={change.isPending}
								onChange={() => toggle(model)}
							/>
							<label
								htmlFor={`model-${provider.provider}-${model.id}`}
								className='flex-1 min-w-0 cursor-pointer'
							>
								<span className='text-sm'>{model.name}</span>
								{model.name !== model.id && (
									<span className='ml-2 font-mono text-xs text-muted-foreground'>{model.id}</span>
								)}
							</label>
							<span className='text-xs text-muted-foreground whitespace-nowrap'>{limitsOf(model)}</span>
							{model.custom && (
								<button
									type='button'
									aria-label={`Remove ${model.id}`}
									className='text-muted-foreground hover:text-destructive'
									onClick={() =>
										run(() =>
											modelAdminApi.changeProvider(provider.provider, {
												remove_models: [model.id],
											}),
										)
									}
								>
									<X className='size-3.5' />
								</button>
							)}
						</li>
					))}
				</ul>
			)}

			<form onSubmit={addModel} className='flex gap-2'>
				<div className='flex-1'>
					<Input
						aria-label={`Model id to add to ${provider.label}`}
						placeholder='Add a model by its id, if it is not listed'
						value={modelId}
						onChange={(e) => setModelId(e.target.value)}
					/>
				</div>
				<Button type='submit' variant='outline' disabled={!modelId.trim() || change.isPending}>
					Add model
				</Button>
			</form>

			<AlertDialog open={confirmRemove} onOpenChange={setConfirmRemove}>
				<AlertDialogContent>
					<AlertDialogHeader>
						<AlertDialogTitle>Remove {provider.label}?</AlertDialogTitle>
						<AlertDialogDescription>
							Its saved key and its list of models are deleted, and its models disappear from every
							chat. Conversations are kept.
						</AlertDialogDescription>
					</AlertDialogHeader>
					<AlertDialogFooter>
						<AlertDialogCancel>Cancel</AlertDialogCancel>
						<AlertDialogAction
							onClick={() => run(() => modelAdminApi.removeProvider(provider.provider))}
						>
							Remove
						</AlertDialogAction>
					</AlertDialogFooter>
				</AlertDialogContent>
			</AlertDialog>
		</section>
	);
}

// ── Default models ──────────────────────────────────────────────────

const JOBS: { field: 'title_model' | 'summary_model' | 'memory_model'; label: string; hint: string }[] = [
	{ field: 'title_model', label: 'Titles', hint: 'Names chats and schema projects.' },
	{ field: 'summary_model', label: 'Summaries', hint: 'Shortens long conversations.' },
	{ field: 'memory_model', label: 'Memory', hint: 'Picks out facts worth remembering.' },
];

function ModelSelect({
	id,
	value,
	models,
	emptyLabel,
	disabled,
	onChange,
}: {
	id: string;
	value: string;
	models: EnabledModel[];
	emptyLabel: string;
	disabled?: boolean;
	onChange: (value: string) => void;
}) {
	return (
		<select
			id={id}
			className={selectClass}
			value={value}
			disabled={disabled}
			onChange={(e) => onChange(e.target.value)}
		>
			<option value=''>{emptyLabel}</option>
			{models.map((m) => (
				<option key={m.id} value={m.id}>
					{m.name} ({m.provider_label})
				</option>
			))}
		</select>
	);
}

function DefaultModels({ state, change }: { state: ModelAdminState; change: Change }) {
	const [error, setError] = useState<string | null>(null);
	const { settings, enabled_models: models } = state;
	const nothingEnabled = models.length === 0;

	const save = async (defaults: Partial<ModelDefaults>) => {
		setError(null);
		try {
			await change.mutateAsync(() => modelAdminApi.saveDefaults(defaults));
		} catch (e) {
			setError(errorMessage(e));
		}
	};

	const firstEnabled = models.find((m) => m.id === state.default_model);
	const chatFallback = firstEnabled
		? `First enabled model (${firstEnabled.name})`
		: 'First enabled model';

	return (
		<SettingsCard
			title='Default models'
			titleSize='lg'
			description='What a new chat starts on, and what runs the work nobody picks a model for.'
		>
			{nothingEnabled && (
				<p className='text-sm text-muted-foreground'>Enable at least one model above first.</p>
			)}

			<div className='flex flex-col gap-1.5'>
				<label htmlFor='default-chat-model' className='text-sm font-medium'>
					Chat model
				</label>
				<ModelSelect
					id='default-chat-model'
					value={settings.chat_model}
					models={models}
					emptyLabel={chatFallback}
					disabled={nothingEnabled || change.isPending}
					onChange={(value) => save({ chat_model: value })}
				/>
				<p className='text-xs text-muted-foreground'>
					People can pick another enabled model in a chat.
				</p>
			</div>

			<fieldset className='flex flex-col gap-2'>
				<legend className='text-sm font-medium'>Background model</legend>
				<p className='text-xs text-muted-foreground'>
					Titles, summaries and memory. A small, cheap model is usually enough.
				</p>
				<div className='flex flex-wrap gap-4 text-sm'>
					{(
						[
							['single', 'One model for all of them'],
							['per_job', 'A model for each'],
						] as [BackgroundMode, string][]
					).map(([mode, label]) => (
						<label key={mode} className='flex items-center gap-2 cursor-pointer'>
							<input
								type='radio'
								name='background-mode'
								className='accent-primary'
								checked={settings.background_mode === mode}
								disabled={change.isPending}
								onChange={() => save({ background_mode: mode })}
							/>
							{label}
						</label>
					))}
				</div>

				{settings.background_mode === 'single' ? (
					<ModelSelect
						id='background-model'
						value={settings.background_model}
						models={models}
						emptyLabel='Same as the chat model'
						disabled={nothingEnabled || change.isPending}
						onChange={(value) => save({ background_model: value })}
					/>
				) : (
					<div className='flex flex-col gap-3'>
						{JOBS.map((job) => (
							<div key={job.field} className='flex flex-col gap-1 md:flex-row md:items-center md:gap-3'>
								<label htmlFor={`background-${job.field}`} className='md:w-40'>
									<span className='text-sm'>{job.label}</span>
									<span className='block text-xs text-muted-foreground'>{job.hint}</span>
								</label>
								<div className='flex-1'>
									<ModelSelect
										id={`background-${job.field}`}
										value={settings[job.field]}
										models={models}
										emptyLabel='Same as the chat model'
										disabled={nothingEnabled || change.isPending}
										onChange={(value) => save({ [job.field]: value })}
									/>
								</div>
							</div>
						))}
					</div>
				)}
			</fieldset>

			{error && <p className='text-sm text-destructive'>{error}</p>}
		</SettingsCard>
	);
}

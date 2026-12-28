import { useState } from 'react';
import { useIsMutating, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { KeyRound, Plus, RefreshCw, Trash2, X } from 'lucide-react';
import type { UseMutationResult } from '@tanstack/react-query';
import type {
	AdminModel,
	AdminProvider,
	BackgroundMode,
	EmbeddingChoice,
	EmbeddingState,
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
import { MEMORIES_QUERY_KEY } from '@/queries/use-memories';
import { MODELS_QUERY_KEY } from '@/queries/use-models-query';

export const MODEL_ADMIN_QUERY_KEY = ['model-admin'] as const;
const MODEL_ADMIN_MUTATION_KEY = ['model-admin', 'change'] as const;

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
		// A refetch landing after a change's answer would put older data back.
		refetchOnWindowFocus: false,
	});
	const mutation = useMutation({
		mutationKey: MODEL_ADMIN_MUTATION_KEY,
		mutationFn: (call: () => Promise<ModelAdminState>) => call(),
		onSuccess: (state) => {
			queryClient.setQueryData(MODEL_ADMIN_QUERY_KEY, state);
			queryClient.invalidateQueries({ queryKey: MODELS_QUERY_KEY });
			// Turning memory on or off changes what the Memory page says.
			queryClient.invalidateQueries({ queryKey: MEMORIES_QUERY_KEY });
		},
	});
	// True while any change is on its way, not only the latest one, so two
	// changes never overlap and their answers cannot arrive out of order.
	const busy = useIsMutating({ mutationKey: MODEL_ADMIN_MUTATION_KEY }) > 0;
	return { query, mutation, busy };
}

interface Change {
	mutateAsync: UseMutationResult<ModelAdminState, Error, () => Promise<ModelAdminState>>['mutateAsync'];
	busy: boolean;
}

/** Password managers fill a password field unless told it holds a new secret. */
const keyFieldProps = {
	type: 'password',
	autoComplete: 'new-password',
	'data-1p-ignore': true,
	'data-lpignore': 'true',
} as const;

export function SettingsModels() {
	const session = useSession();
	const isAdmin = session.data?.user.isAdmin === true;

	if (session.isPending) {
		return <Skeleton className='h-40 w-full rounded-xl' />;
	}
	if (session.isError) {
		return (
			<SettingsCard title='Models' titleSize='lg'>
				<p className='text-sm text-destructive'>Your account could not be loaded.</p>
				<Button variant='outline' className='self-start' onClick={() => session.refetch()}>
					Try again
				</Button>
			</SettingsCard>
		);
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
	const { query, mutation, busy } = useModelAdmin();
	const state = query.data;
	const change: Change = { mutateAsync: mutation.mutateAsync, busy };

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
					<ProviderSection
						key={provider.provider}
						provider={provider}
						keyInEnvironment={
							state.available_providers.find((p) => p.provider === provider.provider)
								?.key_in_environment === true
						}
						change={change}
					/>
				))}
				<AddProvider state={state} change={change} />
			</SettingsCard>

			<DefaultModels state={state} change={change} />

			<MemoryEmbedding
				// A saved choice starts the form again from what the server now holds.
				key={`${state.embedding.provider}:${state.embedding.model}:${state.embedding.same_key}`}
				embedding={state.embedding}
				change={change}
			/>
		</>
	);
}

// ── Adding a provider ───────────────────────────────────────────────

function AddProvider({ state, change }: { state: ModelAdminState; change: Change }) {
	const choices = state.available_providers.filter((p) => !p.added);
	const [provider, setProvider] = useState('');
	const [apiKey, setApiKey] = useState('');
	const [error, setError] = useState<string | null>(null);
	const [adding, setAdding] = useState(false);

	if (choices.length === 0) {
		return null;
	}
	const chosen = choices.find((p) => p.provider === provider);
	const canAdd = !!chosen && (!!apiKey.trim() || chosen.key_in_environment) && !change.busy;

	const add = async (event: React.FormEvent) => {
		event.preventDefault();
		if (!chosen) return;
		setError(null);
		setAdding(true);
		try {
			await change.mutateAsync(() => modelAdminApi.addProvider(chosen.provider, apiKey.trim()));
			setProvider('');
			setApiKey('');
		} catch (e) {
			setError(errorMessage(e));
		} finally {
			setAdding(false);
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
						{...keyFieldProps}
						aria-label='API key'
						placeholder={
							chosen?.key_in_environment ? 'Leave empty to use the key from the environment' : 'API key'
						}
						value={apiKey}
						onChange={(e) => setApiKey(e.target.value)}
					/>
				</div>
				<Button type='submit' disabled={!canAdd}>
					<Plus className='size-4' />
					{adding ? 'Checking…' : 'Add'}
				</Button>
			</div>
			<p className='text-xs text-muted-foreground'>
				{chosen && !chosen.can_list_models
					? 'This provider cannot be asked for its models, so the key is first used when someone chats.'
					: 'The key is checked with the provider before it is saved.'}{' '}
				It is stored encrypted and never shown again.
			</p>
			{error && <p className='text-sm text-destructive'>{error}</p>}
		</form>
	);
}

// ── One provider and its models ─────────────────────────────────────

function ProviderSection({
	provider,
	keyInEnvironment,
	change,
}: {
	provider: AdminProvider;
	keyInEnvironment: boolean;
	change: Change;
}) {
	const [error, setError] = useState<string | null>(null);
	const [editingKey, setEditingKey] = useState(false);
	const [newKey, setNewKey] = useState('');
	const [modelId, setModelId] = useState('');
	const [confirmRemove, setConfirmRemove] = useState(false);
	const [savingKey, setSavingKey] = useState(false);

	const closeKeyForm = () => {
		setEditingKey(false);
		setNewKey('');
	};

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
		setSavingKey(true);
		if (await run(() => modelAdminApi.changeProvider(provider.provider, { api_key: newKey.trim() }))) {
			closeKeyForm();
		}
		setSavingKey(false);
	};

	const useEnvironmentKey = async () => {
		setSavingKey(true);
		if (await run(() => modelAdminApi.changeProvider(provider.provider, { api_key: '' }))) {
			closeKeyForm();
		}
		setSavingKey(false);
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
						disabled={change.busy}
						onClick={() => run(() => modelAdminApi.refreshProvider(provider.provider))}
					>
						<RefreshCw className='size-3.5' />
						Refresh models
					</Button>
				)}
				<Button
					variant='outline'
					size='sm'
					disabled={change.busy}
					onClick={() => (editingKey ? closeKeyForm() : setEditingKey(true))}
				>
					<KeyRound className='size-3.5' />
					Change key
				</Button>
				<Button
					variant='destructive-soft'
					size='sm'
					aria-label={`Remove ${provider.label}`}
					disabled={change.busy}
					onClick={() => setConfirmRemove(true)}
				>
					<Trash2 className='size-3.5' />
				</Button>
			</div>

			{editingKey && (
				<form onSubmit={saveKey} className='flex flex-col gap-2 md:flex-row'>
					<div className='flex-1'>
						<Input
							{...keyFieldProps}
							aria-label={`New API key for ${provider.label}`}
							placeholder='New API key'
							value={newKey}
							onChange={(e) => setNewKey(e.target.value)}
						/>
					</div>
					<Button type='submit' disabled={!newKey.trim() || change.busy}>
						{savingKey ? 'Checking…' : 'Save key'}
					</Button>
					{provider.key_source === 'saved' && keyInEnvironment && (
						<Button type='button' variant='outline' disabled={change.busy} onClick={useEnvironmentKey}>
							Use the key from the environment
						</Button>
					)}
				</form>
			)}

			{error && <p className='text-sm text-destructive'>{error}</p>}
			{!provider.installed && (
				<p className='text-sm text-destructive'>
					The package for this provider is not installed on the server, so its models cannot be
					used.
				</p>
			)}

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
								disabled={change.busy}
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
									className='text-muted-foreground hover:text-destructive disabled:opacity-50'
									disabled={change.busy}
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
				<Button type='submit' variant='outline' disabled={!modelId.trim() || change.busy}>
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
							disabled={change.busy}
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

	// With no chat model chosen the server uses the first enabled one.
	const chatFallback = models.length
		? `First enabled model (${models[0].name})`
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
					disabled={nothingEnabled || change.busy}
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
								disabled={change.busy}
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
						disabled={nothingEnabled || change.busy}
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
										disabled={nothingEnabled || change.busy}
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

// ── The embedding model behind memory ───────────────────────────────

function MemoryEmbedding({ embedding, change }: { embedding: EmbeddingState; change: Change }) {
	const [provider, setProvider] = useState(embedding.provider);
	const [model, setModel] = useState(embedding.model);
	const [sameKey, setSameKey] = useState(embedding.same_key);
	const [apiKey, setApiKey] = useState('');
	const [listed, setListed] = useState<{ id: string; name: string }[]>([]);
	const [listing, setListing] = useState(false);
	const [saving, setSaving] = useState(false);
	const [error, setError] = useState<string | null>(null);
	const [saved, setSaved] = useState(false);

	const chosen = embedding.providers.find((p) => p.provider === provider);
	const canShareKey = chosen?.has_provider_key === true;
	const useSameKey = sameKey && canShareKey;
	// A key already saved for this provider is kept when none is typed.
	const hasOwnKey = embedding.key_source === 'own' && embedding.provider === provider;
	const hasKey = useSameKey || !!apiKey.trim() || hasOwnKey;
	const choice: EmbeddingChoice = {
		provider,
		model: model.trim(),
		same_key: useSameKey,
		...(!useSameKey && apiKey.trim() ? { api_key: apiKey.trim() } : {}),
	};

	const pickProvider = (value: string) => {
		setProvider(value);
		setModel(value === embedding.provider ? embedding.model : '');
		setListed([]);
		setApiKey('');
		setError(null);
		setSaved(false);
	};

	const listModels = async () => {
		setError(null);
		setListing(true);
		try {
			const res = await modelAdminApi.listEmbeddingModels(choice);
			setListed(res.models);
			if (res.models.length === 0) setError('This key offers no embedding models.');
		} catch (e) {
			setError(errorMessage(e));
		} finally {
			setListing(false);
		}
	};

	const save = async (next: EmbeddingChoice) => {
		setError(null);
		setSaved(false);
		setSaving(true);
		try {
			await change.mutateAsync(() => modelAdminApi.saveEmbedding(next));
			setApiKey('');
			setSaved(true);
		} catch (e) {
			setError(errorMessage(e));
		} finally {
			setSaving(false);
		}
	};

	const submit = (event: React.FormEvent) => {
		event.preventDefault();
		save(choice);
	};

	const status = embedding.enabled
		? `Memory is on, using ${embedding.model}.`
		: embedding.provider
			? 'Memory is off: the chosen provider has no API key.'
			: 'Memory is off. Everything else works without it.';

	return (
		<SettingsCard
			title='Memory'
			titleSize='lg'
			description='Long-term memory finds what to recall with an embedding model. Choose one to turn memory on.'
		>
			<p role='status' className={cn('text-sm', embedding.enabled ? 'text-foreground' : 'text-amber-600')}>
				{status}
			</p>
			{embedding.locked_to && (
				<p className='text-xs text-muted-foreground'>
					Memories are stored with <span className='font-mono'>{embedding.locked_to}</span>. Another
					model could not read them, so the model cannot be changed while memories exist.
				</p>
			)}

			<form onSubmit={submit} className='flex flex-col gap-3'>
				<div className='flex flex-col gap-1.5'>
					<label htmlFor='embedding-provider' className='text-sm font-medium'>
						Embedding provider
					</label>
					<select
						id='embedding-provider'
						className={selectClass}
						value={provider}
						disabled={change.busy}
						onChange={(e) => pickProvider(e.target.value)}
					>
						<option value=''>None (memory off)</option>
						{embedding.providers.map((p) => (
							<option key={p.provider} value={p.provider}>
								{p.label}
							</option>
						))}
					</select>
				</div>

				{provider && (
					<>
						<label className='flex items-start gap-2 text-sm'>
							<input
								type='checkbox'
								className='mt-0.5 size-4 accent-primary'
								checked={useSameKey}
								disabled={!canShareKey || change.busy}
								onChange={(e) => {
									setSameKey(e.target.checked);
									setListed([]);
								}}
							/>
							<span>
								Use the same API key as the chat provider
								{!canShareKey && (
									<span className='block text-xs text-muted-foreground'>
										{chosen?.label} has not been added as a provider above, so it needs a key here.
									</span>
								)}
							</span>
						</label>

						{!useSameKey && (
							<Input
								{...keyFieldProps}
								aria-label='Embedding API key'
								placeholder={hasOwnKey ? `Saved key ${embedding.key_preview}. Type to replace it` : 'API key'}
								value={apiKey}
								onChange={(e) => setApiKey(e.target.value)}
							/>
						)}

						<div className='flex flex-col gap-1.5'>
							<label htmlFor='embedding-model' className='text-sm font-medium'>
								Embedding model
							</label>
							<div className='flex gap-2'>
								<div className='flex-1'>
									<Input
										id='embedding-model'
										list='embedding-model-choices'
										placeholder='Model id'
										value={model}
										disabled={change.busy}
										onChange={(e) => {
											setModel(e.target.value);
											setSaved(false);
										}}
									/>
									<datalist id='embedding-model-choices'>
										{listed.map((m) => (
											<option key={m.id} value={m.id}>
												{m.name}
											</option>
										))}
									</datalist>
								</div>
								<Button
									type='button'
									variant='outline'
									disabled={!hasKey || listing || change.busy}
									onClick={listModels}
								>
									{listing ? 'Listing…' : 'List models'}
								</Button>
							</div>
							{listed.length > 0 && (
								<ul aria-label='Embedding models offered' className='flex flex-wrap gap-1.5'>
									{listed.map((m) => (
										<li key={m.id}>
											<button
												type='button'
												className={cn(
													'rounded-md border border-border px-2 py-0.5 font-mono text-xs',
													m.id === model ? 'bg-accent' : 'hover:bg-accent',
												)}
												onClick={() => {
													setModel(m.id);
													setSaved(false);
												}}
											>
												{m.id}
											</button>
										</li>
									))}
								</ul>
							)}
							<p className='text-xs text-muted-foreground'>
								The model is tried before it is saved. It has to produce vectors of{' '}
								{embedding.dimensions} numbers; a model that cannot is rejected.
							</p>
						</div>
					</>
				)}

				{error && (
					<p role='alert' className='text-sm text-destructive'>
						{error}
					</p>
				)}
				{saved && !error && <p className='text-sm text-muted-foreground'>Saved.</p>}

				<div className='flex gap-2'>
					{provider ? (
						<Button type='submit' disabled={!model.trim() || !hasKey || change.busy}>
							{saving ? 'Checking…' : 'Save'}
						</Button>
					) : (
						embedding.provider && (
							<Button
								type='button'
								variant='outline'
								disabled={change.busy}
								onClick={() => save({ provider: '' })}
							>
								{saving ? 'Saving…' : 'Turn memory off'}
							</Button>
						)
					)}
				</div>
			</form>
		</SettingsCard>
	);
}

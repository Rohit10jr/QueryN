import { Sparkles, Check, ChevronDown } from 'lucide-react';
import type { ChatModel } from '@/queries/use-models-query';
import {
	DropdownMenu,
	DropdownMenuContent,
	DropdownMenuItem,
	DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { cn } from '@/lib/utils';

// The models a user can pick come from GET /api/models/: an admin enables
// them, and nothing here names one.

// ── localStorage persistence ──────────────────────────────────────────
// Model choice is treated as a personal preference (like ChatGPT's model
// switcher), so it persists across navigations and reloads.

const MODEL_STORAGE_KEY = 'chat.model';

export function getStoredModel(): string | null {
	try {
		return localStorage.getItem(MODEL_STORAGE_KEY);
	} catch {
		// localStorage unavailable (private mode, etc.).
		return null;
	}
}

export function persistModel(modelId: string): void {
	try {
		localStorage.setItem(MODEL_STORAGE_KEY, modelId);
	} catch {
		// ignore
	}
}

/**
 * The model to use: the user's saved pick if it is still enabled, else the
 * installation's default, else the first enabled model. Null when none is.
 */
export function pickModel(
	models: ChatModel[],
	defaultId: string | null,
	stored: string | null,
): string | null {
	const ids = models.map((m) => m.id);
	if (stored && ids.includes(stored)) return stored;
	// A pick saved before ids carried the provider is the bare model id.
	const legacy = stored ? models.find((m) => m.model === stored) : undefined;
	if (legacy) return legacy.id;
	if (defaultId && ids.includes(defaultId)) return defaultId;
	return ids[0] ?? null;
}

function formatTokens(count: number): string {
	if (count >= 1_000_000) return `${+(count / 1_000_000).toFixed(1)}M`;
	if (count >= 1_000) return `${Math.round(count / 1_000)}K`;
	return String(count);
}

function hintFor(model: ChatModel, isDefault: boolean): string {
	const parts = [model.provider_label];
	if (model.context_window) parts.push(`${formatTokens(model.context_window)} context`);
	if (isDefault) parts.push('default');
	return parts.join(' · ');
}

interface ModelPickerProps {
	models: ChatModel[];
	/** The installation's default model, marked in the list. */
	defaultId: string | null;
	value: string | null;
	onChange: (modelId: string) => void;
	disabled?: boolean;
	/** True while the list is being fetched. */
	loading?: boolean;
	/** True when the list could not be fetched. */
	failed?: boolean;
}

export function ModelPicker({
	models,
	defaultId,
	value,
	onChange,
	disabled,
	loading,
	failed,
}: ModelPickerProps) {
	const selected = models.find((m) => m.id === value);
	const empty = models.length === 0;
	const label =
		selected?.name ??
		(loading ? 'Loading models…' : failed ? 'Models unavailable' : 'No model set up');

	return (
		<DropdownMenu>
			<DropdownMenuTrigger asChild disabled={disabled || empty}>
				<button
					type='button'
					aria-label='Model'
					className={cn(
						'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium',
						'border border-border bg-background hover:bg-sidebar-accent transition-colors',
						'disabled:opacity-50 disabled:cursor-not-allowed',
					)}
				>
					<Sparkles className='size-3.5 shrink-0' />
					<span className='truncate max-w-[140px]'>{label}</span>
					<ChevronDown className='size-3 opacity-60' />
				</button>
			</DropdownMenuTrigger>

			<DropdownMenuContent align='start' className='min-w-[260px]'>
				{models.map((m) => (
					<DropdownMenuItem
						key={m.id}
						onSelect={() => onChange(m.id)}
						className='flex items-center gap-2'
					>
						<Sparkles className='size-4 shrink-0 text-muted-foreground' />
						<div className='flex-1 min-w-0'>
							<div className='font-medium truncate'>{m.name}</div>
							<div className='text-[10px] text-muted-foreground'>
								{hintFor(m, m.id === defaultId)}
							</div>
						</div>
						{m.id === value && <Check className='size-4 shrink-0' />}
					</DropdownMenuItem>
				))}
			</DropdownMenuContent>
		</DropdownMenu>
	);
}

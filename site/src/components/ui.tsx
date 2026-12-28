import type { AnchorHTMLAttributes, ReactNode } from 'react';

type ButtonProps = AnchorHTMLAttributes<HTMLAnchorElement> & {
	variant?: 'primary' | 'outline';
	size?: 'md' | 'lg';
};

/** A link that looks like the app's buttons. */
export function ButtonLink({ variant = 'primary', size = 'md', className = '', ...props }: ButtonProps) {
	const look =
		variant === 'primary'
			? 'bg-primary text-primary-foreground hover:opacity-90'
			: 'border border-border bg-card text-foreground hover:bg-muted';
	const box = size === 'lg' ? 'h-11 px-5 text-[15px]' : 'h-9 px-3.5 text-sm';
	return (
		<a
			className={`inline-flex items-center justify-center gap-2 rounded-lg font-medium whitespace-nowrap transition ${look} ${box} ${className}`}
			{...props}
		/>
	);
}

/** A page section with the same side gutters and width everywhere. */
export function Section({
	id,
	title,
	lead,
	children,
}: {
	id?: string;
	title: string;
	lead?: string;
	children: ReactNode;
}) {
	return (
		<section id={id} className="mx-auto w-full max-w-6xl px-5 py-16 sm:py-20">
			<div className="mb-10 max-w-2xl">
				<h2 className="text-3xl font-medium tracking-tight sm:text-4xl">{title}</h2>
				{lead ? <p className="mt-4 text-lg leading-relaxed text-muted-foreground">{lead}</p> : null}
			</div>
			{children}
		</section>
	);
}

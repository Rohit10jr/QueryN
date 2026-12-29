import type { AnchorHTMLAttributes, ReactNode } from 'react';

import { Reveal } from './reveal';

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
	const box = size === 'lg' ? 'h-11 px-5 text-base' : 'h-9 px-4 text-sm';
	return (
		<a
			className={`inline-flex items-center justify-center gap-2 rounded-lg font-medium whitespace-nowrap transition ${look} ${box} ${className}`}
			{...props}
		/>
	);
}

/** A section's heading and the line under it. */
export function SectionHead({ title, lead }: { title: string; lead?: string }) {
	return (
		<Reveal className="max-w-2xl">
			<h2 className="heading-4">{title}</h2>
			{lead ? <p className="mt-3 text-base text-muted-foreground">{lead}</p> : null}
		</Reveal>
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
		<section id={id} className="wrap section">
			<SectionHead title={title} lead={lead} />
			<div className="mt-10">{children}</div>
		</section>
	);
}

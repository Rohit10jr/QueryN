import { useEffect, useRef, useState } from 'react';
import type { ComponentPropsWithRef, ElementType, ReactNode } from 'react';

/**
 * Fades and lifts its children into place once, the first time they scroll
 * into view. Blocks side by side pass a growing `delay` so they arrive in turn.
 * `quiet` is for small cards: a shorter rise and a quicker settle, so a row of
 * them does not compete with the large block above it.
 *
 * Nothing is hidden unless scripts run: the hidden state in styles.css applies
 * only under the `js` class that the page's first script sets.
 */
export function Reveal({
	as = 'div',
	delay = 0,
	quiet = false,
	className = '',
	children,
	...rest
}: {
	as?: 'div' | 'article' | 'li';
	delay?: number;
	quiet?: boolean;
	className?: string;
	children: ReactNode;
	id?: string;
}) {
	// One loose type for the three tags it can be; each takes the same props here.
	const Tag = as as ElementType<ComponentPropsWithRef<'div'>>;
	const ref = useRef<HTMLDivElement>(null);
	const [shown, setShown] = useState(false);

	useEffect(() => {
		const node = ref.current;
		if (!node) return;
		const observer = new IntersectionObserver(
			([entry]) => {
				// Also shown when it is already above the screen: someone who
				// jumped down the page must not find blanks when scrolling back up.
				if (entry.isIntersecting || entry.boundingClientRect.top < 0) {
					setShown(true);
					observer.disconnect();
				}
			},
			{ rootMargin: '0px 0px -10% 0px' },
		);
		observer.observe(node);
		return () => observer.disconnect();
	}, []);

	return (
		<Tag
			ref={ref}
			className={`reveal ${quiet ? 'reveal-quiet' : ''} ${className}`}
			data-in={shown}
			style={delay ? { transitionDelay: `${delay}ms` } : undefined}
			{...rest}
		>
			{children}
		</Tag>
	);
}

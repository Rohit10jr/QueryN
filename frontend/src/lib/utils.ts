import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';
import type { ClassValue } from 'clsx';

export function cn(...inputs: Array<ClassValue>) {
	return twMerge(clsx(inputs));
}

/** Add tailwind classes to hide/show an element based on a condition by changing the opacity and visibility */
export function hideIf(condition: boolean): string {
	return condition ? 'opacity-0 invisible' : 'opacity-100 visible';
}

export function capitalize(str: string): string {
	return str.charAt(0).toUpperCase() + str.slice(1);
}

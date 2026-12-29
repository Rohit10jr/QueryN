import { fileURLToPath } from 'node:url';

import tailwindcss from '@tailwindcss/vite';
import viteReact from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

const page = (name: string) => fileURLToPath(new URL(name, import.meta.url));

// The public site: static pages, built to `dist/`.
export default defineConfig({
	plugins: [viteReact(), tailwindcss()],
	build: {
		rollupOptions: {
			// Vercel serves 404.html for any address that does not exist.
			input: { home: page('index.html'), login: page('login.html'), notFound: page('404.html') },
		},
	},
});

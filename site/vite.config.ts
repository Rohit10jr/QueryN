import { fileURLToPath } from 'node:url';

import tailwindcss from '@tailwindcss/vite';
import viteReact from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

const page = (name: string) => fileURLToPath(new URL(name, import.meta.url));

// The public site: two static pages, built to `dist/`.
export default defineConfig({
	plugins: [viteReact(), tailwindcss()],
	build: {
		rollupOptions: {
			input: { home: page('index.html'), login: page('login.html') },
		},
	},
});

import tailwindcss from '@tailwindcss/vite';
import viteReact from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// The public site: one static page, built to `dist/`.
export default defineConfig({
	plugins: [viteReact(), tailwindcss()],
});

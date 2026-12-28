# QueryN site

The public page that shows what QueryN does. It is a static page: it has no
backend and does not run the app.

```bash
cd site
npm install
npm run dev        # http://localhost:3100
npm run build      # type-checks, then writes dist/
```

The colours and radius in `src/styles.css` are copied from the app
(`frontend/src/styles.css`). Change both together.

## Deploying on Vercel

Create a Vercel project from this repository and set its **Root Directory** to
`site`. Vercel detects Vite; the build command is `npm run build` and the output
folder is `dist`.

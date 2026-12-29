# QueryN site

The public site that shows what QueryN does. It is static: it has no backend
and does not run the app. It has three pages: the home page, a page that says
sign-in is off, which is where "Get started" leads, and `404.html`, which
Vercel shows for any address that does not exist.

```bash
cd site
npm install
npm run dev        # http://localhost:3100
npm run build      # type-checks, then writes dist/
```

The colours and radius in `src/styles.css` are copied from the app
(`frontend/src/styles.css`). Change both together. The site follows the
device's light or dark setting until the visitor uses the switch in the header;
their choice is then kept in the browser.

The font is Geist, kept in `public/fonts/` with its licence (SIL Open Font
License).

## The share picture

`public/og.png` is the picture shown when the site's address is shared. It is a
screenshot of `og.html`, a page that is not part of the built site. To make it
again, run `npm run dev`, open http://localhost:3100/og.html in a window 1200 by
630 pixels and save a screenshot over `public/og.png`.

## Deploying on Vercel

The site is live at https://query-n.vercel.app. Vercel builds it again on every
push to `main`.

To set it up from scratch, create a Vercel project from this repository and set
its **Root Directory** to `site`. Vercel detects Vite; the build command is `npm run build` and the output
folder is `dist`.

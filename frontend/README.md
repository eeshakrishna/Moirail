# Moirail frontend

Next.js (App Router, Cache Components), Tailwind 4, Motion and React Flow.
Every screen reads the FastAPI backend from the browser.

```bash
npm install
npm run dev        # http://localhost:3000
```

Run the backend on `http://localhost:8000` first, or point the app elsewhere with
`NEXT_PUBLIC_API_URL` in `.env.local`. The backend's CORS settings allow `localhost:3000`.

## Layout

| Path | Screen |
|---|---|
| `/` | Archive: case files and their status |
| `/new` | New investigation: drop files or paste text, one chapter each |
| `/stories/[id]` | Report: the contradiction journal and the highlighted manuscript (`j`/`k` to move) |
| `/stories/[id]/analysis` | The wizard's reading: real job stages and counts, polled from `GET /jobs` |
| `/stories/[id]/chapters` | Add, replace and delete chapters |
| `/stories/[id]/graph` | Knowledge graph with a chapter slider |
| `/stories/[id]/coach` | Story Coach style prompts and profile |
| `/stories/[id]/stats` | Progress charts |

The wizard is an original pixel sprite: `src/components/wizard/frames.ts` holds its frames
as rows of palette keys, and `Wizard.tsx` animates them (it stays still under
`prefers-reduced-motion`). Pixel icons are 9×9 grids in `src/components/PixelIcon.tsx`.

Lint with `npx eslint src`. On Node older than 20.12 the default formatter crashes;
add `--format json` to see the results.

# Legislative UI (issue #8)

React 19, Lucide icons, CSS and esbuild live in `ui/`. Hash routes and relative assets work under a repository subdirectory. Use Node 24 or later.

## Local development

From the repository root:

```sh
cd ui
npm ci
npm test
npm run build -- --demo
```

Open `ui/dist/index.html` in a browser. Rebuild after edits. The demo embeds examples adapted from contracts 3, 4, 4a, 6 and 7. These are incomplete UI test cases, never legal evidence, training data or benchmark results. Open Propuneri, switch to Propuneri publice, choose the example, then select revision 1 and the Verificări automate tab. Open Legi and search for "gravă" to see the version history. The editorial hero uses the three original, locally bundled Wikimedia Commons photographs; see `ui/src/photos/README.md` for credits. No image CDN or external font is needed. The demo disables publishing.

The register filters and sorts the loaded page only; workflow choices come from the returned status field, not inferred voting outcomes. Detail tabs display the selected revision, parser provenance, review evidence, and affected provision IDs only when the backend reports them. Undated review references are not linked to a current version of the law. Risk scores are not percentages or legal verdicts.

## Identity

The look draws on Moldovan folk art: the grapevine, the wheat ear, cross-stitch embroidery and the martisor cord. Every drawing is original and lives in `ui/src/identity/`; `python src/identity/generate.py` (run from `ui/`) draws them again.

| File | Where |
|---|---|
| `mark-spic.svg` | The OpenLex mark: a wheat ear, on a linen-coloured plate in the menu |
| `vita-meniu.svg` | One grapevine across the black menu bar, branches going up and down |
| `vita-filigran.svg` | A line drawing of a leaf and a bunch, faint beside page titles and behind the dossier summary |
| `pomul-vietii-filigran.svg` | A tree of life made of vine, faint behind the version history |
| `snur-martisor.svg` | The red and white cord joining the dossier steps that are done |
| `chenar.svg`, `spic-cusut.svg` | The cross-stitched border and wheat ear of the footer |

Rules: drawings are CSS backgrounds, never `<img>` (the tests check that the page has none). Watermarks sit behind text at about 10% opacity; everything in the menu bar sits on solid black with a black halo, so it stays readable over the vine. State colours keep their meaning: red is risk, green is done. No state symbols (coat of arms, flag, Parliament or wine-brand logos): OpenLex is not an official site.

## API and Pages

Generate the public export on a checkout that supports `uv run coliziune ops export`.
From `ui/`, point the build at the resulting directory:

```sh
UI_API_ORIGIN=https://your-tunnel.example UI_EXPORT=../public-export npm run build
python3 -m http.server 8098 --bind 127.0.0.1 --directory dist
```

`UI_EXPORT` copies the directory into `dist/export`. Alternatively, set `UI_EXPORT_BASE` to the URL or relative path of an independently hosted export. The directory starts with `index.json` and serves files such as `bills.json`, `proposals.json`, `bills/{id}.json`, `change-sets/{id}.json`, `change-sets/{id}/render.json`, `change-sets/{id}/reviews.json`, and `reviews/{id}.json`. The UI pages the exported lists locally, shows the export timestamp, and requires the live API for earlier change-set revisions, provisions, history, and search.

Set Pages source to GitHub Actions and configure the same repository variables. The workflow tests PRs and deploys the production build from main when configured. A local export directory must exist during the build. Use public data for anything deployed to Pages.

`UI_API_ORIGIN` is an HTTPS origin without a path or trailing slash. The client adds `/api/v1`. Allow the Pages origin and the `ngrok-skip-browser-warning`, `Authorization`, and `Content-Type` request headers in CORS. Expose `Retry-After` so the UI can display the wait time on a 429. The client falls back on transport failures, HTML tunnel responses, and server errors. JSON client errors are shown as API responses.

## Data and review workflow

- Live lists page using `page`, `page_size`, and `total`. Their items include `review` summaries and, for manual proposals, an `author` object. Bill documents expose metadata, including whether text exists.
- Proposal and bill detail views load `GET /change-sets/{id}/reviews` for revision-specific review history. They load the selected review and its result from `GET /reviews/{id}`. Superseded analyses remain accessible in the history.
- The editor submits structured edits. The proposal endpoints queue the review with the server's default model. Rejected edits show the affected target, reason, and current version or text when supplied by the server. The client keeps the draft and never automatically retries a write. The personal token stays in memory and is sent only on writes.
- `ui/tests/sample.json` contains labeled synthetic examples in the live API shapes. The tests also exercise the separate static export files and tunnel failure responses.

## Genuine offline live demo

After dependencies, the legal corpus, embedding model and chat model are installed locally, start the real MCP server, real API on port 8000, and review worker. Do not use the fixture-only `--demo` build for this proof. The loopback build uses the real API, full proposal editor, and actual review queue, without the public ngrok tunnel or GitHub Pages. Production builds still require HTTPS.

```sh
cd ui
npm run build -- --local
python3 -m http.server 8098 --bind 127.0.0.1 --directory dist
```

Open `http://127.0.0.1:8098`. For a custom local API port, set `UI_API_ORIGIN=http://127.0.0.1:8001` when building. If CORS origins are restricted, include `http://127.0.0.1:8098` in the API's `CORS_ORIGINS`. Build and load the model before disconnecting Wi-Fi; submit a new proposal after disconnecting and wait for its real local review. Do not publish private data to the static export or public tunnel.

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

## API and Pages

```sh
UI_API_ORIGIN=https://your-tunnel.example UI_EXPORT=public-export.json npm run build
python3 -m http.server 8098 --bind 127.0.0.1 --directory dist
```

Omit either variable if unavailable. Serve the production directory over HTTP. The API origin must be a trusted HTTPS origin without a path or trailing slash. The client adds `/api/v1`. Allow the Pages origin in CORS with GET, POST, OPTIONS, Authorization, Content-Type and ngrok-skip-browser-warning. The personal application token stays in memory until logout or reload. Only writes send it. The server validates it at submission and enforces author permissions. Drafts persist in session storage for this tab. Close the tab to discard unsent edits.

Set Pages source to GitHub Actions and set the same repository variables. `UI_EXPORT` is an optional path relative to ui/ pointing to the public JSON produced by the export job, available at build time. Never include private data. The workflow tests PRs and deploys the production build from main when configured. Rebuild after refreshing the export. The workflow does not produce the nightly data.

## Pending confirmation with workstream 4

- List responses are arrays or `{items, has_next}`, with page numbering starting at 1. Bill details include `documents` and `change_set`. Proposal details use GET change-sets. To link all reviews, return `reviews: [{revision, review_id, status}]` on the latest change set. Contract 9 currently has no review listing endpoint. A single latest_review only exposes one analysis.
- The editor accepts replace, repeal and insert operations. Other parser operations and unparsed instructions require manual transcription. Publishing uses the server's default model. Contract 4a does not specify a model field.
- Static format pending agreement: `{exported_at, routes}` with GET paths including query strings, excluding the API prefix, mapped to JSON responses. See `ui/tests/sample.json`. History entries use half-open validity intervals. Offline search is literal over exported histories only. Each fallback result is individually marked Export static with its export date; later live reads are not marked static. Semantic search requires live API access and is not silently replaced by literal search. No automatic retries for writes.
- Test with real review fixtures when available, then verify through the live tunnel and GitHub Pages before closing #8.

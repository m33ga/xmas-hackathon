# Data pipeline

How OpenLex gets Moldovan laws and draft laws from the official sources, turns them into versioned provisions and keeps the search index current every day. Everything runs on one local machine.

## Goals

- Our own copy of the law, read from the official sources by our own code. No third-party corpus.
- Consolidated text of each code as in force on any date, rebuilt from the official gazette.
- Draft laws filed in Parliament appear in OpenLex the next day, already parsed into changes against the text in force.
- One index for everything: provisions in Postgres, full-text search and pgvector embeddings, updated incrementally.
- Every stage can be re-run from the stored originals.

## Sources

All three were checked on 19 December 2026.

| Source | What it gives | Access | Status |
|---|---|---|---|
| Monitorul Oficial, `monitorul.gov.md` | Every act as published: laws, republished codes, amending laws | Plain HTTP, robots.txt allows all | Used |
| Parliament portal, `parlament.md` | Draft laws: metadata, committees, readings, documents | Plain HTTP JSON API, robots.txt allows it | Used |
| State Register, `legis.md` | Consolidated texts in force | Behind a Cloudflare bot challenge on every path | Not used. We do not evade bot protection. Official data access is requested separately as the production path |

### Monitorul Oficial

- Issue page: `GET /ro/monitor/{issueId}`. Issue ids are not chronological.
- Search: `GET /ro/search?keywords=&min=&max=&from=dd.mm.yyyy&to=dd.mm.yyyy` lists issues and their contents (act titles with number and date). Coverage reaches at least 2009.
- Search pages: 8 issues a page, newest first; `&page=N` gives the next ones and an empty page ends the list. Each result shows the issue number, date, an access label ("Acces limitat" even for issues whose PDF downloads freely) and the contents grouped by part and issuer. Older issues write the contents as `<p>` lines, newer ones as `<div>` and `<h3>`.
- Parts: newer issues also have one PDF per part (`/part/1` ... `/part/3`, plus `/part/contents`); parts not published are greyed out without a link. Part I holds laws, Parliament decisions and decrees, so `gazette sync` keeps Part I when it exists and the whole issue otherwise (older issues have one file).
- PDF viewer: `GET /ro/monitorul/view/pdf/{issueId}[/part/{n}]`. The page script holds the file name (`startDocument`) and folder (`subfolder=<Month><Year>`, the upload month, not the issue date).
- PDF file: `GET /flow/services/view.php?doc={file}&format=pdf&subfolder={folder}/`.
- Text: the PDFs carry a text layer back to 2009, so no OCR is needed. `pdftotext -enc UTF-8` keeps the diacritics. Older issues are typeset in two columns: plain extraction drops or reorders lines, so extraction must be column-aware.
- Legal note: official texts of normative acts are not protected by copyright (Law 139/2010). The gazette's layout is Moldpres's product, so we store the original PDFs for provenance and reproduce only the legal text.

### Parliament portal

- List: `POST /Routing/MakePostRequest` with `{"MethodName":"GetAllMaterialsForPublicPortal","LanguageId":2,"ItemsPerPage":n,"CurrentPage":p, ...filters}`. Returns `TotalItems` and items with `Id`, `Title`, `TypeTitle`, `RegistrationNumber`, `RegistrationDate`, `StatusGroupTitle`, `ResponsibleCommittee`, `Authors`.
- Detail: the same endpoint with `{"MethodName":"GetMaterialDetails","MaterialId":id,"LanguageId":2}`. Returns committees with their reports and opinions, readings and sittings, amendments, adoption number, Monitorul reference and `Documents` (id, title, url).
- Documents: `GET /preview?id={docId}&url={docUrl}&method=GetDocumentContent`. Do not use `GetDocumentContent` through `MakePostRequest`: the server returns the file as text and corrupts every non-text byte.
- Text: the best document is chosen by title: "Act normativ adoptat", then "Proiect de act normativ final", then "format editabil" (a Word file that `/preview` returns as a PDF with a clean text layer), then "versiune integrală" or "Textul integral", then "Textul de bază". The integral texts are often copier scans and need OCR (Tesseract with Romanian) as a fallback. Russian translations are never used.
- Superscripts: the PDF text layer writes them as small digits on the line (art. 190¹ reads "1901"). Extraction restores them from the character size.
- Licence: portal materials are CC BY-SA 4.0. Legal texts themselves are not protected by copyright.

## Stages

```
fetch ─► raw store ─► extract ─► segment ─► parse ─► normalise ─► link ─► consolidate ─► index
```

| Stage | Input | Output |
|---|---|---|
| fetch | Source endpoints | Original files and JSON, stored by sha256 with source URL and retrieval time. Never modified |
| extract | Raw PDF | Plain text with page and column order preserved; OCR only for scans |
| segment | Issue text | One record per act: type, number, date, title, Monitorul reference, text |
| parse | Act text | Tree of units: article, paragraph (alin.), letter (lit.), point (pct.) |
| normalise | Units | Single spelling of ș and ț (cedilla and comma-below), superscripts (`106¹`), dashes, whitespace. Spelling such as î/â is kept as printed; search handles both |
| link | Units | References: "art. 16 alin. (2) din Codul penal" resolved to provision ids |
| consolidate | Base text and amending acts | Dated versions of every provision (see below) |
| index | Provision versions | Rows, full-text vectors and pgvector embeddings |

## Consolidation: rebuilding codes from the gazette

The register cannot be read, so the consolidated text is rebuilt:

1. **Base text.** The last republication of each code in the Monitorul. The Criminal Code was republished in Monitorul Oficial nr. 72-74 of 14 April 2009 (issue id 1510, 82 pages, about 410 article headings found in a first plain extraction).
2. **Amending acts.** Every law published after the base date whose text amends the code, including omnibus laws ("pentru modificarea unor acte normative"). Found by parsing every law in the Monitorul, not by title search, because omnibus titles do not name the codes.
3. **Instruction parser.** Amendments use fixed formulas: "va avea următorul cuprins", "se completează cu", "se abrogă", "textul ... se substituie cu", "după alineatul (X) se completează cu alineatul (X¹)". Rules cover the standard formulas. Anything they cannot parse is flagged for review, never guessed.
4. **Replay.** Instructions are applied in order of entry into force, producing a new version of each affected provision with the act that made it.
5. **Check.** The rebuilt text is compared with independent consolidated snapshots: archived pages of the old register (lex.justice.md, up to 2019, through the Internet Archive) and articles read by hand from legis.md. The match rate is reported as a data-quality metric.

The same instruction parser turns a draft law into a change set. One parser serves both flows.

## Daily jobs

| Job | What it does |
|---|---|
| `sync-gazette` | Lists issues published since the last run, fetches new ones, runs every stage. New amending acts produce new provision versions, and only those are re-embedded |
| `sync-bills` | Pages the bill list until it reaches known items, fetches details of new or changed bills (compared by content hash), downloads new documents, parses change sets against the current consolidated text and queues a review |

Both jobs are idempotent: running them twice changes nothing. Each run writes a log entry with what was read, added and changed, and why anything was skipped.

## Storage

One Postgres database with the `vector` and `unaccent` extensions.

| Table | Holds |
|---|---|
| `source_document` | sha256, source, URL, retrieved_at, path to the original file |
| `act` | id, type, number, adoption date, publication, Monitorul reference, entry into force, title |
| `provision` | Stable provision id, act, parent, ordinal, heading |
| `provision_version` | provision, text, valid_from, valid_to, amending act, content hash |
| `reference` | from provision version, to provision, raw citation text |
| `amendment` | amending act, target provision, operation, new text, parse confidence |
| `bill` | Parliament id, registration number and date, status, committees, authors |
| `bill_document` | bill, title, kind (integral, editable, opinion, report), source document |
| `change_set` | bill, base version date, parsed operations |
| `chunk` | provision version, text, full-text vector, embedding |
| `pipeline_run` | job, started, finished, counts, errors |

### Provision ids

`md/{act}/art-{n}[/alin-{n}][/lit-{x}][/pct-{n}]`, where `{act}` is a short code for the codes (`cp`, `cpp`, `cc`, `cf`) and `{type}-{year}-{number}` otherwise. Superscripts are written with a hyphen: art. 106¹ is `art-106-1`. Ids never change. Text changes create new versions.

## Indexing

- One chunk per paragraph, prefixed with its law, article and heading so the chunk makes sense alone.
- Full-text search uses the `ro_unaccent` configuration (Romanian stemming plus `unaccent`) over text passed through `ro_fold`, which writes â as î, so "pînă" and "până" match. Both are defined in `db/migrations/0001_init.sql`.
- Embeddings come from one fixed multilingual model, independent of the chat model, so swapping chat models never changes retrieval: bge-m3 (1024 dimensions), behind an OpenAI-compatible endpoint.
- Only versions in force are searched by default. Searching as of a date filters on `valid_from` and `valid_to`.
- Vectors are cached by embedding model and chunk text (`embedding_cache`). A corpus rebuild writes every version again and drops its chunks; the next `corpus index --changed-only` then reuses the cached vectors and embeds only text that changed, so search is back within seconds.

## Scope for the hackathon

- Gazette: all laws from 2009, so omnibus amendments are found.
- Consolidated texts: the Criminal Code first, then the Code of Criminal Procedure and the Contravention Code if replay quality holds.
- Bills: all bills on the portal, with change sets parsed for those that amend codes we have consolidated.

## Risks

| Risk | Mitigation |
|---|---|
| Two-column extraction errors in older issues | Column-aware extraction, checked against the independent snapshots |
| Replay errors accumulate over many amendments | Per-article check against snapshots; unparsed instructions are flagged, not guessed |
| Unusual amendment wording | Flag for review; report the share of instructions parsed automatically |
| Source changes its page or API | One test per endpoint; a failing test shows up as a failed run, not a silent gap |
| A source blocks or slows us | Polite crawling: one request at a time, delays, retries with backoff, nothing re-fetched once stored |
| No official consolidated text | Official data access requested from the State Register for production use |

## Open questions

- Which republication or base text to use for each code after the Criminal Code.
- Which Constitutional Court decisions change code text, and how to apply them.
- Whether Russian texts are in scope. Proposed: no.

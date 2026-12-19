# Shared fixtures

Small hand-made samples of each workstream's output, so the others can build against them before the real thing works. See docs/workstreams.md.

| Folder | Owner | Content |
|---|---|---|
| `corpus/` | WS1 | `cp-sample.sql`: 43 Criminal Code provisions (art. 16, 60, 95, 97, 326) with references |
| `changesets/` | WS2 | Change sets (contract 4) as JSON |
| `tools/` | WS3 | Recorded MCP tool responses (contract 5) |
| `reviews/` | WS4 | Review results (contract 7), one per mode |

The smoke golden set lives in `bench/golden/smoke.jsonl` (WS5).

## Change sets (WS2)

| File | Origin | What it exercises |
|---|---|---|
| `bill-363-2026.json` | Real bill 363/2026 on parlament.md ("call-centre" fraud), text from its "format editabil" document | Insert of a new article (art. 190¹), insert of a paragraph with a superscript (art. 284 alin. (2¹)), replace (alin. (3)), insert at the end (alin. (4)) |
| `manual-cp-326-penalty-cut.json` | Manual proposal (illustrative text) | Criminal Code penalty change: art. 326 alin. (1) with a maximum of 5 years, for the art. 16 category and art. 60 limitation checks |
| `manual-cp-broken-reference.json` | Manual proposal (illustrative text) | Broken references: the new art. 326 alin. (4) cites alin. (7) of the same article and art. 190², neither of which exists |

Notes:

- `base_date` is 2026-12-19 for all three. Manual proposals use the placeholder author `00000000-0000-4000-8000-000000000001`.
- For bills, `source.act` is `proiect-{year}-{registration number}` until the bill is adopted and has an act id. This is a proposed convention, not yet in docs/contracts.md.
- The texts of the manual proposals are written for these tests; they are not texts in force.

## Corpus (WS1)

Criminal Code sample for building against before the real corpus lands. Load it into a migrated database with `psql -f tests/fixtures/corpus/cp-sample.sql` (it runs in one transaction). It also loads into a database where `gazette sync` already stored issue 1510: the shared `source_document` row is skipped.

**Source.** Monitorul Oficial nr. 72-74 of 14 April 2009, art. 195 (issue id 1510), the republication of the Criminal Code. PDF sha256 `166117b2c60b45bdc06b123432e58f52f19bd5a766a1186748b5e08a423b692a`, retrieved 19 December 2026 from `monitorul.gov.md`.

**Content.** Articles 16, 60, 95, 97 and 326 with every alineat and litera printed in 2009: 43 provisions, one version each, and 10 references.

- Art. 16 (offence categories) and art. 60 (limitation periods) are the provisions the art. 16 and art. 60 checks read.
- Art. 95 alin. (4) cites art. 60 and 97, so art. 97 is included to keep the references closed.
- Art. 326 has sanctions, alineate with litere and internal references.
- No article of the 2009 code cites art. 16 or art. 326 by number.

**How it was made.**
- Column-aware text extraction: each page is split at its gutter and read left column, then right column. The pdftotext bundled with Git returns nothing for this PDF.
- Page headers are removed, and words hyphenated across lines are rejoined.
- Units are parsed and normalised as in docs/data-pipeline.md: ș and ț with comma below; î and â kept as printed.

**Conventions to agree on.**
- Each version holds the full text of its provision, children included: the article text starts with `Articolul N. Heading`. A sanction line ("se pedepsesc ...") belongs to its alineat. Text is never empty, because empty means repealed.
- Article ordinals are the article numbers, so articles sort in code order; alineate and litere are numbered by position.
- `valid_from` is 2009-04-14, the republication date, for every version. The republication already includes Law 277-XVI/2008, whose changes take effect on 24 May 2009. Exact dates come with the replay.
- References point only inside the sample. Five citations from art. 97 alin. (4) to art. 135-137, 139 and 143 are left out. Units already repealed in 2009 (art. 95 alin. (3), art. 326 alin. (2) lit. a)) are absent, as in the printed text.
- `act.published_on` and `gazette_ref` give the republication; `in_force_on` is left empty until checked.

**Cross-check.** Each unit was compared with the 2016 consolidated text of the old State Register (lex.justice.md, archived). 31 units are identical. The 7 that differ were all amended after 2009, as the register notes show: art. 60 alin. (8) by Laws 252/2012 and 56/2014, art. 95 alin. (2) by Law 213/2012, and art. 326 by Law 245/2011.

## Tool responses (WS3)

What the MCP tool server answers for each change set above, served over the corpus fixture. There is one file per change set, with the same name as the change set file. Use them to test a consumer of the tools without running the server, or start the server itself with `uv run coliziune tools serve --fake` (add `--http 8765` for the harness).

**Content.** Every call goes over MCP, as of the change set's `base_date`, in this order:

- `get_provision` on each target, and on the unit an insert goes into;
- `who_cites` on each target;
- `search_text` and `search_semantic` (limit 5) with the queries the harness builds in rag mode.
- `apply_change_set` on each target;
- `run_checks` on the change set.

Each entry is `{"tool", "arguments", "result"}`, or `{"tool", "arguments", "error"}` with the message the model would read.

**How to update.** The files are generated: run `uv run python -m tests.tools.record_responses`. `tests/tools/test_recorded_responses.py` fails while a file is out of date, for example after a change to the tools or the corpus fixture.

**What to expect.**

- `manual-cp-326-penalty-cut.json`: the 2009 text of art. 326 alin. (1), cited by alin. (3). `run_checks` finds no category change: the 2009 maximum is 3 years and the fixture sets 5, so the offence stays "mai puțin gravă". It reports a removed safeguard: the 2009 text says "săvîrșite intenționat" and "în scopul", and the new wording has neither.
- `manual-cp-broken-reference.json`: the new alin. (4) is not in the corpus yet, so `get_provision` gives "no provision ... in the corpus". `who_cites` still answers with the citations of art. 326 as a whole, and there are none in the 2009 code. Art. 326 itself is recorded with its three alineate. `run_checks` reports both broken references, alin. (7) and art. 190².
- `bill-363-2026.json`: art. 190¹ and art. 284 are not in the corpus fixture, so every lookup is an error, and only the searches return hits. For the same reason, `run_checks` reports the citations of art. 284 alin. (1) and (2) as broken. Against the real Criminal Code it reports nothing.

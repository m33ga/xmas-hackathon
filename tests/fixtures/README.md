# Shared fixtures

Small hand-made samples of each workstream's output, so the others can build against them before the real thing works. See docs/workstreams.md.

| Folder | Owner | Content |
|---|---|---|
| `corpus/` | WS1 | `cp-sample.sql`: about 30 Criminal Code provisions with references |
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

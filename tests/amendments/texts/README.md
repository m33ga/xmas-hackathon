# Real amending wording

Texts of bills from the Parliament portal (parlament.md), used as the labelled sample for the amendment parser.

| File | Bill | Document |
|---|---|---|
| `bill-363-2026.txt` | 363/2026, Criminal Code (call-centre fraud) | "format editabil", law part only |
| `bill-261-2026-art-I.txt` | 261/2026, criminal liability of legal persons | "format editabil", Art. I (Criminal Code) |
| `bill-261-2026-art-III-XI.txt` | same bill | Art. III to XI (Code of Execution and other laws) |
| `bill-477-2026.txt` | 477/2026, Law 9/2026 on mediation | "format editabil", `Articol unic` whose opening names the paragraph |
| `bill-478-2026.txt` | 478/2026, Law 164/2025 on electricity | "format editabil", Art. I and II; points start with "Art. 118", a wrong opening quote, an inserted paragraph without its "(15)" |
| `bill-475-2026-excerpt.txt` | 475/2026, a new law on credit agreements | Two excerpts of the law's own text: it amends nothing |

How they were made: the document was downloaded through `/preview` (served as PDF), the text was extracted with `pdfplumber`, and superscripts were restored from character size (the PDF text layer prints 190¹ as "1901"). Whitespace was collapsed and ş/ţ written with comma below. Page numbers and signatures were removed. Nothing else was changed, including the drafting errors (an unclosed quote in Art. I point 12 of bill 261).

Portal materials are CC BY-SA 4.0; legal texts are not protected by copyright (Law 139/2010).

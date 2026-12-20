# How OpenLex answers the challenge

The XMAS FAF Hackathon 2026 challenge, "Sovereign AI on a budget", asks for working software that gives Moldova more control over the AI it uses, by reducing one dependency or limitation. This page shows how each "must have" and each guiding question is met, and where in the design it is handled.

## The dependency we reduce

Legal review of draft laws needs a model that knows the law in force. Today the only models that come close are large hosted models from foreign labs, which can be cut off, repriced or restricted, and which do not know Moldovan law reliably anyway: they invent articles and quote outdated texts.

OpenLex moves the knowledge out of the model and into a local corpus and tools. A small open model on one local machine then does the reviewing, and any similar model can replace it. This reduces two dependencies named in the challenge:

- **Access to big-lab models:** nothing runs outside the machine.
- **Any single model:** the model is a setting; the benchmark shows that the gain holds across models.

## Must haves

### It must run

- The demo is live, with no staged or pre-recorded steps:
  1. A bill filed on the Parliament portal is imported and reviewed, with its findings and cited provisions.
  2. A member writes a change to the Criminal Code in the editor, submits it, and gets a review on the spot.
  3. The same review is run with a second model by changing one setting, to show the model is replaceable.
- Everything shown runs on the demo machine during the presentation. The public site on GitHub Pages calls it through the tunnel.
- If the venue network fails, the same steps run on the machine itself; only the public URL is lost. A nightly static export keeps past reviews readable.
- Design: [architecture.md](architecture.md) (review flows, deployment).

### It must serve users here

- **Users:** members of Parliament and committee staff who write and examine bills, and the public, who can read every bill and review. See [architecture.md](architecture.md#users).
- **Local sources:** laws come from the Monitorul Oficial, bills from the Parliament portal, both read by our own code. See [data-pipeline.md](data-pipeline.md).
- **Local terms:**
  - Provisions are addressed the way Moldovan law is cited (articol, alineat, literă, punct, with superscript numbers).
  - Amendments use the standard Romanian wording required for amending acts, and manual proposals are exported in that same wording.
  - Checks encode rules of the Moldovan Criminal Code, such as offence categories (art. 16) and limitation periods (art. 60).
- **Language:** all legal text is Romanian with correct diacritics; the interface is in Romanian.
- **Workflow:** members keep filing bills on the Parliament portal as they do today. OpenLex adds a review next to it and does not replace any official step.
- **Licensing:** official legal texts are not protected by copyright in Moldova (Law 139/2010). Parliament portal materials are CC BY-SA 4.0. We do not bypass bot protection: legis.md blocks automated clients, so we rebuild the texts from the gazette instead.

### It must fit local hardware

- **Target:** one desktop computer with one consumer GPU (12 to 16 GB of video memory) and 32 GB of system memory, the kind of machine a ministry, a university or the Parliament's IT department can buy or rent.
- **What runs on it:** Postgres with the corpus and index, the daily jobs, the tool server, the API and the model server with a quantised small model.
- **Proof:** the exact machine, its price, and the latency, memory and energy per review are measured and published. See [evaluation.md](evaluation.md) (claim C5).
- **Large model:** the large reference model is only used to compare results; it is never needed to run OpenLex.
- **Without a GPU:** on an ordinary office laptop (AMD Ryzen 7 5800HS, 16 GB RAM, no discrete GPU), Qwen3 4B Q4 in LM Studio gives a bare review in about a minute and a `rag` review in about 7 minutes (about 3,500 tokens read, every citation checked against the corpus, none rejected). A `harness` review is out of reach there: its later turns carry about 30,000 tokens, one finished in 30 minutes, another stopped at LM Studio's own limit of 10 minutes for one answer. On such a machine use `rag`, and set `timeout` on the model entry for other servers ([contracts.md](contracts.md#8-model-registry)); the harness needs the GPU above.

### Avoid relying on distillation from closed models

- No model is trained or fine-tuned. Quality comes from retrieval, tools and a fixed procedure, not from new weights.
- No closed model is called at runtime, in the benchmark, or to write test cases.
- Golden set answers are derived by script from the law itself (reference graph, amendment history, Criminal Code rules), and checked by people. See [evaluation.md](evaluation.md#golden-set).
- Models are open-weight and swappable, so a licence change for one model affects nothing else.

## Guiding questions

### Who will use it, and what do they rely on today?

| Users | Today | With OpenLex |
|---|---|---|
| Members and committee staff | Read the bill and search the laws by hand; a legal opinion takes days | A grounded first review the day after filing, or in minutes for their own drafts |
| The public, journalists, NGOs | Bill PDFs on the Parliament portal, with no view of what each change affects | Every bill, its changes against the text in force, and its review, without logging in |

### What does it depend on, and what happens if a dependency breaks?

| Dependency | If it breaks |
|---|---|
| A specific model | Switch to another model in `config/models.yaml`; the benchmark shows how much quality changes |
| LM Studio | Any OpenAI-compatible server works: llama.cpp server or vLLM, both open source |
| Open-weight licences and future releases | We keep the weights we use. Several model families are benchmarked, so no single licence is critical |
| Monitorul Oficial and Parliament portal | The originals already fetched are stored with their hashes. New items wait until the source returns; endpoint tests flag changes |
| State Register (legis.md) | No live access: legis.md blocks automated clients. One consolidated text of the Criminal Code, in force on 2019-01-12 and archived by the Internet Archive from the old register (lex.justice.md), is committed as a layer of the corpus; every later law is replayed from the gazette. Without it, `corpus rebuild` replays every law since 2009 on the 2009 text. Official data access remains the production path |
| ngrok and GitHub Pages | Demo conveniences only. In production, the API and the site run on the institution's own network |
| Python libraries, Postgres, embedding model | Open source, pinned versions, run locally |

### How will we show that it works, and what does it cost?

- **Quality:** the benchmark compares each small model with and without the harness, and with a much larger model without it, on cases whose answers come from the law itself. See [evaluation.md](evaluation.md).
- **Honesty:** test cases are held out from tuning, results come with intervals, and failures are reported.
- **Corpus fidelity:** the Criminal Code we rebuild from the gazette is compared, unit by unit, with every archived consolidated text of the old State Register: 81 % of units identical in May 2016, 73 % in January 2019, reproduced by `coliziune corpus verify` ([corpus-match-rate.md](corpus-match-rate.md)). Each amendment we cannot apply is stored with its reason.
- **Cost:** the price of the machine, the energy per review and reviews per day, against the price of the same reviews on a hosted model, shown as a reference only.

## Jury criteria

| Criterion | Our answer |
|---|---|
| Feasibility | A credible owner is the Parliament Secretariat's IT and legal departments, which already run the portal. The cost is one machine and the time to maintain it. Main risks are named in [architecture.md](architecture.md#risks) and [data-pipeline.md](data-pipeline.md#risks) |
| Sustainability | Daily jobs keep the corpus current without manual work. The code is open, the stack is standard, and new codes and checks can be added one at a time |
| Impact | Every bill gets a public, grounded review, and authors catch broken references and unintended effects before a bill is filed |
| Presentation | Problem, live demo of both flows, benchmark chart, cost, trade-offs |

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { JSDOM } from "jsdom";
import { build } from "esbuild";
import { client } from "../src/api.js";
import { demoResponse } from "../src/demo.js";
const snapshot = JSON.parse(readFileSync("tests/sample.json"));
const json = (data) => Response.json(data);
const proposal = "manual-3cb2737d-1099-424b-8a22-096cfddfbf19";
const historical = "31cf713d-216c-4b7a-9771-c3be4f30decb";
const current = "02f91c4e-0b5d-4733-a8d8-5df61ce644c5";
const superseded = "eddc2b11-1c1c-4b23-aafb-2997154d3f19";
const apiOrigin = "https://api.example.org";

test("tree export pages full lists and never substitutes the latest for an older revision", async () => {
  const calls = [];
  const items = Array.from({ length: 31 }, (_, index) => ({
    id: String(index),
  }));
  const files = {
    "./export/index.json": { exported_at: "2026-12-19", bills: 31 },
    "./export/bills.json": { total: 31, items },
    ["./export/change-sets/" + proposal + ".json"]: {
      revision: 2,
      title: "Latest",
    },
    ["./export/change-sets/" + proposal + "/render.json"]: {
      text: "Latest wording",
    },
    ["./export/change-sets/" + proposal + "/reviews.json"]: [
      { review_id: historical },
    ],
    ["./export/reviews/" + historical + ".json"]: { review_id: historical },
  };
  const api = client(apiOrigin, "./export", async (url, options) => {
    calls.push({ url, options });
    if (files[url]) return json(files[url]);
    throw Error("offline");
  });
  const path = "/change-sets/" + proposal;
  const page = await api.readWithSource("/bills?page=2");
  assert.deepEqual(page.data, {
    total: 31,
    page: 2,
    page_size: 25,
    items: items.slice(25),
  });
  assert.equal(page.exportedAt, "2026-12-19");
  assert.equal((await api.read(path + "?revision=2")).title, "Latest");
  assert.equal(
    (await api.read(path + "/render?revision=2")).text,
    "Latest wording",
  );
  await assert.rejects(
    api.read(path + "/render?revision=1"),
    /doar ultima revizie/,
  );
  await assert.rejects(api.read(path + "?revision=1"), /doar ultima revizie/);
  assert.deepEqual(await api.read(path + "/reviews"), [
    { review_id: historical },
  ]);
  assert.equal(
    (await api.read("/reviews/" + historical)).review_id,
    historical,
  );
  for (const endpoint of [
    "/search?q=test",
    "/provisions/md/cp/art-16?as_of=2026-12-19",
    "/provisions/md/cp/art-16/history",
  ])
    await assert.rejects(api.read(endpoint), /necesită API-ul live/);
  await assert.rejects(api.submit("", {}, "test"), /necunoscut/);
  assert.equal(
    calls.filter(({ options }) => options.method === "POST").length,
    1,
  );
  assert.ok(
    calls
      .filter(({ url }) => url.startsWith("./export"))
      .every(({ options }) => !options.headers),
  );
  assert.equal(
    calls.filter(({ url }) => url.endsWith("/index.json")).length,
    1,
  );
});
test("writes preserve structured conflicts, edit rejections, validation and unknown proposals", async () => {
  const rejection = {
    target: "md/cp/art-16",
    kind: "stale",
    reason: "Revizuiți editarea",
    current_version: "md/cp/art-16@2026-12-19",
    current_text: "versiune nouă",
  };
  const responses = [
    Response.json(
      { detail: { message: "Versiune schimbată", rejections: [rejection] } },
      { status: 409 },
    ),
    Response.json(
      { detail: { message: "Editare respinsă", rejections: [rejection] } },
      { status: 422 },
    ),
    Response.json(
      {
        detail: [
          { loc: ["body", "edits", 0, "target"], msg: "Field required" },
        ],
      },
      { status: 422 },
    ),
    Response.json({ detail: "Propunerea nu există" }, { status: 404 }),
  ];
  const api = client(apiOrigin, "./export", async (url, options) => {
    assert.equal(options.headers.Authorization, "Bearer test");
    assert.equal(options.headers["ngrok-skip-browser-warning"], "1");
    assert.equal(
      url,
      apiOrigin + "/api/v1/proposals/" + proposal + "/revisions",
    );
    assert.equal(options.redirect, "error");
    return responses.shift();
  });
  for (const status of [409, 422]) {
    await assert.rejects(api.submit(proposal, {}, "test"), (error) => {
      assert.equal(error.status, status);
      assert.deepEqual(error.rejections, [rejection]);
      return true;
    });
  }
  await assert.rejects(api.submit(proposal, {}, "test"), (error) => {
    assert.match(error.validation[0], /target.*Field required/);
    return error.status === 422;
  });
  await assert.rejects(
    api.submit(proposal, {}, "test"),
    /Propunerea nu există/,
  );
});
async function mount(t, origin = "", fixture = snapshot, exportFiles = null) {
  const { window: w } = new JSDOM('<div id="root"></div>', {
    url: "https://example.org/xmas-hackathon/",
    runScripts: "outside-only",
  });
  t.after(() => w.close());
  const output = await build({
    entryPoints: ["src/main.jsx"],
    bundle: true,
    loader: { ".woff2": "dataurl", ".svg": "empty" },
    jsx: "automatic",
    write: false,
    outfile: "app.js",
    define: {
      API_ORIGIN: JSON.stringify(origin),
      EXPORT_BASE: JSON.stringify(exportFiles ? "./export" : ""),
      DEMO: JSON.stringify(!origin && !exportFiles),
      SAMPLE: JSON.stringify(fixture),
      "process.env.NODE_ENV": '"production"',
    },
  });
  w.scrollTo = () => {};
  w.Response = Response;
  const posts = [];
  w.fetch = async (url, opt) => {
    if (opt?.method === "POST") {
      posts.push(JSON.parse(opt.body));
      return json({ id: proposal, revision: 2 });
    }
    if (exportFiles)
      return url in exportFiles
        ? json(exportFiles[url])
        : Response.json({}, { status: 404 });
    return demoResponse(fixture, url.split("/api/v1")[1]);
  };
  w.eval(output.outputFiles.find((f) => f.path.endsWith(".js")).text);
  const doc = w.document;
  async function wait(pattern) {
    for (let i = 0; i < 100; i++) {
      if (pattern.test(doc.body.textContent)) return;
      await new Promise((resolve) => setTimeout(resolve, 10));
    }
    assert.fail(doc.body.textContent);
  }
  return { w, doc, wait, posts };
}
test("demo navigation works from a Pages subdirectory", async (t) => {
  const { w, doc, wait } = await mount(t);
  await wait(/Codul fiscal/);
  doc.querySelector(".entry").click();
  await wait(/Comisie nespecificată/);
  w.location.hash = "#proposals";
  await wait(/corupere pasivă/);
  doc.querySelector(".entry").click();
  await wait(/Obiectul propunerii/);
  doc.querySelector("#detail-tab-2").click();
  await wait(/Analiză anterioară/);
  doc.querySelector('a[href^="#review/"]').click();
  await wait(/Risc 36/);
  assert.match(doc.body.textContent, /Revizie anterioară/);
  doc.querySelector('a.cite[href*="2009-04-14"]').click();
  await wait(/mai puțin gravă/);
  w.location.hash = "#search/gravă/2026-12-19%7Ctext";
  await wait(/Fragment din exemplul/);
  w.location.hash = `#proposal/${proposal}/1`;
  await wait(/Obiectul propunerii/);
  doc.querySelector("#detail-tab-1").click();
  await wait(/Text propus/);
  doc.querySelector("#detail-tab-0").click();
  await wait(/Obiectul propunerii/);
  doc.querySelector("button[aria-expanded]:not(.dd-btn)").click();
  await wait(/va avea următorul/);
});
test("member can publish an edit and revise it", async (t) => {
  const { w, doc, wait, posts } = await mount(t, "https://api.example.org");
  await wait(/Codul fiscal/);
  w.location.hash = "#login";
  await wait(/Token personal/);
  doc.querySelector("input").value = "test";
  doc.querySelector("form button.primary").click();
  await wait(/corupere pasivă/);
  w.location.hash = "#edit";
  await wait(/Text propus/);
  const type = (el, value) => {
    Object.getOwnPropertyDescriptor(
      Object.getPrototypeOf(el),
      "value",
    ).set.call(el, value);
    el.dispatchEvent(new w.Event("input", { bubbles: true }));
  };
  type(doc.querySelector("input"), "Titlu");
  type(doc.querySelector("input[placeholder]"), "md/cp/art-326/alin-1");
  type(doc.querySelectorAll("textarea")[1], "Text");
  doc.querySelector("button.primary").click();
  await wait(/Creează o revizie/);
  assert.deepEqual(posts[0].edits, [
    { action: "edit", target: "md/cp/art-326/alin-1", text: "Text" },
  ]);
  doc.querySelector('a[href^="#revise"]').click();
  await wait(/Revizie nouă/);
  doc.querySelector("button.primary").click();
  await wait(/Creează o revizie/);
  assert.deepEqual(posts[1].edits, [
    { action: "repeal", target: "md/cp/art-326/alin-3" },
  ]);
});

test("HTML tunnel errors fall back while JSON not-found and rate limits remain visible", async () => {
  let response = () =>
    new Response("<html>ERR_NGROK_3200</html>", { status: 404 });
  const api = client(apiOrigin, "./export", async (url) => {
    if (url.endsWith("/index.json")) return json({ exported_at: "2026-12-19" });
    if (url === "./export/bills.json") return json({ total: 0, items: [] });
    return response();
  });
  assert.equal((await api.readWithSource("/bills?page=1")).source, "snapshot");
  response = () =>
    Response.json({ detail: "Dosarul nu există" }, { status: 404 });
  await assert.rejects(api.read("/bills?page=1"), /Dosarul nu există/);
  response = () =>
    Response.json({}, { status: 429, headers: { "Retry-After": "90" } });
  await assert.rejects(api.read("/bills?page=1"), /90 secunde/);
  response = () => json({ page: 1, page_size: 25, total: 0, items: [] });
  assert.equal((await api.readWithSource("/bills?page=1")).source, "live");
});
test("JSON authorization errors are preserved without static fallback", async () => {
  for (const code of [401, 403]) {
    const api = client(apiOrigin, "./export", async (url) => {
      assert.ok(url.startsWith(apiOrigin));
      return Response.json({}, { status: code });
    });
    await assert.rejects(api.read("/bills?page=1"), { status: code });
    await assert.rejects(api.submit(null, {}, "test"), { status: code });
  }
});
test("register controls work without inventing review or legal status", async (t) => {
  const { w, doc, wait } = await mount(t);
  await wait(/Codul fiscal/);
  assert.equal(doc.querySelector(".brand").textContent, "OpenLex");
  assert.equal(doc.querySelector("img"), null);
  assert.equal(doc.querySelectorAll(".register-entry").length, 1);
  assert.match(
    doc.querySelector(".register-entry").textContent,
    /18 decembrie 2026/,
  );
  const filterButtons = doc.querySelectorAll(".register-filters button");
  filterButtons[1].click();
  await wait(/Niciun rezultat/);
  assert.equal(filterButtons[1].getAttribute("aria-pressed"), "true");
  doc.querySelector(".empty-state button").click();
  await wait(/Codul fiscal/);
  const search = doc.querySelector('input[type="search"]');
  Object.getOwnPropertyDescriptor(
    w.HTMLInputElement.prototype,
    "value",
  ).set.call(search, "never-found");
  search.dispatchEvent(new w.Event("input", { bubbles: true }));
  await wait(/Niciun rezultat/);
  doc.querySelector(".empty-state button").click();
  await wait(/Codul fiscal/);
  assert.match(
    doc.querySelector(".register-entry").textContent,
    /Fără analiză/,
  );
});
test("detail tabs operate by keyboard, unreviewed revision is not assigned an old score", async (t) => {
  const { w, doc, wait } = await mount(t);
  w.location.hash = `#proposal/${proposal}/2`;
  await wait(/Obiectul propunerii/);
  const first = doc.querySelector("#detail-tab-0");
  assert.equal(first.tabIndex, 0);
  first.focus();
  first.dispatchEvent(
    new w.KeyboardEvent("keydown", { key: "End", bubbles: true }),
  );
  await wait(/Impactul nu este disponibil/);
  assert.equal(
    doc.querySelector("#detail-tab-3").getAttribute("aria-selected"),
    "true",
  );
  assert.equal(doc.activeElement.id, "detail-tab-3");
  assert.match(doc.querySelector(".detail-summary").textContent, /Neraportat/);
  assert.doesNotMatch(
    doc.querySelector(".detail-summary").textContent,
    /36\/100/,
  );
  doc.querySelector("#detail-tab-2").click();
  await wait(/Nicio analiză disponibilă pentru această revizie/);
  await wait(/Analiză anterioară/);
  doc.querySelector('a[href^="#review/"]').click();
  await wait(/Risc 36\/100/);
  assert.match(
    doc.querySelector(".review-card").textContent,
    /Text de referință: 19 decembrie 2026/,
  );
  assert.ok(doc.querySelector('a.cite[href$="/2026-12-19"]'));
});

// Artificial response variations are strictly unit-test data, never shipped in the demo or corpus.
test("populated register supports sorting and actual status; missing statuses do not invent outcomes", async (t) => {
  const fixture = structuredClone(snapshot);
  fixture.routes["/bills?page=1"] = {
    page: 1,
    page_size: 3,
    total: 4,
    items: [
      {
        id: "test-z",
        title: "Zeta test",
        status: "Test status B",
        review: { risk_score: 25 },
      },
      {
        id: "test-a",
        title: "Alpha test",
        status: "Test status A",
        review: { risk_score: 90 },
      },
      { id: "test-b", title: "Beta test" },
    ],
  };
  const { w, doc, wait } = await mount(t, "", fixture);
  await wait(/Zeta test/);
  assert.ok(doc.querySelector('a[href="#bills/2/"]'));
  const select = doc.querySelector(".sort-label select");
  select.value = "title";
  select.dispatchEvent(new w.Event("change", { bubbles: true }));
  await new Promise((resolve) => setTimeout(resolve, 10));
  assert.match(
    doc.querySelector(".register-entry h2").textContent,
    /Alpha test/,
  );
  select.value = "risk";
  select.dispatchEvent(new w.Event("change", { bubbles: true }));
  await new Promise((resolve) => setTimeout(resolve, 10));
  assert.match(
    doc.querySelector(".register-entry h2").textContent,
    /Alpha test/,
  );
  const workflow = doc.querySelector('select[aria-label="Stadiu"]');
  workflow.value = "Test status B";
  workflow.dispatchEvent(new w.Event("change", { bubbles: true }));
  await new Promise((resolve) => setTimeout(resolve, 10));
  assert.equal(doc.querySelectorAll(".register-entry").length, 1);
  assert.match(
    doc.querySelector(".register-entry h2").textContent,
    /Zeta test/,
  );
});
test("dropdowns open a styled list that chooses by click and by keyboard", async (t) => {
  const fixture = structuredClone(snapshot);
  fixture.routes["/bills?page=1"] = {
    page: 1,
    page_size: 2,
    total: 2,
    items: [
      { id: "test-z", title: "Zeta test" },
      { id: "test-a", title: "Alpha test" },
    ],
  };
  const { w, doc, wait } = await mount(t, "", fixture);
  await wait(/Zeta test/);
  const button = doc.querySelector(".sort-label .dd-btn");
  assert.equal(button.getAttribute("aria-expanded"), "false");
  button.click();
  await new Promise((resolve) => setTimeout(resolve, 10));
  const options = [...doc.querySelectorAll('.dd-list [role="option"]')];
  assert.deepEqual(
    options.map((o) => o.textContent),
    ["Ordinea registrului", "Titlu A-Z", "Risc descrescător"],
  );
  assert.equal(options[0].getAttribute("aria-selected"), "true");
  options[1].click();
  await new Promise((resolve) => setTimeout(resolve, 10));
  assert.equal(doc.querySelector(".dd-list"), null);
  assert.match(doc.querySelector(".register-entry h2").textContent, /Alpha test/);
  assert.equal(doc.querySelector(".sort-label select").value, "title");
  button.dispatchEvent(new w.KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
  await new Promise((resolve) => setTimeout(resolve, 10));
  assert.ok(doc.querySelector(".dd-list"));
  button.dispatchEvent(new w.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  await new Promise((resolve) => setTimeout(resolve, 10));
  assert.equal(doc.querySelector(".dd-list"), null);
});
test("review listing preserves historical evidence and prefers the active review", async (t) => {
  const fixture = structuredClone(snapshot);
  fixture.routes[`/change-sets/${proposal}/reviews`].push(
    {
      review_id: superseded,
      revision: 2,
      superseded: true,
      status: "done",
      risk_score: 99,
      created_at: "2026-12-19T12:00:00Z",
    },
    {
      review_id: current,
      revision: 2,
      superseded: false,
      status: "done",
      risk_score: 15,
      created_at: "2026-12-19T11:00:00Z",
    },
  );
  const old = fixture.routes[`/change-sets/${proposal}?revision=1`];
  old.title = "Titlu din prima revizie";
  old.ops[0].confidence = "model";
  old.ops[0].source = {
    act: "test-source",
    unit: "test-unit",
    quote: "Fragment de test din sursă.",
  };
  fixture.routes[`/reviews/${historical}`].result.affected = [
    "md/cp/art-16/alin-3",
  ];
  fixture.routes[`/reviews/${current}`] = {
    review_id: current,
    revision: 2,
    change_set_id: proposal,
    result: { risk_score: 15, findings: [], affected: [] },
  };
  const { w, doc, wait } = await mount(t, "", fixture);
  w.location.hash = `#proposal/${proposal}/1`;
  await wait(/Titlu din prima revizie/);
  doc.querySelector("#detail-tab-1").click();
  await wait(/Fragment de test din sursă/);
  assert.match(
    doc.querySelector(".op-source").textContent,
    /necesită verificare/,
  );
  doc.querySelector("#detail-tab-3").click();
  await wait(/Modelul sau regulile au identificat/);
  assert.ok(doc.querySelector('.impact-list a[href$="/2026-12-19"]'));
  w.location.hash = `#proposal/${proposal}/2`;
  await wait(/Risc de analiză|Sinteză/);
  await wait(/15\/100/);
  doc.querySelector("#detail-tab-2").click();
  await wait(/Nu au fost raportate constatări/);
  assert.match(
    doc.querySelector("[role=tabpanel]").textContent,
    /Analiză anterioară/,
  );
});

test("authentication returns to the unsent draft and provision IDs validate using modern UnicodeSets", async (t) => {
  const { w, doc, wait } = await mount(t, "https://api.example.org");
  w.location.hash = "#edit";
  await wait(/Importă textul unei modificări/);
  const title = doc.querySelector("form input");
  Object.getOwnPropertyDescriptor(
    w.HTMLInputElement.prototype,
    "value",
  ).set.call(title, "Draft retained");
  title.dispatchEvent(new w.Event("input", { bubbles: true }));
  const target = doc.querySelector('input[placeholder="md/cp/art-326/alin-1"]');
  const pattern = new RegExp("^(?:" + target.pattern + ")$", "v");
  assert.ok(pattern.test("md/cp/art-326/alin-1"));
  assert.ok(!pattern.test("not-a-provision"));
  doc.querySelector('a[href^="#login/"]').click();
  await wait(/Token personal/);
  doc.querySelector('input[name="token"]').value = "test";
  doc.querySelector("form button.primary").click();
  await wait(/Importă textul unei modificări/);
  assert.equal(doc.querySelector("form input").value, "Draft retained");
  assert.equal(w.location.hash, "#edit");
});
test("refreshing a queued analysis updates the detail summary without reloading the application", async (t) => {
  const fixture = structuredClone(snapshot);
  fixture.routes[`/change-sets/${proposal}/reviews`].push({
    review_id: current,
    revision: 2,
    status: "queued",
  });
  fixture.routes[`/reviews/${current}`] = {
    review_id: current,
    revision: 2,
    status: "queued",
    change_set_id: proposal,
    result: null,
  };
  const { w, doc, wait } = await mount(t, "https://api.example.org", fixture);
  w.location.hash = `#proposal/${proposal}/2`;
  await wait(/Obiectul propunerii/);
  doc.querySelector("#detail-tab-2").click();
  await wait(/Actualizează/);
  fixture.routes[`/reviews/${current}`] = {
    review_id: current,
    revision: 2,
    status: "done",
    result: {
      revision: 2,
      change_set_id: proposal,
      risk_score: 44,
      findings: [],
      affected: [],
    },
  };
  doc.querySelector(".review-card button").click();
  await wait(/Risc 44\/100/);
  for (
    let i = 0;
    i < 20 &&
    !doc.querySelector(".detail-summary").textContent.includes("44/100");
    i++
  )
    await new Promise((resolve) => setTimeout(resolve, 10));
  assert.match(doc.querySelector(".detail-summary").textContent, /44\/100/);
  assert.match(doc.querySelector(".detail-summary").textContent, /Analizat/);
  assert.equal(w.location.hash, `#proposal/${proposal}/2`);
});

test("command search opens by keyboard and filters the parliamentary register", async (t) => {
  const { w, doc, wait } = await mount(t);
  await wait(/Codul fiscal/);
  // jsdom exposes the dialog element without its modal methods.
  w.HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  w.HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
  w.dispatchEvent(new w.KeyboardEvent("keydown", { key: "k", ctrlKey: true }));
  const dialog = doc.querySelector("dialog");
  assert.equal(dialog.open, true);
  const term = dialog.querySelector('input[type="search"]');
  assert.equal(doc.activeElement, term);
  term.value = "nimic de găsit";
  dialog.querySelector('select[name="scope"]').value = "bills";
  dialog.querySelector("form").requestSubmit();
  await wait(/Niciun rezultat/);
  assert.equal(dialog.open, false);
  assert.equal(
    doc.querySelector("main input[type=search]").value,
    "nimic de găsit",
  );
});

test("findings open evidence at the cited version and offer the score method", async (t) => {
  const { w, doc, wait } = await mount(t);
  w.location.hash = `#review/${historical}/2`;
  await wait(/Constatări juridice/);
  assert.match(
    doc.querySelector(".score-method summary").textContent,
    /Metoda de calcul/,
  );
  assert.deepEqual(
    [...doc.querySelectorAll(".severity-overview dd")].map(
      (count) => count.textContent,
    ),
    ["1", "0", "0"],
  );
  const evidence = doc.querySelector(".finding-evidence");
  assert.equal(evidence.querySelector("blockquote"), null);
  evidence.querySelector("summary").click();
  await wait(/Fragment din exemplul de contract/);
  assert.match(
    evidence.querySelector('a[href$="/2009-04-14"]').textContent,
    /Codul penal, art\. 16 alin\. \(3\)versiunea din 14 aprilie 2009/,
  );
  const cited = evidence
    .querySelector('a[href$="/2009-04-14"]')
    .closest("section");
  assert.match(cited.querySelector("blockquote").textContent, /gravă/);
});

test("draft import adds UTF-8 text for review without publishing", async (t) => {
  const { w, doc, wait, posts } = await mount(t, "https://api.example.org");
  w.TextDecoder = TextDecoder;
  w.location.hash = "#edit";
  await wait(/Importă textul unei modificări/);
  const file = doc.querySelector('input[type="file"]');
  const text = new TextEncoder().encode("Text propus pentru dispoziție.");
  Object.defineProperty(file, "files", {
    value: [
      {
        name: "propunere.txt",
        size: text.length,
        arrayBuffer: async () => text.buffer,
      },
    ],
  });
  file.dispatchEvent(new w.Event("change", { bubbles: true }));
  await wait(/Text importat din propunere.txt/);
  assert.equal(
    doc.querySelectorAll("textarea")[1].value,
    "Text propus pentru dispoziție.",
  );
  assert.deepEqual(posts, []);
});

test("the export-only UI shows bill document metadata and requires live access for search", async (t) => {
  const bills = snapshot.routes["/bills?page=1"];
  const id = bills.items[0].id;
  const { w, doc, wait } = await mount(t, "", snapshot, {
    "./export/index.json": { exported_at: "2026-12-19", bills: 1 },
    "./export/bills.json": { total: bills.total, items: bills.items },
    ["./export/bills/" + id + ".json"]: snapshot.routes["/bills/" + id],
    "./export/change-sets/bill-484-2026/reviews.json": [],
  });
  await wait(/Export static · 2026-12-19/);
  doc.querySelector(".register-entry").click();
  await wait(/Text înregistrat, neafișat în registru/);
  assert.equal(doc.querySelector(".detail-card a[href*=undefined]"), null);
  w.location.hash = "#search/gravă/2026-12-19%7Ctext";
  await wait(/necesită API-ul live/);
});

test("every finding shows its origin, its cited sources at their exact versions, or that it has none", async (t) => {
  const fixture = structuredClone(snapshot);
  fixture.routes["/provisions/md/cp/art-125/history"] = [
    {
      version: "md/cp/art-125@2009-04-14",
      valid_from: "2009-04-14",
      valid_to: "2019-01-12",
      heading: "Desfășurarea ilegală a activității de întreprinzător",
      text: "Prin desfășurare ilegală a activității de întreprinzător se înțelege ...",
    },
    {
      version: "md/cp/art-125@2019-01-12",
      valid_from: "2019-01-12",
      valid_to: null,
      text: "",
    },
  ];
  const review = fixture.routes[`/reviews/${historical}`];
  review.result.findings = [
    {
      kind: "broken_reference",
      severity: "high",
      source: "check",
      title: "Trimitere la o prevedere care nu există",
      explanation: "Textul nou trimite la art. 125, prevedere abrogată.",
      target: "md/cp/art-326/alin-5",
      citations: ["md/cp/art-125@2019-01-12", "md/cp/art-125@2009-04-14"],
    },
    {
      kind: "conflict",
      severity: "low",
      source: "model",
      title: "Constatare fără sursă",
      explanation: "Modelul nu a citat nimic.",
      target: "md/cp/art-326/alin-1",
      citations: [],
    },
    {
      kind: "category_change",
      severity: "medium",
      source: "model",
      title: "Citare cu o dată inventată",
      explanation: "Modelul a citat o versiune care nu există.",
      target: "md/cp/art-326/alin-1",
      citations: ["md/cp/art-125@2010-01-01"],
    },
  ];
  const { w, doc, wait } = await mount(t, "", fixture);
  w.location.hash = `#review/${historical}/2`;
  await wait(/Trimitere la o prevedere care nu există/);
  const [checked, unsourced, invented] = doc.querySelectorAll("li.finding");

  assert.equal(
    checked.querySelector(".tag").textContent,
    "Verificare automată",
  );
  assert.equal(unsourced.querySelector(".tag").textContent, "Model");
  assert.deepEqual(
    [...checked.querySelectorAll(".finding-sources a.cite")].map(
      (a) => a.getAttribute("href").split("/").slice(-1)[0],
    ),
    ["2019-01-12", "2009-04-14"],
  );
  assert.match(
    checked.querySelector(".finding-target").textContent,
    /Prevederea vizată/,
  );
  assert.equal(checked.querySelector(".unsourced"), null);
  assert.match(unsourced.querySelector(".unsourced").textContent, /Fără sursă/);
  assert.equal(unsourced.querySelector(".finding-evidence"), null);

  checked.querySelector(".finding-evidence summary").click();
  await wait(/nu are text/);
  const [repealed, last] = checked.querySelectorAll(".evidence-source");
  assert.match(repealed.textContent, /Abrogat: versiunea din 12 ianuarie 2019/);
  assert.match(last.querySelector("blockquote").textContent, /se înțelege/);

  invented.querySelector(".finding-evidence summary").click();
  await wait(/Versiunea citată nu există în corpus/);
  assert.match(
    invented.querySelector(".citation-mismatch").textContent,
    /din 14 aprilie 2009/,
  );
});

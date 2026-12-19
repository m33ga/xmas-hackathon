import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { JSDOM } from "jsdom";
import { build } from "esbuild";
import { client } from "../src/api.js";
const snapshot = JSON.parse(readFileSync("tests/sample.json"));
const json = (data) => Response.json(data);
test("offline reads preserve version dates and never replay writes", async () => {
  const calls = [];
  const api = client(
    "https://example.org",
    () => {},
    async (url, options) => {
      calls.push(options);
      if (url === "./snapshot.json") return json(snapshot);
      throw Error();
    },
  );
  const path = "/provisions/md/cp/art-16/alin-3?as_of=";
  assert.match((await api.read(path + "2020-01-01")).text, /gravă/);
  await assert.rejects(api.read(path + "2000-01-01"), /lipsește/);
  assert.equal(calls[0].headers.Authorization, undefined);
  await assert.rejects(api.submit("", {}, "test"), /necunoscut/);
  assert.equal(calls.length, 4);
});
test("write uses the tunnel headers, revision URL and handles stale text", async () => {
  const api = client(
    "https://example.org",
    () => {},
    async (url, options) => {
      assert.equal(options.headers.Authorization, "Bearer test");
      assert.equal(options.headers["ngrok-skip-browser-warning"], "1");
      assert.equal(
        url,
        "https://example.org/api/v1/proposals/manual-demo/revisions",
      );
      return Response.json({ current_text: "versiune nouă" }, { status: 409 });
    },
  );
  await assert.rejects(api.submit("manual-demo", {}, "test"), /versiune nouă/);
});
async function mount(t, origin = "", fixture = snapshot) {
  const { window: w } = new JSDOM('<div id="root"></div>', {
    url: "https://example.org/xmas-hackathon/",
    runScripts: "outside-only",
  });
  t.after(() => w.close());
  const output = await build({
    entryPoints: ["src/main.jsx"],
    bundle: true,
    loader: { ".jpg": "dataurl" },
    jsx: "automatic",
    write: false,
    outfile: "app.js",
    define: {
      API_ORIGIN: JSON.stringify(origin),
      DEMO: JSON.stringify(!origin),
      SAMPLE: JSON.stringify(fixture),
      "process.env.NODE_ENV": '"production"',
    },
  });
  w.scrollTo = () => {};
  const posts = [];
  w.fetch = async (url, opt) => {
    if (opt?.method === "POST") {
      posts.push(JSON.parse(opt.body));
      return json({ id: "manual-demo", revision: 2 });
    }
    if (url === "./snapshot.json") return json(fixture);
    const path = url.split("/api/v1")[1];
    return json(fixture.routes[path] || fixture.routes[path.split("?")[0]]);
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
test("public navigation works from a Pages subdirectory without an API", async (t) => {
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
  w.location.hash = "#proposal/manual-demo/1";
  await wait(/Obiectul propunerii/);
  doc.querySelector("#detail-tab-1").click();
  await wait(/Text propus/);
  doc.querySelector("#detail-tab-0").click();
  await wait(/Obiectul propunerii/);
  doc.querySelector("button[aria-expanded]").click();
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

test("snapshot source is explicit, live reads recover, semantic search never silently degrades", async () => {
  const sources = [];
  let live = false;
  const api = client(
    "https://api.example.org",
    (value) => sources.push(value),
    async (url) => {
      if (url === "./snapshot.json") return json(snapshot);
      if (live) return json({ items: [] });
      throw Error("offline");
    },
  );
  const fallback = await api.readWithSource("/bills?page=1");
  assert.equal(fallback.source, "snapshot");
  assert.equal(fallback.exportedAt, snapshot.exported_at);
  await assert.rejects(
    api.read("/search?q=gravă&mode=semantic&as_of=2026-12-19"),
    /semantică necesită un API activ/,
  );
  live = true;
  assert.equal((await api.readWithSource("/bills?page=1")).source, "live");
  assert.equal(sources.at(-1), null);
});
test("client preserves 401 and 403 errors instead of using fallback; writes are never replayed", async () => {
  for (const code of [401, 403, 404, 429]) {
    let calls = 0;
    const api = client(
      "https://api.example.org",
      () => assert.fail("unexpected fallback"),
      async () => {
        calls++;
        return Response.json({}, { status: code });
      },
    );
    await assert.rejects(api.read("/bills?page=1"), new RegExp(String(code)));
    assert.equal(calls, 1);
    if (code === 401 || code === 403) {
      await assert.rejects(
        api.submit(null, {}, "test"),
        code === 401 ? /Token invalid/ : /permisiunea/,
      );
      assert.equal(calls, 2);
    }
  }
});
test("editorial register controls work without inventing review or legal status", async (t) => {
  const { w, doc, wait } = await mount(t);
  await wait(/Codul fiscal/);
  assert.equal(doc.querySelector(".brand").textContent, "COLIZIUNE");
  assert.equal(doc.querySelectorAll(".hero-tree").length, 1);
  assert.equal(doc.querySelectorAll(".register-entry").length, 1);
  const previous = doc.querySelector('[aria-label="Fotografia precedentă"]');
  previous.click();
  await wait(/03 \/ 03/);
  assert.match(
    doc.querySelector(".hero-image").src,
    /^data:image\/jpeg;base64,/,
  );
  previous.dispatchEvent(
    new w.KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }),
  );
  await wait(/01 \/ 03/);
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
  w.location.hash = "#proposal/manual-demo/2";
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
    /Text de referință: 2026-12-19/,
  );
  assert.ok(doc.querySelector('a.cite[href$="/2026-12-19"]'));
});

// Artificial response variations are strictly unit-test data, never shipped in the demo or corpus.
test("populated register supports sorting and actual status; missing statuses do not invent outcomes", async (t) => {
  const fixture = structuredClone(snapshot);
  fixture.routes["/bills?page=1"] = [
    {
      id: "test-z",
      title: "Zeta test",
      status: "Test status B",
      latest_review: { risk_score: 25 },
    },
    {
      id: "test-a",
      title: "Alpha test",
      status: "Test status A",
      latest_review: { risk_score: 90 },
    },
    { id: "test-b", title: "Beta test" },
  ];
  const { w, doc, wait } = await mount(t, "", fixture);
  await wait(/Zeta test/);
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
test("merge reviews across historical and latest payloads; impact uses historical base date and parser evidence", async (t) => {
  const fixture = structuredClone(snapshot);
  fixture.routes["/change-sets/manual-demo"].latest_review = {
    review_id: "new",
    revision: 2,
    status: "done",
    risk_score: 15,
  };
  const old = fixture.routes["/change-sets/manual-demo?revision=1"];
  old.reviews = [];
  old.title = "Titlu din prima revizie";
  old.ops[0].confidence = "model";
  old.ops[0].source = {
    act: "test-source",
    unit: "test-unit",
    quote: "Fragment de test din sursă.",
  };
  fixture.routes["/reviews/demo"].affected = ["md/cp/art-16/alin-3"];
  fixture.routes["/reviews/new"] = {
    revision: 2,
    change_set_id: "manual-demo",
    risk_score: 15,
    findings: [],
    affected: [],
  };
  const { w, doc, wait } = await mount(t, "", fixture);
  w.location.hash = "#proposal/manual-demo/1";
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
  w.location.hash = "#proposal/manual-demo/2";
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
  await wait(/Propunere nouă/);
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
  await wait(/Propunere nouă/);
  assert.equal(doc.querySelector("form input").value, "Draft retained");
  assert.equal(w.location.hash, "#edit");
});
test("refreshing a queued analysis updates the detail summary without reloading the application", async (t) => {
  const fixture = structuredClone(snapshot);
  fixture.routes["/change-sets/manual-demo"].latest_review = {
    review_id: "current",
    revision: 2,
    status: "queued",
  };
  fixture.routes["/reviews/current"] = {
    revision: 2,
    status: "queued",
    change_set_id: "manual-demo",
  };
  const { w, doc, wait } = await mount(t, "https://api.example.org", fixture);
  w.location.hash = "#proposal/manual-demo/2";
  await wait(/Obiectul propunerii/);
  doc.querySelector("#detail-tab-2").click();
  await wait(/Actualizează/);
  fixture.routes["/reviews/current"] = {
    revision: 2,
    status: "done",
    result: {
      revision: 2,
      change_set_id: "manual-demo",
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
  assert.equal(w.location.hash, "#proposal/manual-demo/2");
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
  w.location.hash = "#review/demo/2";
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
    /@2009-04-14/,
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

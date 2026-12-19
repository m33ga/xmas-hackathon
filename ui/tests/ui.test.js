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
async function mount(t, origin = "") {
  const { window: w } = new JSDOM('<div id="root"></div>', {
    url: "https://example.org/xmas-hackathon/",
    runScripts: "outside-only",
  });
  t.after(() => w.close());
  const output = await build({
    entryPoints: ["src/main.jsx"],
    bundle: true,
    jsx: "automatic",
    write: false,
    outfile: "app.js",
    define: {
      API_ORIGIN: JSON.stringify(origin),
      DEMO: JSON.stringify(!origin),
      SAMPLE: JSON.stringify(snapshot),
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
    if (url === "./snapshot.json") return json(snapshot);
    const path = url.split("/api/v1")[1];
    return json(snapshot.routes[path] || snapshot.routes[path.split("?")[0]]);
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
  await wait(/Analiză anterioară/);
  doc.querySelector(".entry").click();
  await wait(/Risc 36/);
  assert.match(doc.body.textContent, /Revizie anterioară/);
  doc.querySelectorAll(".cite")[1].click();
  await wait(/mai puțin gravă/);
  w.location.hash = "#search/gravă/2026-12-19%7Ctext";
  await wait(/Fragment din exemplul/);
  w.location.hash = "#proposal/manual-demo/1";
  await wait(/Text propus/);
  doc.querySelector("button").click();
  await wait(/va avea următorul/);
});
test("member can publish an edit and revise it", async (t) => {
  const { w, doc, wait, posts } = await mount(t, "https://api.example.org");
  await wait(/Codul fiscal/);
  w.location.hash = "#login";
  await wait(/Token personal/);
  doc.querySelector("input").value = "test";
  doc.querySelector("button").click();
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

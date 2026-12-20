import { test } from "node:test";
import assert from "node:assert/strict";
import { actName, provisionLabel, riskBand, wordDiff } from "../src/format.js";
import { client } from "../src/api.js";

test("provision ids read as Romanian citations", () => {
  assert.equal(actName("cp"), "Codul penal");
  assert.equal(actName("lege-2017-93"), "Legea nr. 93/2017");
  assert.equal(
    actName("registru-2019-985"),
    "Registrul de stat al actelor juridice",
  );
  assert.equal(
    provisionLabel("md/cp/art-106-1/alin-2"),
    "Codul penal, art. 106¹ alin. (2)",
  );
});

test("word diff marks only the changed words", () => {
  const parts = wordDiff(
    "amendă de la 500 la 1.500",
    "amendă de la 1.000 la 3.000",
  );
  const changed = parts.filter((part) => part.kind !== "same");
  assert.deepEqual(
    changed.map((part) => [part.kind, part.text.trim()]),
    [
      ["del", "500"],
      ["ins", "1.000"],
      ["del", "1.500"],
      ["ins", "3.000"],
    ],
  );
  assert.equal(
    parts
      .filter((part) => part.kind !== "del")
      .map((part) => part.text)
      .join(""),
    "amendă de la 1.000 la 3.000",
  );
});

test("risk bands follow the score thresholds and keep missing scores apart", () => {
  assert.equal(riskBand(null), "none");
  assert.equal(riskBand(10), "low");
  assert.equal(riskBand(30), "medium");
  assert.equal(riskBand(60), "high");
});

test("requesting a review posts with the member token and needs a review id", async () => {
  const origin = "https://api.example.test";
  const api = client(origin, "./export", async (url, options) => {
    assert.equal(url, origin + "/api/v1/reviews");
    assert.equal(options.method, "POST");
    assert.equal(options.headers.Authorization, "Bearer test");
    assert.deepEqual(JSON.parse(options.body), {
      change_set_id: "manual-1",
      revision: 2,
    });
    return Response.json(
      { review_id: "r-1", status: "queued" },
      { status: 202 },
    );
  });
  const result = await api.requestReview("manual-1", 2, "test");
  assert.equal(result.review_id, "r-1");
  await assert.rejects(api.requestReview("manual-1", 2, ""));
});

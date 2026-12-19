import { test } from "node:test";
import assert from "node:assert/strict";
import { resolveApiOrigin } from "../build-config.js";

test("local live build defaults to local API, never the public tunnel", () => {
  assert.equal(resolveApiOrigin("", { local: true }), "http://127.0.0.1:8000");
  assert.equal(resolveApiOrigin("http://localhost:8001", { local: true }), "http://localhost:8001");
  assert.equal(resolveApiOrigin("http://[::1]:8000", { local: true }), "http://[::1]:8000");
  assert.throws(() => resolveApiOrigin("https://api.example.org", { local: true }), /loopback/);
  assert.throws(() => resolveApiOrigin("http://192.168.1.1:8000", { local: true }), /loopback/);
});

test("public build still requires HTTPS and validates the origin", () => {
  assert.equal(resolveApiOrigin("https://api.example.org"), "https://api.example.org");
  assert.equal(resolveApiOrigin(""), "");
  assert.throws(() => resolveApiOrigin("http://127.0.0.1:8000"), /HTTPS/);
  assert.throws(() => resolveApiOrigin("https://example.org/api"), /origin/);
  assert.throws(() => resolveApiOrigin("http://localhost:8000/", { local: true }), /origin/);
  assert.throws(() => resolveApiOrigin("http://alice:pw@localhost:8000", { local: true }), /origin/);
  assert.throws(() => resolveApiOrigin("", { demo: true, local: true }), /Choose/);
});

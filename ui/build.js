import { build } from "esbuild";
import { readFile, mkdir, copyFile, rm } from "node:fs/promises";
const demo = process.argv.includes("--demo");
const api = demo ? "" : process.env.UI_API_ORIGIN || "";
if (api && (new URL(api).origin !== api || !api.startsWith("https://")))
  throw Error("Expected HTTPS origin");
await rm("dist", { recursive: true, force: true });
await mkdir("dist");
await copyFile("index.html", "dist/index.html");
if (!demo && process.env.UI_EXPORT)
  await copyFile(process.env.UI_EXPORT, "dist/snapshot.json");
await build({
  entryPoints: ["src/main.jsx"],
  bundle: true,
  assetNames: "assets/[name]-[hash]",
  loader: {
    ".jpg": process.argv.includes("--standalone") ? "dataurl" : "file",
  },
  jsx: "automatic",
  outfile: "dist/app.js",
  minify: true,
  define: {
    API_ORIGIN: JSON.stringify(api),
    DEMO: JSON.stringify(demo),
    SAMPLE: demo ? await readFile("tests/sample.json", "utf8") : "null",
  },
});

import { build } from "esbuild";
import { readFile, mkdir, copyFile, cp, rm } from "node:fs/promises";
import { resolveApiOrigin } from "./build-config.js";
const demo = process.argv.includes("--demo");
const local = process.argv.includes("--local");
const api = resolveApiOrigin(process.env.UI_API_ORIGIN, { demo, local });
await rm("dist", { recursive: true, force: true });
await mkdir("dist");
await copyFile("index.html", "dist/index.html");
const exportDirectory = demo ? "" : process.env.UI_EXPORT;
const exportBase = demo
  ? ""
  : process.env.UI_EXPORT_BASE || (exportDirectory ? "./export" : "");
if (exportDirectory && exportBase !== "./export")
  throw Error(
    "Use either UI_EXPORT for a local export directory or UI_EXPORT_BASE for a hosted export.",
  );
if (exportDirectory) {
  JSON.parse(await readFile(exportDirectory + "/index.json", "utf8"));
  await cp(exportDirectory, "dist/export", { recursive: true });
}
await build({
  entryPoints: ["src/main.jsx"],
  bundle: true,
  assetNames: "assets/[name]-[hash]",
  loader: {
    ".woff2": process.argv.includes("--standalone") ? "dataurl" : "file",
    ".svg": process.argv.includes("--standalone") ? "dataurl" : "file",
  },
  jsx: "automatic",
  outfile: "dist/app.js",
  minify: true,
  define: {
    API_ORIGIN: JSON.stringify(api),
    EXPORT_BASE: JSON.stringify(exportBase),
    DEMO: JSON.stringify(demo),
    SAMPLE: demo ? await readFile("tests/sample.json", "utf8") : "null",
  },
});

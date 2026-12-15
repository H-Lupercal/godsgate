import { build } from "esbuild";
import fs from "node:fs";
const out = "app/vendor/";
fs.mkdirSync(out, { recursive: true });
await build({
  stdin: {
    contents: `import Papa from 'papaparse';import UTIF from 'utif';import * as fflate from 'fflate';import {readSheet} from 'read-excel-file/browser';Object.assign(window,{Papa,UTIF,fflate,readSheet});`,
    resolveDir: process.cwd(),
  },
  bundle: true,
  format: "iife",
  platform: "browser",
  outfile: out + "libs.js",
  legalComments: "eof",
});
for (const [src, dest] of [
  ["fflate/umd/index.js", "fflate.cjs"],
  ["pdfjs-dist/build/pdf.mjs", "pdf.mjs"],
  ["pdfjs-dist/build/pdf.worker.mjs", "pdf.worker.mjs"],
  ["h5wasm/dist/esm", "h5"],
])
  fs.cpSync("node_modules/" + src, out + dest, { recursive: true });
for (const dep of [
  "fflate",
  "papaparse",
  "utif",
  "pako",
  "read-excel-file",
  "pdfjs-dist",
  "h5wasm",
  "worker-f",
]) {
  const folder = "node_modules/" + dep;
  const license = fs.readdirSync(folder).find((x) => /^licen[cs]e/i.test(x));
  if (license)
    fs.copyFileSync(folder + "/" + license, out + dep + ".LICENSE.txt");
}

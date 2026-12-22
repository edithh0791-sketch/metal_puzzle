import { existsSync } from "node:fs";
import { build } from "esbuild";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import { dirname } from "node:path";
const source = process.env.COLLECTION || "../studio/collection.json";
const target = process.env.OUTPUT || "../studio/index.html";
const data = JSON.parse(await readFile(source, "utf8"));
const atlas = JSON.parse(
  await readFile(process.env.ATLAS || "../studio/openings.json", "utf8"),
);
const font = await readFile(
  "./node_modules/pretendard/dist/web/variable/woff2/PretendardVariable.woff2",
);
const licenses = await Promise.all(
  [
    "chess.js/LICENSE",
    "react/LICENSE",
    "react-dom/LICENSE",
    "scheduler/LICENSE",
    "lucide-react/LICENSE",
    "pretendard/dist/LICENSE.txt",
  ].map(
    async (file) =>
      file + "\n" + (await readFile("node_modules/" + file, "utf8")),
  ),
);
licenses.push(
  "Lichess broadcast archive, Lichess and broadcast contributors.\nhttps://database.lichess.org/#broadcasts\nOpening statistics recomputed from Kingfisher Elite v4. The adapted OTB statistics are licensed under CC BY-SA 4.0.\nhttps://creativecommons.org/licenses/by-sa/4.0/",
);
const common = {
  bundle: true,
  write: false,
  minify: true,
  legalComments: "inline",
  target: ["es2022"],
};

async function render(entry, style, title, target, content) {
  const js = await build({
    ...common,
    entryPoints: [entry],
    format: "iife",
    define: { "process.env.NODE_ENV": '"production"' },
  });
  const css = await build({ ...common, entryPoints: [style] });
  const datasets = Object.entries(content)
    .map(
      ([name, obj]) =>
        '<script type="application/json" id="' +
        name +
        '">' +
        JSON.stringify(obj).replaceAll("<", "\\u003c") +
        "</script>",
    )
    .join("\n");
  const html = `<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<meta name="color-scheme" content="light dark"/>
<title>${title}</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'%3E%3Crect width='100' height='100' rx='20' fill='%23165d48'/%3E%3Ctext x='10' y='81' font-size='82' fill='white'%3E%E2%99%9E%3C/text%3E%3C/svg%3E"/>
<style>@font-face{font-family:Pretendard;src:url(data:font/woff2;base64,${font.toString("base64")}) format('woff2');font-weight:45 920;font-display:swap}${css.outputFiles[0].text}</style>
</head>
<body>
<div id="app"><noscript>체스판을 보려면 JavaScript를 허용하세요.</noscript></div>
${datasets}
<script>${js.outputFiles[0].text.replaceAll(/<\/script/gi, "<\\/script")}</script>
<script type="text/plain" id="licenses">${licenses.join("\n\n").replaceAll(/<\/script/gi, "<\\/script")}</script>
</body></html>\n`;
  await mkdir(dirname(target), { recursive: true });
  await writeFile(target, html);
  console.log(target, Buffer.byteLength(html), "bytes");
}

await render("src/App.tsx", "src/style.css", "Metal Puzzle", target, {
  atlas,
  collection: data,
});
const pilot = process.env.TRIAL || "../studio/trial.json";
if (process.env.TRIAL || (!process.env.COLLECTION && existsSync(pilot))) {
  const trial = JSON.parse(await readFile(pilot, "utf8"));
  await render(
    "src/Trial.tsx",
    "src/trial.css",
    "Metal Puzzle · 체스 평가",
    dirname(target) + "/trial.html",
    { trial },
  );
}

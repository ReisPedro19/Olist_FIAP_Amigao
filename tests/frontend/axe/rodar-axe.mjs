// Roda o axe-core (WCAG 2.0/2.1 A e AA) sobre Prototipo/amostras/componentes.html em
// Chromium real, porque a regra de contraste não funciona em jsdom (ADR-002, item 7).
// Também confere alvos de 44 × 44 px nos controles e a ausência de rolagem horizontal.
// Requer: npm i --no-save playwright @axe-core/playwright (a escolha do runner final é do qa-testes).
// Uso: node tests/frontend/axe/rodar-axe.mjs [pagina.html] [--reduzido]
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { AxeBuilder } from "@axe-core/playwright";

const RAIZ = fileURLToPath(new URL("../../../Prototipo/", import.meta.url));
const TIPOS = { ".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml", ".woff2": "font/woff2" };
const args = process.argv.slice(2);
const pagina = args.find((a) => !a.startsWith("--")) ?? "amostras/componentes.html";
const reduzido = args.includes("--reduzido");

const servidor = createServer(async (req, res) => {
  const caminho = normalize(join(RAIZ, decodeURIComponent(new URL(req.url, "http://x").pathname)));
  if (!caminho.startsWith(RAIZ)) return res.writeHead(403).end();
  try {
    const corpo = await readFile(caminho);
    res.writeHead(200, { "content-type": TIPOS[extname(caminho)] ?? "application/octet-stream" }).end(corpo);
  } catch {
    res.writeHead(404).end();
  }
});
await new Promise((ok) => servidor.listen(0, "127.0.0.1", ok));
const url = `http://127.0.0.1:${servidor.address().port}/${pagina}`;

const navegador = await chromium.launch();
let falhas = 0;
for (const largura of [360, 1024]) {
  const ctx = await navegador.newContext({ viewport: { width: largura, height: 800 }, reducedMotion: reduzido ? "reduce" : "no-preference" });
  const p = await ctx.newPage();
  await p.goto(url, { waitUntil: "load" });
  const r = await new AxeBuilder({ page: p }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  console.log(`[${largura}px${reduzido ? ", movimento reduzido" : ""}] axe: ${r.violations.length} violações, ${r.passes.length} regras aprovadas`);
  for (const v of r.violations) {
    console.log(`  - ${v.id} (${v.impact}): ${v.help} em ${v.nodes.map((n) => n.target.join(" ")).join("; ")}`);
    falhas++;
  }
  const pequenos = await p.$$eval("button, a[href], [role=button]", (els) =>
    els
      .map((e) => ({ e, r: e.getBoundingClientRect() }))
      .filter(({ r }) => r.width > 0 && (r.width < 43.5 || r.height < 43.5))
      .map(({ e, r }) => `${e.outerHTML.slice(0, 60)} ${Math.round(r.width)}x${Math.round(r.height)}`),
  );
  for (const s of pequenos) { console.log(`  - alvo menor que 44x44: ${s}`); falhas++; }
  const rolagem = await p.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
  if (rolagem) { console.log("  - rolagem horizontal"); falhas++; }
  await ctx.close();
}
await navegador.close();
servidor.close();
process.exit(falhas ? 1 : 0);

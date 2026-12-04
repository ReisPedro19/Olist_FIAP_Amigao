// Verificações da grade responsiva em navegador real (FE Req 17.2 a 17.7): colunas por largura,
// largura máxima de 1280 px centralizada, formulário primeiro, ação fixa e ausência de rolagem
// horizontal de 360 a 1920 px, em retrato e paisagem. Uso: node tests/frontend/axe/grade-navegador.mjs
import { chromium } from "playwright";
import { AxeBuilder } from "@axe-core/playwright";
import { iniciarServidor } from "./servidor.mjs";
const { servidor, origem } = await iniciarServidor();
const navegador = await chromium.launch();
let falhas = 0;
const ok = (condicao, texto) => {
  console.log(`${condicao ? "ok  " : "FALHA"} ${texto}`);
  if (!condicao) falhas++;
};
const medir = async (largura, altura) => {
  const p = await (await navegador.newContext({ viewport: { width: largura, height: altura } })).newPage();
  await p.goto(`${origem}/amostras/grade.html`, { waitUntil: "load" });
  return p;
};
const colunas = (p, seletor) =>
  p.$eval(seletor, (e) => getComputedStyle(e).gridTemplateColumns.split(" ").length);
const esperado = (w) => ({ cards: w < 768 ? 1 : w < 1440 ? 2 : 3, amigao: w < 1024 ? 1 : 2 });
for (const w of [360, 480, 767, 768, 1023, 1024, 1439, 1440, 1920]) {
  const p = await medir(w, 900);
  const e = esperado(w);
  ok((await colunas(p, "#cards")) === e.cards, `${w} px: ${e.cards} coluna(s) de Cards`);
  ok((await colunas(p, "#amigao")) === e.amigao, `${w} px: Amigão em ${e.amigao} coluna(s)`);
  const { form, analise } = await p.evaluate(() => ({
    form: document.getElementById("formulario").getBoundingClientRect(),
    analise: document.getElementById("analise").getBoundingClientRect(),
  }));
  ok(e.amigao === 1 ? form.top < analise.top : form.left < analise.left && Math.abs(form.top - analise.top) < 2, `${w} px: formulário vem primeiro`);
  const largura = await p.$eval("main", (m) => m.getBoundingClientRect().width);
  ok(largura <= 1280.5, `${w} px: conteúdo com ${Math.round(largura)} px (máximo 1280)`);
  if (w > 1280 + 240) {
    const { esq, dir } = await p.$eval("main", (m) => ({ esq: m.getBoundingClientRect().left, dir: innerWidth - m.getBoundingClientRect().right }));
    ok(esq > 0 && Math.abs(esq - dir) < 2, `${w} px: conteúdo centralizado (${Math.round(esq)} / ${Math.round(dir)})`);
  }
  ok(!(await p.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)), `${w} px: sem rolagem horizontal`);
  const pos = await p.$eval("#acao", (a) => getComputedStyle(a).position);
  ok(w < 768 ? pos === "fixed" : pos === "static", `${w} px: ação ${w < 768 ? "fixa na base" : "no fluxo"} (${pos})`);
  if (w < 768) {
    await p.evaluate(() => scrollTo(0, 0));
    const r = await p.$eval("#acao", (a) => a.getBoundingClientRect());
    ok(r.bottom <= 900.5 && r.bottom >= 899, `${w} px: ação visível na base mesmo no topo da rolagem (${Math.round(r.bottom)})`);
  }
  const axe = await new AxeBuilder({ page: p }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  ok(axe.violations.length === 0, `${w} px: axe sem violações${axe.violations.map((v) => " " + v.id).join("")}`);
  await p.context().close();
}
// Paisagem: celular girado (667 x 375) e tablet girado (1024 x 768) sem rolagem horizontal.
for (const [w, h] of [[667, 375], [1024, 768], [812, 375]]) {
  const p = await medir(w, h);
  ok(!(await p.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)), `paisagem ${w}x${h}: sem rolagem horizontal`);
  if (w < 768) {
    const pos = await p.$eval("#acao", (a) => getComputedStyle(a).position);
    ok(pos === "static", `paisagem ${w}x${h}: ação volta ao fluxo (${pos})`);
  }
  await p.context().close();
}
await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTudo certo." : `\n${falhas} falha(s).`);
process.exit(falhas === 0 ? 0 : 1);

// Verificações de listas, lista e detalhe, paginação e tabela em navegador real (FE Req 11.1 a 11.7):
// axe, linhas de 56 px, linha selecionada, lado a lado a partir de 1024 px, detalhe em tela própria
// com "voltar para a lista", cabeçalho fixo, colunas numéricas à direita, linhas como Cards abaixo de
// 768 px e paginação acima de 20 itens. Uso: node tests/frontend/axe/lista-navegador.mjs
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
const abrir = async (largura, n = 25) => {
  const p = await (await navegador.newContext({ viewport: { width: largura, height: 900 } })).newPage();
  await p.goto(`${origem}/amostras/lista.html?n=${n}`, { waitUntil: "load" });
  await p.waitForFunction(() => window.ligacao);
  return p;
};
const axe = async (p, rotulo) => {
  const r = await new AxeBuilder({ page: p }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  ok(r.violations.length === 0, `${rotulo}: axe sem violações${r.violations.map((v) => ` ${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(",")}`).join(";")}`);
};
const visivel = (p, s) => p.locator(s).first().isVisible();
for (const w of [360, 767, 768, 1023, 1024, 1440]) {
  const p = await abrir(w);
  await axe(p, `${w} px (detalhe)`);
  if (w < 1024) {
    await p.evaluate(() => window.definirVista("lista"));
    await axe(p, `${w} px (lista)`);
  }
  ok(!(await p.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)), `${w} px: sem rolagem horizontal`);
  await p.context().close();
}
// Linhas (Req 11.1, 11.2).
{
  const p = await abrir(1280);
  const alturas = await p.$$eval(".lista__linha", (ls) => ls.map((l) => l.getBoundingClientRect().height));
  ok(alturas.length === 20 && alturas.every((a) => a >= 55.5), `20 linhas na página, todas com 56 px ou mais (${Math.min(...alturas)})`);
  const div = await p.$$eval(".lista__item + .lista__item", (is) => is.slice(0, 2).map((i) => getComputedStyle(i).borderTopWidth));
  ok(div.every((d) => d === "1px"), "divisores de 1 px entre as linhas");
  const sel = await p.$eval("[data-item=caso-2]", (l) => { const s = getComputedStyle(l); return { borda: s.borderLeftColor, larg: s.borderLeftWidth, fundo: s.backgroundColor, atual: l.getAttribute("aria-current") }; });
  const marca = await p.evaluate(() => { const t = document.createElement("i"); t.style.color = "var(--cor-marca)"; document.body.appendChild(t); return getComputedStyle(t).color; });
  ok(sel.borda === marca && sel.larg === "4px" && sel.atual === "true" && sel.fundo !== "rgba(0, 0, 0, 0)", `linha selecionada: borda lateral marca, realce e aria-current (${sel.borda}, ${sel.larg}, ${sel.fundo})`);
  const outra = await p.$eval("[data-item=caso-3]", (l) => getComputedStyle(l).borderLeftColor);
  ok(outra === "rgba(0, 0, 0, 0)", "linha não selecionada sem borda lateral colorida");
  await p.context().close();
}
// Lado a lado a partir de 1024 px (Req 11.3).
for (const w of [1024, 1440]) {
  const p = await abrir(w);
  const g = await p.evaluate(() => ({ l: document.querySelector(".lista-detalhe__lista").getBoundingClientRect().toJSON(), d: document.querySelector(".lista-detalhe__detalhe").getBoundingClientRect().toJSON() }));
  ok(g.l.width > 0 && g.d.width > 0 && g.l.right <= g.d.left + 1 && Math.abs(g.l.top - g.d.top) < 2, `${w} px: lista e detalhe lado a lado`);
  ok(!(await visivel(p, ".lista-detalhe__detalhe > .botao")), `${w} px: sem "voltar para a lista"`);
  await p.context().close();
}
// Detalhe em tela própria abaixo de 1024 px (Req 11.4).
{
  const p = await abrir(800);
  ok(!(await visivel(p, ".lista-detalhe__lista")) && (await visivel(p, ".lista-detalhe__detalhe")), "800 px: só o detalhe aparece");
  ok((await p.locator(".lista-detalhe__detalhe > .botao").innerText()).includes("voltar para a lista"), 'ação "voltar para a lista"');
  await p.click(".lista-detalhe__detalhe > .botao");
  ok((await visivel(p, ".lista-detalhe__lista")) && !(await visivel(p, ".lista-detalhe__detalhe")), "voltar mostra a lista");
  ok(await p.evaluate(() => document.activeElement?.getAttribute("data-item") === "caso-2"), "foco volta à linha selecionada");
  await p.click("[data-item=caso-5]");
  ok((await p.evaluate(() => window.selecionado)) === "caso-5", "clicar numa linha seleciona e avisa quem chamou");
  ok(!(await visivel(p, ".lista-detalhe__lista")) && (await visivel(p, ".lista-detalhe__detalhe")), "clicar abre o detalhe");
  ok((await p.getAttribute("[data-item=caso-5]", "aria-current")) === "true" && (await p.getAttribute("[data-item=caso-2]", "aria-current")) === null, "só uma linha com aria-current");
  await p.evaluate(() => window.definirVista("detalhe"));
  ok(await p.evaluate(() => document.activeElement?.tagName === "H1"), "foco no título do detalhe");
  await p.context().close();
}
// Paginação (Req 11.7).
{
  const p = await abrir(1024, 25);
  const txt = await p.locator(".paginacao").innerText();
  ok(/Mostrando 1 a 20 de 25 casos/.test(txt) && /Página 1 de 2/.test(txt), `paginação informa o total: ${txt.replace(/\n/g, " ")}`);
  ok((await p.getByRole("navigation", { name: "Paginação" }).count()) === 1, "paginação é uma região de navegação nomeada");
  ok(await p.locator("#paginacao-anterior").isDisabled(), "anterior desabilitado na primeira página");
  const q = await abrir(1024, 20);
  ok((await q.locator(".paginacao").count()) === 0 && (await q.locator(".lista__linha").count()) === 20, "20 itens: sem paginação");
  await q.context().close();
  const r = await abrir(1024, 21);
  ok((await r.locator(".paginacao").count()) === 1 && (await r.locator(".lista__linha").count()) === 20, "21 itens: paginado, 20 por página");
  ok((await r.locator(".paginacao").innerText()).includes("de 21 casos"), "total 21 informado");
  await r.context().close();
  await p.context().close();
}
// Tabela (Req 11.5).
{
  const p = await abrir(1280);
  ok((await p.locator("table caption").count()) === 1 && (await p.locator("thead th[scope=col]").count()) === 3 && (await p.locator("tbody th[scope=row]").count()) === 30, "tabela semântica: caption, th col e th row");
  const alinh = await p.$$eval("thead th", (ths) => ths.map((t) => getComputedStyle(t).textAlign));
  const alinhTd = await p.$$eval("tbody tr:first-child td", (tds) => tds.map((t) => getComputedStyle(t).textAlign));
  ok(JSON.stringify(alinh) === JSON.stringify(["left", "right", "right"]) && JSON.stringify(alinhTd) === JSON.stringify(["right", "right"]), `colunas numéricas à direita (${alinh}; ${alinhTd})`);
  const regiao = p.locator("#t-regiao");
  await regiao.scrollIntoViewIfNeeded();
  const antes = await p.$eval("#t thead th", (t) => t.getBoundingClientRect().top);
  await regiao.evaluate((r) => (r.scrollTop = 400));
  const depois = await p.$eval("#t thead th", (t) => t.getBoundingClientRect().top);
  const topoRegiao = await regiao.evaluate((r) => r.getBoundingClientRect().top);
  ok(Math.abs(antes - depois) < 1 && Math.abs(depois - topoRegiao) < 3, `cabeçalho fixo durante a rolagem (${Math.round(antes)} → ${Math.round(depois)})`);
  ok((await regiao.getAttribute("tabindex")) === "0" && (await regiao.getAttribute("role")) === "region", "região rolável focável por teclado");
  const linha = await p.$eval("#t tbody tr:nth-child(3)", (t) => t.getBoundingClientRect().width);
  ok(linha > 500, "em 1280 px a linha é de tabela (não Card)");
  await p.context().close();
}
// Linhas como Cards abaixo de 768 px (Req 11.6).
{
  const p = await abrir(767);
  const r = await p.evaluate(() => {
    const tr = document.querySelector("#t tbody tr");
    const s = getComputedStyle(tr);
    const c = getComputedStyle(tr.querySelector("td"), "::before");
    return { display: s.display, raio: s.borderTopLeftRadius, borda: s.borderTopWidth, rotulo: c.content, flex: getComputedStyle(tr.querySelector("td")).display, papel: tr.getAttribute("role"), cab: document.querySelector("#t thead").getBoundingClientRect().width };
  });
  ok(r.display === "block" && r.raio === "16px" && r.borda === "1px", `linha como Card empilhado (${r.display}, raio ${r.raio})`);
  ok(r.rotulo.includes("Preço sugerido") && r.flex === "flex", `célula com rótulo e valor (${r.rotulo})`);
  ok(r.papel === "row" && (await p.getByRole("row").count()) > 0, "papéis ARIA preservam a semântica de tabela");
  ok(r.cab <= 1, "cabeçalho visual oculto, mantido para leitores de tela");
  await p.context().close();
  const q = await abrir(768);
  ok((await q.$eval("#t tbody tr", (t) => getComputedStyle(t).display)) === "table-row", "768 px: volta a ser tabela");
  await q.context().close();
}
await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTudo certo." : `\n${falhas} falha(s).`);
process.exit(falhas === 0 ? 0 : 1);

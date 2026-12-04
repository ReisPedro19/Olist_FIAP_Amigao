// Verificações da estrutura da página que dependem de navegador real (FE Req 4, 5, 17.5, 20):
// axe nos três modos da barra, modo por largura, menu sobreposto (foco preso, Esc, foco de volta),
// link "pular", título da aba, foco no h1 ao trocar de tela, aviso fechável e rolagem horizontal.
// Requer: npm i --no-save playwright @axe-core/playwright. Uso: node tests/frontend/axe/layout-navegador.mjs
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
const abrir = async (largura, altura = 800) => {
  const ctx = await navegador.newContext({ viewport: { width: largura, height: altura } });
  const p = await ctx.newPage();
  await p.goto(`${origem}/amostras/layout.html`, { waitUntil: "load" });
  await p.waitForFunction(() => window.layout);
  return p;
};
const modos = [
  [360, "sobreposta"],
  [767, "sobreposta"],
  [768, "recolhida"],
  [1023, "recolhida"],
  [1024, "completa"],
  [1440, "completa"],
  [1920, "completa"],
];
for (const [largura, modo] of modos) {
  const p = await abrir(largura);
  ok((await p.getAttribute(".app", "data-modo")) === modo, `${largura} px: barra ${modo}`);
  const r = await new AxeBuilder({ page: p }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  ok(r.violations.length === 0, `${largura} px: axe sem violações${r.violations.map((v) => ` ${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(",")}`).join(";")}`);
  ok(!(await p.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)), `${largura} px: sem rolagem horizontal`);
  const pequenos = await p.$$eval("button, a[href], select", (els) =>
    els
      .map((e) => ({ e, r: e.getBoundingClientRect() }))
      .filter(({ r }) => r.width > 0 && (r.width < 43.5 || r.height < 43.5))
      .map(({ e, r }) => `${e.className} ${Math.round(r.width)}x${Math.round(r.height)}`),
  );
  ok(pequenos.length === 0, `${largura} px: alvos de 44x44 px${pequenos.length ? ": " + pequenos.join("; ") : ""}`);
  await p.context().close();
}
// Barra recolhida: rótulos fora da vista, mas presentes para leitores de tela (Req 5.7).
{
  const p = await abrir(900);
  const larg = await p.$eval("#barra-lateral", (e) => e.getBoundingClientRect().width);
  ok(larg <= 64, `recolhida: barra com ${larg} px`);
  const r = await p.$eval(".nav-item__rotulo", (e) => e.getBoundingClientRect().width);
  ok(r <= 1, "recolhida: rótulo fora da vista");
  const nome = await p.getByRole("link", { name: "Amigão" }).count();
  ok(nome === 1, "recolhida: link ainda tem nome acessível");
  await p.context().close();
}
// Menu sobreposto (Req 5.8, 5.9).
{
  const p = await abrir(400);
  ok(!(await p.locator("#barra-lateral").isVisible()), "sobreposta: barra oculta ao carregar");
  await p.click(".cabecalho__menu");
  ok(await p.locator("#barra-lateral").isVisible(), "sobreposta: abre pelo botão");
  ok((await p.getAttribute(".cabecalho__menu", "aria-expanded")) === "true", "sobreposta: aria-expanded=true");
  ok((await p.getAttribute("#barra-lateral", "role")) === "dialog", "sobreposta: role=dialog");
  ok(await p.evaluate(() => document.getElementById("barra-lateral").contains(document.activeElement)), "sobreposta: foco entra na barra");
  let dentro = true;
  for (let i = 0; i < 14; i++) {
    await p.keyboard.press("Tab");
    dentro &&= await p.evaluate(() => document.getElementById("barra-lateral").contains(document.activeElement));
  }
  for (let i = 0; i < 14; i++) {
    await p.keyboard.press("Shift+Tab");
    dentro &&= await p.evaluate(() => document.getElementById("barra-lateral").contains(document.activeElement));
  }
  ok(dentro, "sobreposta: foco preso na barra com Tab e Shift+Tab");
  await p.keyboard.press("Escape");
  ok(!(await p.locator("#barra-lateral").isVisible()), "sobreposta: Esc fecha");
  ok(await p.evaluate(() => document.activeElement?.classList.contains("cabecalho__menu")), "sobreposta: foco volta ao botão do menu");
  ok((await p.getAttribute(".cabecalho__menu", "aria-expanded")) === "false", "sobreposta: aria-expanded=false");
  await p.click(".cabecalho__menu");
  await p.click(".nav-item[data-tela=amigao]");
  ok(!(await p.locator("#barra-lateral").isVisible()), "sobreposta: escolher um item fecha o menu");
  await p.setViewportSize({ width: 1100, height: 800 });
  await p.waitForFunction(() => document.querySelector(".app").dataset.modo === "completa");
  ok((await p.getAttribute(".app", "data-modo")) === "completa" && (await p.locator("#barra-lateral").isVisible()), "redimensionar para 1100 px mostra a barra completa");
  await p.context().close();
}
// Link "pular", título da aba, foco no h1 e aria-current (Req 5.3, 5.10, 20.3, 20.4).
{
  const p = await abrir(1280);
  await p.keyboard.press("Tab");
  ok(await p.evaluate(() => document.activeElement?.classList.contains("pular-conteudo")), "primeiro Tab cai no link para pular");
  ok(await p.locator(".pular-conteudo").isVisible(), "link para pular visível com foco");
  await p.keyboard.press("Enter");
  ok(await p.evaluate(() => document.activeElement?.id === "principal" || location.hash === "#principal"), "pular leva ao conteúdo");
  ok((await p.title()) === "Início | Olist Intelligent Marketplace", `título da aba: ${await p.title()}`);
  await p.evaluate(() => window.selecionarTela("amigao"));
  ok((await p.title()) === "Amigão | Olist Intelligent Marketplace", `título da aba após trocar: ${await p.title()}`);
  ok(await p.evaluate(() => document.activeElement?.tagName === "H1"), "foco no h1 ao trocar de tela");
  ok((await p.locator("[aria-current=page]").count()) === 1 && (await p.getAttribute("[aria-current=page]", "data-tela")) === "amigao", "aria-current só na tela ativa");
  ok((await p.locator("h1").count()) === 1, "um h1 por tela");
  for (const regiao of ["banner", "navigation", "main", "contentinfo"]) {
    ok((await p.getByRole(regiao).count()) >= 1, `região ${regiao}`);
  }
  const foco = await p.evaluate(() => {
    document.querySelector(".nav-item").focus();
    const c = getComputedStyle(document.querySelector(".nav-item"));
    return parseFloat(c.outlineWidth);
  });
  ok(foco >= 2, `foco visível de ${foco} px na barra lateral`);
  // Aviso informativo fecha, o foco vai ao título e o fixo permanece (Req 4.5).
  ok((await p.locator(".barra-aviso[data-fechavel=nao]").count()) === 1, "aviso de Modo_Simulado sem botão de fechar");
  await p.click(".barra-aviso[data-fechavel=sim] .barra-aviso__fechar");
  ok((await p.locator(".barra-aviso").count()) === 1, "aviso informativo some ao fechar");
  ok(await p.evaluate(() => document.activeElement?.tagName === "H1"), "foco no h1 após fechar o aviso");
  await p.reload({ waitUntil: "load" });
  await p.waitForFunction(() => window.layout);
  ok((await p.locator(".barra-aviso").count()) === 1, "aviso fechado continua fechado na sessão");
  await p.context().close();
}
await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTudo certo." : `\n${falhas} falha(s).`);
process.exit(falhas === 0 ? 0 : 1);

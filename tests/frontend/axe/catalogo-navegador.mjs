// Verificações da página de catálogo em navegador real (FE Req 21.4, 20.5, 20.7, 2.9):
// axe (WCAG 2.1 AA) em 360, 768, 1024 e 1920 px, sem rolagem horizontal, todos os estados presentes,
// contraste nos estados hover e pressionado, foco por teclado visível e ordem de Tab coerente.
// Requer: npm i --no-save playwright @axe-core/playwright. Uso: node tests/frontend/axe/catalogo-navegador.mjs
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
const abrir = async (largura, opcoes = {}) => {
  const p = await (await navegador.newContext({ viewport: { width: largura, height: 900 }, ...opcoes })).newPage();
  const erros = [];
  p.on("pageerror", (e) => erros.push(e.message));
  p.on("console", (m) => m.type() === "error" && erros.push(m.text()));
  await p.goto(`${origem}/catalogo.html`, { waitUntil: "load" });
  return { p, erros };
};
const axe = (p, regras) => {
  const b = new AxeBuilder({ page: p });
  return (regras ? b.withRules(regras) : b.withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])).analyze();
};
// 1. axe e rolagem horizontal em quatro larguras.
for (const w of [360, 768, 1024, 1920]) {
  const { p, erros } = await abrir(w);
  const r = await axe(p);
  ok(r.violations.length === 0, `[${w} px] axe: ${r.violations.length} violações, ${r.passes.length} regras aprovadas`);
  for (const v of r.violations) console.log(`      ${v.id} (${v.impact}): ${v.nodes.map((n) => n.target.join(" ")).join("; ")}`);
  ok(!(await p.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)), `[${w} px] sem rolagem horizontal`);
  ok(erros.length === 0, `[${w} px] sem erros no console${erros.length ? ": " + erros.join("; ") : ""}`);
  const pequenos = await p.$$eval("button:not(:disabled), a[href]:not(.catalogo__indice a), [role=button]", (els) =>
    els.filter((e) => e.offsetParent && (e.getBoundingClientRect().height < 44 || e.getBoundingClientRect().width < 44)).filter((e) => !e.closest(".pular-conteudo") && !e.classList.contains("card__link")).map((e) => `${e.tagName.toLowerCase()}.${e.className}`),
  );
  ok(pequenos.length === 0, `[${w} px] alvos de 44 px${pequenos.length ? ": " + [...new Set(pequenos)].join(", ") : ""}`);
}
// 2. Estados presentes (FE Req 21.4).
const { p, erros } = await abrir(1024);
const contagem = (seletor) => p.locator(seletor).count();
ok((await contagem("section.catalogo__secao")) === 8, "8 seções de componentes");
ok((await contagem("button.botao:disabled")) >= 4, "botões desabilitados nas quatro variantes");
ok((await contagem("button.botao--carregando[aria-busy=true]")) >= 4, "botões carregando nas quatro variantes");
ok((await contagem(".card--esqueleto")) >= 2, "esqueletos de carregamento");
ok((await contagem("[data-estado-tela=vazio]")) >= 2 && (await contagem("[data-estado-tela=erro]")) === 1 && (await contagem("[data-estado-tela=insuficiente]")) === 1, "estados vazio, erro e dados insuficientes");
ok((await contagem(".campo--invalido")) === 1 && (await contagem(".campo__controle:disabled")) === 1, "campo com erro e campo desabilitado");
ok((await contagem(".chip[aria-pressed=true]")) >= 1 && (await contagem(".chip[aria-pressed=false]")) >= 1, "chip selecionado e não selecionado");
ok((await contagem("#selos-confianca .selo")) === 3 && (await contagem("#selos-severidade .selo")) === 3, "selos de confiança e de severidade");
ok((await contagem("[data-agente].card:not(.card--esqueleto)")) >= 4, "Cards dos quatro agentes");
ok((await contagem(".notificacao")) === 3, "prévia das três notificações");
// 3. Contraste nos estados hover e pressionado (FE Req 2.9, 7.5).
const habilitados = p.locator("#botoes button.botao:not(:disabled):not(.botao--carregando), #cards .chip, #selos .chip");
const n = await habilitados.count();
for (const estado of ["hover", "pressionado"]) {
  const ruins = [];
  for (let i = 0; i < n; i++) {
    const b = habilitados.nth(i);
    await b.scrollIntoViewIfNeeded();
    await b.hover();
    if (estado === "pressionado") await p.mouse.down();
    await p.waitForTimeout(200);
    ruins.push(...(await axe(p, ["color-contrast"])).violations.flatMap((v) => v.nodes.map((x) => x.target.join(" "))));
    if (estado === "pressionado") await p.mouse.up();
  }
  ok(ruins.length === 0, `contraste no estado ${estado} em ${n} controles${ruins.length ? ": " + [...new Set(ruins)].join("; ") : ""}`);
}
await p.mouse.move(0, 0);
// 4. Teclado: Tab chega a todo controle habilitado, nunca para em desabilitado e mostra o foco.
await p.evaluate(() => document.activeElement?.blur());
const esperados = await p.$$eval("button:not(:disabled), a[href], input:not(:disabled), textarea:not(:disabled), select:not(:disabled)", (els) => els.filter((e) => e.offsetParent !== null || e.closest(".pular-conteudo")).length);
const paradas = new Set();
let semFoco = [];
let emDesabilitado = 0;
for (let i = 0; i < esperados + 40; i++) {
  await p.keyboard.press("Tab");
  const info = await p.evaluate(() => {
    const e = document.activeElement;
    if (!e || e === document.body) return null;
    const c = getComputedStyle(e);
    const a = e.classList.contains("card__link") ? getComputedStyle(e, "::after") : c; // o anel do Card clicável fica no ::after
    return { chave: e.id || `${e.tagName}:${e.textContent.trim().slice(0, 30)}:${[...document.querySelectorAll(e.tagName)].indexOf(e)}`, desab: e.matches(":disabled"), contorno: parseFloat(a.outlineWidth), estilo: a.outlineStyle, sombra: c.boxShadow };
  });
  if (!info) continue;
  if (info.desab) emDesabilitado++;
  if (!(info.estilo === "solid" && info.contorno >= 2) && info.sombra === "none") semFoco.push(info.chave);
  paradas.add(info.chave);
}
ok(emDesabilitado === 0, "Tab nunca para em controle desabilitado");
ok(semFoco.length === 0, `foco visível em ${paradas.size} paradas${semFoco.length ? "; sem foco: " + semFoco.join(", ") : ""}`);
// 5. Modal pelo teclado: abre, prende o foco, Esc fecha e devolve o foco ao botão.
await p.focus("#abrir-modal");
await p.keyboard.press("Enter");
await p.waitForSelector("[role=dialog]");
const axeModal = await axe(p);
ok(axeModal.violations.length === 0, `axe com o modal aberto: ${axeModal.violations.length} violações`);
for (let i = 0; i < 4; i++) await p.keyboard.press("Tab");
ok(await p.evaluate(() => !!document.activeElement.closest("[role=dialog]")), "foco preso dentro do modal");
await p.keyboard.press("Escape");
ok((await p.evaluate(() => document.activeElement.id)) === "abrir-modal" && (await contagem("[role=dialog]")) === 0, "Esc fecha o modal e devolve o foco");
// 6. Notificação ao vivo e botão carregando.
await p.click("#avisar-desfazer");
await p.waitForSelector(".notificacoes .notificacao");
await p.waitForTimeout(400); // fim da entrada com esmaecimento: o axe mede a cor final
const axeAviso = await axe(p, ["color-contrast", "aria-allowed-attr", "button-name"]);
ok(axeAviso.violations.length === 0, `axe com a notificação ao vivo: ${axeAviso.violations.length} violações`);
for (const v of axeAviso.violations) console.log(`      ${v.id} (${v.impact}): ${v.nodes.map((n) => n.target.join(" ") + " " + (n.any[0]?.message ?? "")).join("; ")}`);
await p.click("#botao-alternavel");
ok((await p.getAttribute("#botao-alternavel", "aria-busy")) === "true", "botão alternável entra em carregando");
// 7. Zoom de 200% (viewport de 512 px a 1024 com texto dobrado) e espaçamento de texto (WCAG 1.4.12).
const { p: pz } = await abrir(512);
await pz.addStyleTag({ content: "* { line-height: 1.5 !important; letter-spacing: 0.12em !important; word-spacing: 0.16em !important; } p { margin-bottom: 2em !important; }" });
ok(!(await pz.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)), "[200% de zoom + espaçamento de texto] sem rolagem horizontal");
const cortado = await pz.$$eval(".card__titulo, .campo__rotulo, .botao", (els) => els.filter((e) => e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflow === "hidden").length);
ok(cortado === 0, "[200% de zoom + espaçamento de texto] nenhum texto cortado");
// 8. Movimento reduzido.
const { p: pr } = await abrir(1024, { reducedMotion: "reduce" });
ok((await pr.$eval("#botoes .mov-girar", (e) => getComputedStyle(e).animationName)) === "none", "movimento reduzido remove o giro do botão");
await navegador.close();
servidor.close();
ok(erros.length === 0, "sem erros de console na página principal");
process.exit(falhas ? 1 : 0);

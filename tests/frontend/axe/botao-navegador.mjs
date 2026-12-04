// Verificações do Botao_Pilula que dependem de navegador real (FE Req 7.5 a 7.9):
// contraste no hover e no pressionado, foco visível de 2 px ou mais, largura mantida em
// carregando, bloqueio de novo acionamento, desabilitado fora da ordem de foco e link externo.
// Requer: npm i --no-save playwright @axe-core/playwright. Uso: node tests/frontend/axe/botao-navegador.mjs
import { chromium } from "playwright";
import { AxeBuilder } from "@axe-core/playwright";
import { iniciarServidor } from "./servidor.mjs";

const { servidor, origem } = await iniciarServidor();
const navegador = await chromium.launch();
const p = await (await navegador.newContext({ viewport: { width: 1024, height: 800 } })).newPage();
await p.goto(`${origem}/amostras/componentes.html`, { waitUntil: "load" });

let falhas = 0;
const ok = (condicao, texto) => {
  console.log(`${condicao ? "ok  " : "FALHA"} ${texto}`);
  if (!condicao) falhas++;
};
const contraste = async () => {
  const r = await new AxeBuilder({ page: p }).withRules(["color-contrast"]).analyze();
  return r.violations.flatMap((v) => v.nodes.map((n) => n.target.join(" ")));
};

// Hover e pressionado: o axe confere o contraste de cada botão habilitado no estado forçado.
const habilitados = p.locator("button.botao:not(:disabled):not(.botao--carregando), a.botao");
const n = await habilitados.count();
for (const estado of ["hover", "pressionado"]) {
  let ruins = [];
  for (let i = 0; i < n; i++) {
    const b = habilitados.nth(i);
    await b.scrollIntoViewIfNeeded();
    await b.hover();
    if (estado === "pressionado") await p.mouse.down();
    await p.waitForTimeout(200); // transição de 150 ms
    ruins = ruins.concat(await contraste());
    if (estado === "pressionado") await p.mouse.up();
  }
  ok(ruins.length === 0, `contraste no estado ${estado} em ${n} botões${ruins.length ? ": " + ruins.join("; ") : ""}`);
}
await p.mouse.move(0, 0);

// Foco por teclado: contorno de 2 px ou mais e contraste 3:1 vem de theme/base.css.
await p.focus("button.botao--primario");
await p.keyboard.press("Shift+Tab");
await p.keyboard.press("Tab");
const foco = await p.$eval("button.botao--primario:focus-visible", (e) => {
  const c = getComputedStyle(e);
  return { largura: parseFloat(c.outlineWidth), estilo: c.outlineStyle, afastamento: parseFloat(c.outlineOffset) };
}).catch(() => null);
ok(foco && foco.estilo === "solid" && foco.largura >= 2, `foco visível: ${JSON.stringify(foco)}`);

// Desabilitado não recebe foco.
const focavel = await p.$$eval("button:disabled", (els) => els.map((e) => (e.tabIndex < 0 ? "fora" : "dentro")));
ok(focavel.length === 4, "4 botões desabilitados na amostra");
await p.focus("button.botao--primario");
let paradasEmDesabilitado = 0;
for (let i = 0; i < 12; i++) {
  await p.keyboard.press("Tab");
  paradasEmDesabilitado += await p.evaluate(() => (document.activeElement?.matches(":disabled") ? 1 : 0));
}
ok(paradasEmDesabilitado === 0, "Tab nunca para em botão desabilitado");

// Carregando mantém a largura e bloqueia novo acionamento.
const resultado = await p.evaluate(async () => {
  const { botao, definirCarregando, ligarBotao } = await import("../components/botao.js");
  const { montar } = await import("../lib/elemento.js");
  const b = montar(document, botao({ rotulo: "aplicar preço sugerido", variante: "primario" }));
  document.querySelector("main").appendChild(b);
  let cliques = 0;
  ligarBotao(b, () => cliques++);
  const antes = b.getBoundingClientRect();
  b.click();
  definirCarregando(b, true);
  const durante = b.getBoundingClientRect();
  b.click();
  b.click();
  const estado = {
    busy: b.getAttribute("aria-busy"),
    disabled: b.getAttribute("aria-disabled"),
    nome: b.textContent.trim().replace(/\s+/g, " "),
    giroVisivel: !b.querySelector(".botao__carregando").hidden,
  };
  definirCarregando(b, false);
  const depois = b.getBoundingClientRect();
  b.click();
  return { larguras: [antes.width, durante.width, depois.width], alturas: [antes.height, durante.height, depois.height], cliques, estado, busyDepois: b.getAttribute("aria-busy") };
});
ok(resultado.larguras.every((l) => l === resultado.larguras[0]) && resultado.alturas.every((a) => a === resultado.alturas[0]), `largura e altura mantidas: ${resultado.larguras.map((l) => l.toFixed(2))}`);
ok(resultado.cliques === 2, `cliques aceitos: ${resultado.cliques} (um antes e um depois de carregar)`);
ok(resultado.estado.busy === "true" && resultado.estado.disabled === "true" && resultado.estado.giroVisivel, `aria-busy e aria-disabled durante o carregamento: ${JSON.stringify(resultado.estado)}`);
ok(resultado.busyDepois === null, "aria-busy removido ao terminar");

// Link externo: ícone e texto acessível.
const externo = await p.$eval("a[target=_blank]", (a) => ({ rel: a.rel, texto: a.textContent.includes("(abre em outra aba)"), icone: !!a.querySelector("use[href$='#external-link']") }));
ok(externo.rel.includes("noopener") && externo.texto && externo.icone, `link externo: ${JSON.stringify(externo)}`);

// Movimento reduzido: o giro é removido.
const ctx2 = await navegador.newContext({ reducedMotion: "reduce" });
const p2 = await ctx2.newPage();
await p2.goto(`${origem}/amostras/componentes.html`, { waitUntil: "load" });
const giroNormal = await p.$eval("#carregando-primario .mov-girar", (e) => getComputedStyle(e).animationName);
const giroReduzido = await p2.$eval("#carregando-primario .mov-girar", (e) => getComputedStyle(e).animationName);
ok(giroNormal === "movimento-girar" && giroReduzido === "none", `giro: normal=${giroNormal}, reduzido=${giroReduzido}`);

await navegador.close();
servidor.close();
process.exit(falhas ? 1 : 0);

// Verificações das notas de sinal e da aba "Análise humana" em navegador real (FE Req 24, tarefa fe 4.3):
// axe de 360 a 1440 px, sem rolagem horizontal, alvos de 44x44 px, teclado nas abas, foco visível,
// decisão com anúncio em aria-live e ausência de PII e de log_de_jornada no Card.
// Uso: node tests/frontend/axe/sinais-navegador.mjs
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
const abrir = async (largura) => {
  const p = await (await navegador.newContext({ viewport: { width: largura, height: 900 } })).newPage();
  const erros = [];
  p.on("pageerror", (e) => erros.push(e.message));
  await p.goto(`${origem}/amostras/sinais.html`, { waitUntil: "load" });
  await p.waitForSelector("body[data-pronto=sim]");
  await p.evaluate(() => Promise.all(document.getAnimations().filter((a) => a.effect.getComputedTiming().iterations !== Infinity).map((a) => a.finished.catch(() => {}))));
  p.erros = erros;
  return p;
};
const axe = (p) => new AxeBuilder({ page: p }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
const resumir = (v) => v.map((x) => ` ${x.id}: ${x.nodes.map((n) => n.target.join(" ")).join(",")}`).join(";");
for (const w of [360, 768, 1024, 1440]) {
  const p = await abrir(w);
  ok(p.erros.length === 0, `${w} px: sem erro de script${p.erros.join("; ")}`);
  const r = await axe(p);
  ok(r.violations.length === 0, `${w} px: axe sem violações (aba Registro)${resumir(r.violations)}`);
  await p.click("#log-aba-analise");
  await p.evaluate(() => Promise.all(document.getAnimations().filter((a) => a.effect.getComputedTiming().iterations !== Infinity).map((a) => a.finished.catch(() => {}))));
  const r2 = await axe(p);
  ok(r2.violations.length === 0, `${w} px: axe sem violações (aba Análise humana)${resumir(r2.violations)}`);
  ok(!(await p.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)), `${w} px: sem rolagem horizontal`);
  const pequenos = await p.$$eval("main button, main a[href]", (els) =>
    els
      .map((e) => ({ e, r: e.getBoundingClientRect() }))
      .filter(({ r }) => r.width > 0 && (r.width < 43.5 || r.height < 43.5))
      .map(({ e, r }) => `${e.className} ${Math.round(r.width)}x${Math.round(r.height)}`),
  );
  ok(pequenos.length === 0, `${w} px: alvos de 44x44 px${pequenos.length ? ": " + pequenos.join("; ") : ""}`);
  await p.context().close();
}
const p = await abrir(1440);
// Nota no Card (Req 24.1, 24.6).
const card = await p.$eval("#c-nota", (c) => ({ notas: [...c.querySelectorAll(".nota-sinal")].map((n) => n.textContent), html: c.innerHTML }));
ok(card.notas.length === 2 && card.notas[0].includes("Informação de Amigão") && card.notas[1].includes("Informação de Reviews + Alertas"), `duas notas com o agente de origem: ${card.notas.join(" | ")}`);
ok(!card.html.includes("log_de_jornada") && !card.html.includes("registrou atraso"), "log_de_jornada fora do Card");
const lista = await p.$eval("#c-nota .sinais", (u) => ({ rotulo: u.getAttribute("aria-label"), icones: u.querySelectorAll("svg[aria-hidden=true]").length }));
ok(lista.rotulo === "Informações de outros agentes" && lista.icones === 2, `lista rotulada com ícones decorativos: ${JSON.stringify(lista)}`);
// Exclusões e controle (Req 24.2, 24.4, 24.7).
const ex = await p.$eval("#excluidos", (d) => d.textContent);
ok(ex.includes("Origem: Reviews + Alertas") && ex.includes("tem atendimento recente em aberto"), `motivo e origem da exclusão: ${ex}`);
ok(!/cp1_[0-9a-f]{8}/.test(await p.evaluate(() => document.getElementById("principal").innerHTML)), "cliente_pseudo inteiro não aparece na página");
const ctl = await p.$eval("#controle", (d) => ({ t: d.textContent, listas: d.querySelectorAll("ul,ol,li,table").length }));
ok(ctl.t.includes("5 clientes no grupo de comparação") && ctl.listas === 0, `grupo de controle só com quantidade: ${ctl.t}`);
// Abas: teclado (Req 24.5).
await p.focus("#log-aba-registro");
await p.keyboard.press("ArrowRight");
let estado = await p.evaluate(() => ({ foco: document.activeElement.id, sel: document.activeElement.getAttribute("aria-selected"), painel: document.getElementById("log-painel-analise").hidden, outro: document.getElementById("log-painel-registro").hidden }));
ok(estado.foco === "log-aba-analise" && estado.sel === "true" && !estado.painel && estado.outro, `seta para a direita abre Análise humana: ${JSON.stringify(estado)}`);
await p.keyboard.press("Home");
estado = await p.evaluate(() => ({ foco: document.activeElement.id, painel: document.getElementById("log-painel-analise").hidden }));
ok(estado.foco === "log-aba-registro" && estado.painel, `Home volta ao Registro: ${JSON.stringify(estado)}`);
const foco = await p.$eval("#log-aba-registro", (b) => {
  const s = getComputedStyle(b);
  return { w: parseFloat(s.outlineWidth), st: s.outlineStyle };
});
ok(foco.st === "solid" && foco.w >= 2, `foco visível na aba (${foco.w} px)`);
// Decisão (Req 24.5): botões, anúncio e remoção do grupo.
await p.click("#log-aba-analise");
const botoes = await p.$$eval("#log-painel-analise [data-decisao]", (bs) => bs.map((b) => b.querySelector(".botao__rotulo").textContent.trim()));
ok(botoes.length === 6 && botoes.slice(0, 3).join("|") === "piloto no Mercado|revisão PDCA|sem ação", `três decisões por padrão: ${botoes.join("|")}`);
await p.click('#log-painel-analise [data-item="ah-001"] [data-decisao="revisao_pdca"]');
await p.waitForFunction(() => document.querySelector('[data-item="ah-001"] .analise__estado').textContent.length > 0);
const dec = await p.$eval('[data-item="ah-001"]', (i) => ({ txt: i.querySelector(".analise__estado").textContent, live: i.querySelector(".analise__estado").getAttribute("aria-live"), role: i.querySelector(".analise__estado").getAttribute("role"), botoes: i.querySelectorAll("[data-decisao]").length, st: i.getAttribute("data-status") }));
ok(dec.txt === "Decisão registrada: revisão PDCA" && dec.live === "polite" && dec.role === "status" && dec.botoes === 0 && dec.st === "decidido", `decisão anunciada em aria-live: ${JSON.stringify(dec)}`);
ok(await p.evaluate(() => document.activeElement === document.querySelector('[data-item="ah-001"] .analise__estado')), "depois da decisão, o foco está na região de status do item");
const r3 = await axe(p);
ok(r3.violations.length === 0, `axe sem violações depois da decisão${resumir(r3.violations)}`);
// Erro na decisão: a API recusa, os botões voltam e o foco retorna ao botão acionado (Req 24.5).
await p.evaluate(async () => {
  const { painelAnaliseHumana, ligarAnaliseHumana } = await import("/components/sinais.js");
  const { montar } = await import("/lib/elemento.js");
  const painel = painelAnaliseHumana({ id: "analise-erro", itens: [{ id: "ah-erro", sinal: { origem: "amigao", dimensao: "uf", valor: "AM", contagem: 6, janela_dias: 30, limiar: 5, evidencias: [] }, status: "pendente", decisao: null, responsavel: null, ts: "2018-10-17T12:00:00+00:00" }] });
  document.getElementById("principal").append(montar(document, painel));
  ligarAnaliseHumana(document.getElementById("analise-erro"), { aoDecidir: () => Promise.reject(new Error("falha simulada")) });
});
await p.focus('[data-item="ah-erro"] [data-decisao="sem_acao"]');
await p.keyboard.press("Enter");
await p.waitForFunction(() => document.querySelector('[data-item="ah-erro"] .analise__estado').textContent.length > 0);
const err = await p.evaluate(() => ({ foco: document.activeElement.getAttribute("data-decisao"), desab: document.activeElement.disabled, txt: document.querySelector('[data-item="ah-erro"] .analise__estado').textContent }));
ok(err.foco === "sem_acao" && !err.desab && err.txt.startsWith("Não foi possível registrar"), `erro: foco volta ao botão acionado e o aviso aparece: ${JSON.stringify(err)}`);
ok(p.erros.length === 0, `sem erro de script${p.erros.join("; ")}`);
await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTudo certo." : `\n${falhas} falha(s).`);
process.exit(falhas === 0 ? 0 : 1);

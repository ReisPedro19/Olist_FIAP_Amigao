// Ajustes do gate 6.6 (RESULTADO_ROTEIRO_ACEITE.md, seção 9) em navegador real: A-04, A-08, A-09, A-10, A-11, A-12, A-15.
// Requer: npm ci e npx playwright install chromium. Uso: node tests/frontend/axe/ajustes-gate-navegador.mjs [pasta-de-capturas]
import { mkdirSync } from "node:fs";
import { chromium } from "playwright";
import { AxeBuilder } from "@axe-core/playwright";
import { iniciarServidor } from "./servidor.mjs";
const pastaCapturas = process.argv[2];
if (pastaCapturas) mkdirSync(pastaCapturas, { recursive: true });
const { servidor, origem } = await iniciarServidor();
const navegador = await chromium.launch();
let falhas = 0;
const ok = (condicao, texto) => {
  console.log(`${condicao ? "ok  " : "FALHA"} ${texto}`);
  if (!condicao) falhas++;
};
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];
const abrir = async (caminho, largura = 1280, altura = 900) => {
  const ctx = await navegador.newContext({ viewport: { width: largura, height: altura } });
  const p = await ctx.newPage();
  p.erros = [];
  p.on("pageerror", (e) => p.erros.push(e.message));
  p.on("console", (m) => m.type() === "error" && p.erros.push(m.text()));
  await p.goto(`${origem}${caminho}`, { waitUntil: "load" });
  await p.waitForFunction(() => window.painel && document.querySelector("main h1"));
  return p;
};
const pronta = (p) => p.waitForFunction(() => !document.querySelector('[data-estado-tela="carregando"]') && document.querySelector("[data-conteudo]")?.children.length > 0);
const axe = async (p, rotulo) => {
  // O axe mede a cor final: espera o fim das entradas com esmaecimento (mov-esmaecer), senão lê a cor misturada.
  await p.evaluate(() => Promise.all(document.getAnimations().filter((a) => a.effect.getComputedTiming().iterations !== Infinity).map((a) => a.finished.catch(() => {}))));
  const r = await new AxeBuilder({ page: p }).withTags(TAGS).analyze();
  ok(r.violations.length === 0, `${rotulo}: axe sem violações${r.violations.map((v) => ` ${v.id}(${v.impact})`).join(";")}`);
};
const captura = (p, nome) => (pastaCapturas ? p.screenshot({ path: `${pastaCapturas}/${nome}.png` }) : null);
const interseccao = (a, b) => a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;

// ---- A-04: título e resumo da lista usam a largura da linha (Reviews e Reativação) ----
for (const [tela, seletor] of [["reviews", "#lista-casos"], ["reativacao", "#lista-fila"]]) {
  for (const largura of [1024, 1280, 1440]) {
    const p = await abrir(`/index.html#/${tela}`, largura);
    await pronta(p);
    const m = await p.$$eval(`${seletor} .lista__linha`, (ls) =>
      ls.map((l) => {
        const t = l.querySelector(".lista__titulo").getBoundingClientRect();
        const lat = l.querySelector(".lista__lateral").getBoundingClientRect();
        const r = l.querySelector(".lista__resumo");
        return { titulo: t.width, linha: l.getBoundingClientRect().width, altTitulo: t.height, lateralAbaixo: lat.top >= t.bottom - 1, resumo: r ? r.getBoundingClientRect().width : null };
      }),
    );
    ok(m.length > 0, `A-04 ${tela} ${largura} px: há linhas na lista`);
    ok(m.every((x) => x.titulo >= x.linha * 0.7), `A-04 ${tela} ${largura} px: título ocupa a largura da linha (${m.map((x) => Math.round(x.titulo)).join(",")} px)`);
    ok(m.every((x) => x.altTitulo < 60), `A-04 ${tela} ${largura} px: título não quebra letra por letra`);
    ok(m.every((x) => x.lateralAbaixo), `A-04 ${tela} ${largura} px: selos e data ficam abaixo do texto`);
    ok(m.every((x) => x.resumo === null || x.resumo >= x.linha * 0.7), `A-04 ${tela} ${largura} px: resumo ocupa a largura`);
    if (largura === 1024) await axe(p, `A-04 ${tela} 1024`);
    await captura(p, `a04-${tela}-${largura}`);
    await p.context().close();
  }
}

// ---- A-09: carregando anuncia uma vez e os esqueletos são aria-hidden ----
{
  const p = await abrir("/index.html#/amigao");
  await p.evaluate(() => {
    window.__estados = [];
    const v = () => {
      const c = document.querySelector('[data-estado-tela="carregando"]');
      if (c) window.__estados.push({ status: c.querySelectorAll('[role="status"]').length + (c.getAttribute("role") === "status" ? 1 : 0), ocultos: c.querySelectorAll(".card--esqueleto[aria-hidden='true']").length, esqueletos: c.querySelectorAll(".card--esqueleto").length });
    };
    new MutationObserver(v).observe(document.querySelector("main"), { childList: true, subtree: true });
  });
  await p.evaluate(() => window.painel.recarregar());
  await pronta(p);
  const e = await p.evaluate(() => window.__estados);
  ok(e.length > 0 && e.every((x) => x.status === 1), `A-09: um único role=status no carregando (${JSON.stringify(e[0])})`);
  ok(e.every((x) => x.esqueletos === x.ocultos), "A-09: todos os esqueletos com aria-hidden");
  await p.context().close();
}

// ---- A-10 e A-11: textos ----
{
  const p = await abrir("/index.html?papel=seller#/inicio");
  await pronta(p);
  const todo = async () => (await p.locator("body").innerText()) + (await p.evaluate(() => [...document.querySelectorAll("[aria-label],[title]")].map((e) => e.getAttribute("aria-label") + e.getAttribute("title")).join(" ")));
  await p.selectOption("#vendedor", "seller_002");
  await pronta(p);
  const t = await todo();
  ok(!/Data_Referencia|\bCards?\b/.test(t), "A-10: Início do seller 002 sem 'Card' nem 'Data_Referencia'");
  ok(/Ainda não há análises deste agente/.test(t) || !/Ainda não há/.test(t), "A-10: 'Ainda não há análises deste agente.'");
  await captura(p, "a10-inicio-seller002");
  await p.context().close();
  const q = await abrir("/index.html?cenario=vazio#/reativacao");
  await pronta(q);
  const tv = await q.locator("[data-conteudo]").innerText();
  ok(/a cada data de referência/.test(tv) && !/Data_Referencia/.test(tv), "A-10: Reativação vazia diz 'data de referência'");
  await captura(q, "a10-reativacao-vazio");
  await q.context().close();
  const f = await abrir("/index.html?cenario=fallback#/amigao");
  await pronta(f);
  const tf = await f.locator("[data-conteudo]").innerText();
  ok(/modelo de reserva: simulado-reserva/.test(tf) && !/fallback/i.test(tf), "A-11: selo 'modelo de reserva: simulado-reserva' sem a palavra fallback");
  await captura(f, "a11-selo-reserva");
  await f.context().close();
}

// ---- A-12: foco permanece no botão "editar texto" depois de salvar ----
{
  const p = await abrir("/index.html#/reviews");
  await pronta(p);
  await p.click('.lista__linha[data-item="card-review-0001"]');
  await p.waitForSelector('[data-card="card-review-0001"] textarea');
  await p.fill("#texto-card-review-0001", "Olá, seguimos acompanhando o pedido.");
  const botao = '[data-card="card-review-0001"] [data-acao="editar"]';
  await p.focus(botao);
  await p.keyboard.press("Enter");
  await p.waitForSelector('[data-card="card-review-0001"] [data-estado="em_tratamento"]');
  await p.waitForSelector(".notificacao");
  const foco = await p.evaluate(() => ({ acao: document.activeElement?.dataset?.acao, card: document.activeElement?.closest("[data-card]")?.dataset.card }));
  ok(foco.acao === "editar" && foco.card === "card-review-0001", `A-12: foco continua no botão "editar texto" (${JSON.stringify(foco)})`);
  await captura(p, "a12-foco-editar");
  await axe(p, "A-12 Reviews depois de salvar");
  await p.context().close();
}

// ---- A-08: avisos não cobrem os botões do Card; pilha limitada; 5 s mínimos e pausa ----
{
  const p = await abrir("/index.html#/mercado");
  await pronta(p);
  const botoes = '[data-card] [data-grupo="acao"] button, [data-card] [data-grupo="feedback"] button';
  await p.click('[data-acao="registrar_interesse"] >> nth=0');
  await p.waitForSelector(".notificacao");
  for (const acao of ["feedback_util", "feedback_util", "feedback_nao_util", "feedback_util"]) {
    const alvo = p.locator(`[data-acao="${acao}"]:not([aria-disabled])`).first();
    if (await alvo.count()) await alvo.click().catch(() => {});
  }
  const visiveis = await p.locator(".notificacao").count();
  ok(visiveis >= 1 && visiveis <= 3, `A-08: no máximo 3 avisos visíveis (${visiveis})`);
  const regiao = await p.$eval("#notificacoes", (e) => e.getBoundingClientRect().toJSON());
  const cab = await p.$eval(".cabecalho", (e) => e.getBoundingClientRect().toJSON());
  ok(regiao.top >= cab.bottom - 1, `A-08: avisos ficam abaixo do cabeçalho (${Math.round(regiao.top)} >= ${Math.round(cab.bottom)})`);
  const caixas = await p.$$eval(botoes, (bs) => bs.map((b) => b.getBoundingClientRect().toJSON()).filter((r) => r.width > 0));
  const nots = await p.$$eval(".notificacao", (ns) => ns.map((n) => n.getBoundingClientRect().toJSON()));
  const cobertos = caixas.filter((c) => nots.some((n) => interseccao(c, n)) && c.top >= cab.bottom && c.bottom <= 900).length;
  ok(cobertos === 0, `A-08: nenhum botão de Card visível fica coberto por aviso (${cobertos} cobertos)`);
  await captura(p, "a08-avisos-mercado");
  await p.waitForTimeout(4700);
  ok((await p.locator(".notificacao").count()) >= 1, "A-08: aviso continua visível aos 4,7 s (mínimo de 5 s)");
  await p.hover(".notificacao >> nth=0");
  await p.waitForTimeout(8000);
  ok((await p.locator(".notificacao").count()) >= 1, "A-08: ponteiro sobre o aviso pausa o fechamento");
  await p.mouse.move(5, 500);
  await p.waitForTimeout(7500);
  ok((await p.locator(".notificacao").count()) === 0, "A-08: avisos somem depois do tempo");
  await p.context().close();
  // Fila: seis avisos seguidos, três visíveis; os outros aparecem depois e também ficam 5 s.
  const q = await abrir("/index.html#/reviews");
  await pronta(q);
  await q.evaluate(async () => {
    const m = await import("/components/notificacao.js");
    window.__n = m.criarNotificacoes(document);
    for (let i = 1; i <= 6; i++) window.__n.notificar({ texto: `Aviso ${i}`, tipo: "info" });
  });
  ok((await q.locator(".notificacao").count()) === 3, "A-08: seis avisos, três visíveis");
  ok((await q.evaluate(() => window.__n.naFila().length)) === 3, "A-08: os outros três esperam na fila");
  await q.waitForTimeout(6300);
  const textos = await q.locator(".notificacao__texto").allInnerTexts();
  ok(textos.length === 3 && textos.every((t) => /Aviso [456]/.test(t)), `A-08: a fila avança depois dos 5 s (${textos.join(", ")})`);
  await axe(q, "A-08 com avisos");
  await q.context().close();
}

// ---- A-15: indicador "Modo simulado" sempre visível ----
for (const largura of [360, 768, 1280]) {
  const p = await abrir("/index.html#/mercado", largura, 700);
  await pronta(p);
  const visivel = async (rotulo) => {
    const r = await p.evaluate(() => {
      const itens = [...document.querySelectorAll(".cabecalho [data-indicador='modo-simulado']")].map((e) => {
        const b = e.getBoundingClientRect();
        const cs = getComputedStyle(e);
        return { w: b.width, h: b.height, top: b.top, bottom: b.bottom, esconde: cs.display === "none" || cs.visibility === "hidden" };
      });
      return itens[0] ?? null;
    });
    ok(r && !r.esconde && r.w > 0 && r.top >= 0 && r.bottom <= 700, `A-15 ${largura} px ${rotulo}: selo "Modo simulado" visível no cabeçalho`);
  };
  await visivel("no topo");
  await p.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
  await p.mouse.wheel(0, 3000);
  await p.waitForTimeout(200);
  await visivel("depois de rolar");
  await captura(p, `a15-${largura}-rolado`);
  // A barra "dados de exemplo" continua fechável.
  if (await p.locator('[data-aviso="dados_de_exemplo"] button').count()) {
    await p.evaluate(() => window.scrollTo(0, 0));
    await p.click('[data-aviso="dados_de_exemplo"] button');
    ok((await p.locator('[data-aviso="dados_de_exemplo"]').count()) === 0, `A-15 ${largura} px: barra "dados de exemplo" fecha`);
    await visivel("depois de fechar a barra");
  }
  ok(await p.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `A-15 ${largura} px: sem rolagem horizontal`);
  await axe(p, `A-15 ${largura}`);
  await p.context().close();
}
await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTodas as verificações passaram." : `\n${falhas} verificação(ões) falharam.`);
process.exit(falhas === 0 ? 0 : 1);

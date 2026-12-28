// Tela Log/Auditoria em navegador real (tarefa principal 22.3; Req 22.15, 22.8, 22.3, 22.4, 22.12, 25, 34.8, 38.9;
// FE Req 14.8, 20.6, 22.2, 24.5): cinco abas para o Administrador (padrão "tabs" do WAI-ARIA: setas, Home, End,
// tabindex móvel), seller só com Eventos, filtros por agente, mês, tipo de evento e código, "ver mais" pelo cursor
// com o foco no primeiro registro novo, código de cliente mascarado para o seller, Métricas com gráfico e tabela,
// Indicadores, PDCA (lista de números em `valor_efetivo`), Análise humana com confirmação (cancelar não grava),
// erro com "tentar de novo" por aba, larguras de 360 a 1920 px sem rolagem horizontal e axe.
// Requer: npm ci e npx playwright install chromium. Uso: node tests/frontend/axe/log-navegador.mjs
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
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];
const pronta = (p) =>
  p.waitForFunction(() => window.painel && document.querySelector("main h1") && !document.querySelector('[data-estado-tela="carregando"]') && document.querySelector("[data-conteudo]")?.children.length > 0);
const abrir = async (caminho = "/index.html#/log", { largura = 1280 } = {}) => {
  const ctx = await navegador.newContext({ viewport: { width: largura, height: 900 } });
  const p = await ctx.newPage();
  p.setDefaultTimeout(15_000);
  p.erros = [];
  p.on("pageerror", (e) => p.erros.push(e.message));
  p.on("console", (m) => m.type() === "error" && p.erros.push(m.text()));
  await p.goto(`${origem}${caminho}`);
  await pronta(p);
  return p;
};
async function axe(p, rotulo) {
  await p.evaluate(() => Promise.all(document.getAnimations().filter((a) => a.effect?.getComputedTiming().iterations !== Infinity).map((a) => a.finished.catch(() => {}))));
  const r = await new AxeBuilder({ page: p }).withTags(TAGS).analyze();
  const graves = r.violations.filter((v) => ["critical", "serious"].includes(v.impact));
  ok(graves.length === 0, `axe ${rotulo}: ${graves.map((v) => `${v.id} em ${v.nodes.map((n) => n.target.join(" ")).join("; ")}`).join(" | ") || "sem violações críticas ou graves"}`);
}
const linhas = (p) => p.locator("#tabela-log tbody tr");
const coluna = (p, n) => p.locator(`#tabela-log tbody tr > :nth-child(${n})`).allInnerTexts();
const focado = (p) => p.evaluate(() => document.activeElement?.id || document.activeElement?.tagName);
const abrirAba = async (p, aba) => {
  await p.click(`#log-abas-aba-${aba}`);
  await pronta(p);
};

// ---- Administrador: abas, teclado e Eventos ----
{
  const p = await abrir();
  ok((await p.locator('[role="tablist"] [role="tab"]').allInnerTexts()).join("|") === "Eventos|Métricas|Indicadores|PDCA|Análise humana", "Administrador: cinco abas na ordem da tarefa");
  ok((await p.getAttribute("#log-abas-aba-eventos", "aria-selected")) === "true" && (await p.getAttribute("#log-abas-aba-metricas", "tabindex")) === "-1", "Eventos ativa e as demais fora da ordem do Tab (tabindex móvel)");
  ok((await p.locator("[data-abas] [role=tabpanel]:not([hidden])").count()) === 1, "só um painel visível");
  ok((await linhas(p).count()) === 10, "Eventos: primeira página com 10 registros");
  ok((await p.innerText("#log-resumo")).includes("de 25 registros"), "Administrador vê as entradas de todos (25), com o resumo anunciado");
  ok((await coluna(p, 4)).includes("card.criado"), "identificador de evento sem tradução (ID-21)");
  // Teclado nas abas
  await p.focus("#log-abas-aba-eventos");
  await p.keyboard.press("ArrowRight");
  ok((await focado(p)) === "log-abas-aba-metricas" && (await p.getAttribute("#log-abas-aba-metricas", "aria-selected")) === "true", "seta para a direita ativa Métricas");
  await pronta(p);
  await p.keyboard.press("End");
  ok((await focado(p)) === "log-abas-aba-analise", "End vai à última aba");
  await p.keyboard.press("ArrowRight");
  ok((await focado(p)) === "log-abas-aba-eventos", "seta para a direita na última volta à primeira");
  await p.keyboard.press("Home");
  ok((await focado(p)) === "log-abas-aba-eventos", "Home fica na primeira");
  await p.keyboard.press("Tab");
  ok((await focado(p)) === "log-abas-painel-eventos", "Tab sai da lista de abas para o painel");
  // Ver mais
  await p.click("#log-ver-mais");
  await p.waitForFunction(() => document.querySelectorAll("#tabela-log tbody tr").length === 20);
  ok((await p.evaluate(() => document.activeElement === document.querySelectorAll("#tabela-log tbody tr")[10].querySelector("th"))), "ver mais: o foco vai ao primeiro registro novo");
  await p.click("#log-ver-mais");
  await p.waitForFunction(() => document.querySelectorAll("#tabela-log tbody tr").length === 25);
  ok((await p.locator("#log-ver-mais").count()) === 0, "última página: sem ver mais");
  ok(!(await p.innerText("#tabela-log")).includes("<mascarado>") && (await p.innerText("#tabela-log")).includes("cp1_"), "Administrador vê o código do cliente (Req 38.9)");
  // Filtros
  await p.click("#log-amigao");
  await pronta(p);
  ok((await coluna(p, 2)).every((a) => a === "Amigão") && (await p.getAttribute("#log-amigao", "aria-pressed")) === "true", "filtro por agente");
  ok((await focado(p)) === "log-amigao", "o foco fica no chip depois de filtrar");
  await p.fill("#log-tipo", "llm_chamada");
  await p.press("#log-tipo", "Enter");
  await pronta(p);
  ok((await coluna(p, 4)).every((e) => e === "llm_chamada") && (await coluna(p, 3)).every((e) => e !== "—"), "filtro por tipo de evento, com a etapa (subagente)");
  await p.fill("#log-tipo", "nao_existe");
  await p.click("#log-aplicar");
  await p.waitForSelector('[data-estado-tela="sem-resultado"]');
  ok(true, "filtro sem resultado mostra o estado próprio");
  await axe(p, "Eventos sem resultado");
  await p.click("#log-limpar");
  await pronta(p);
  ok((await p.inputValue("#log-tipo")) === "" && (await p.getAttribute("#log-amigao", "aria-pressed")) === "false" && (await linhas(p).count()) === 10, "limpar filtros volta à lista inteira");
  await p.selectOption("#log-periodo", "2018-09");
  await p.click("#log-aplicar");
  await p.waitForSelector('[data-estado-tela="sem-resultado"]');
  ok(true, "filtro por mês (outro mês sem registros)");
  await p.click("#log-limpar");
  await pronta(p);
  await p.fill("#log-correlacao", (await coluna(p, 8))[0]);
  await p.click("#log-aplicar");
  await pronta(p);
  const codigos = await coluna(p, 8);
  ok(codigos.length >= 2 && new Set(codigos).size === 1, "filtro por código reconstitui uma decisão (Req 22.8)");
  await axe(p, "Eventos filtrados");
  ok(p.erros.length === 0, `sem erros no console (${p.erros.join(" | ")})`);
  await p.context().close();
}

// ---- Administrador: Métricas, Indicadores, PDCA ----
{
  const p = await abrir();
  await abrirAba(p, "metricas");
  ok((await p.locator("#log-abas-painel-metricas #grafico-confianca .grafico__item").count()) === 12, "Métricas: gráfico de confiança com 12 barras (4 agentes × 3 níveis)");
  ok((await p.locator("#log-abas-painel-metricas #grafico-tokens-tabela tbody tr").count()) === 5, "gráfico de tokens com a tabela alternativa (fe 5.4)");
  ok((await p.innerText("#tabela-taxas")).includes("sem base") && (await p.innerText("#tabela-taxas")).includes("não se aplica"), "taxas sem base e escalonamento só no Reviews + Alertas");
  ok((await p.locator('#log-abas-painel-metricas [data-aviso="orcamento"]').count()) === 1, "aviso do orçamento de IA acima de 80% (Req 34.8)");
  ok((await p.innerText("#tabela-reativacao")).includes("comparação"), "Reativação: tratamento e grupo de comparação");
  await p.click("#grafico-tokens summary");
  await axe(p, "Métricas com a tabela aberta");
  await abrirAba(p, "indicadores");
  const ind = await p.innerText("#tabela-indicadores");
  ok(ind.includes("3,12%") && ind.includes("12,00%") && ind.includes("amostra pequena") && ind.includes("a definir") && ind.includes("recompra"), "Indicadores: taxa, meta, motivo, texto da meta e o identificador");
  await axe(p, "Indicadores");
  await abrirAba(p, "pdca");
  const pdca = await p.innerText("#log-abas-painel-pdca");
  ok(pdca.includes("Checkpoint de 09/2018") && pdca.includes("aberto") && pdca.includes("4.000, 12.837") && pdca.includes("4 de 12 parâmetros revisados"), "PDCA: checkpoint aberto, lista de números e contagem da revisão");
  ok((await p.locator('#log-abas-painel-pdca a[href="#/config"]').count()) === 1, "PDCA: valor alterado leva às Configurações (P4 do PR #433)");
  await axe(p, "PDCA");
  // A volta para uma aba já carregada não chama a API de novo
  await abrirAba(p, "metricas");
  ok((await p.locator("#log-abas-painel-metricas #grafico-confianca").count()) === 1, "aba já carregada continua desenhada");
  ok(p.erros.length === 0, `sem erros no console (${p.erros.join(" | ")})`);
  await p.context().close();
}

// ---- Análise humana com confirmação ----
{
  const p = await abrir();
  await abrirAba(p, "analise");
  const item = '#log-abas-painel-analise [data-item="ah-001"]';
  ok((await p.locator(`${item} [data-decisao]`).count()) === 3, "Análise humana: três decisões por padrão pendente");
  await p.click(`${item} [data-decisao="revisao_pdca"]`);
  await p.waitForSelector("[data-modal-fundo]");
  ok((await p.innerText("[data-modal-fundo]")).includes('“revisão PDCA”'), "confirmação cita a decisão");
  await axe(p, "Análise humana com o modal");
  await p.keyboard.press("Escape");
  await p.waitForSelector("[data-modal-fundo]", { state: "detached" });
  ok((await p.locator(`${item} [data-decisao]`).count()) === 3 && (await focado(p)) !== "BODY", "Esc cancela: nada gravado e o foco volta");
  await p.click(`${item} [data-decisao="revisao_pdca"]`);
  await p.click("[data-modal-fundo] [id$=confirmar]");
  await p.waitForFunction((s) => document.querySelector(s)?.getAttribute("data-status") === "decidido", item);
  ok((await p.innerText(`${item} .analise__estado`)).includes("revisão PDCA") && (await p.evaluate((s) => document.activeElement === document.querySelector(`${s} .analise__estado`), item)), "decisão registrada, anunciada e com o foco no resultado");
  await abrirAba(p, "eventos");
  await p.waitForFunction(() => [...document.querySelectorAll("#tabela-log tbody tr td:nth-child(4)")].some((c) => c.innerText === "analise_humana.decisao"));
  ok(true, "Eventos recarrega e mostra a decisão no log");
  ok(p.erros.length === 0, `sem erros no console (${p.erros.join(" | ")})`);
  await p.context().close();
}

// ---- Seller: só Eventos, das próprias ações, com código de cliente mascarado ----
{
  const p = await abrir("/index.html?papel=seller#/log");
  ok((await p.locator('[role="tablist"]').count()) === 0, "seller: sem abas de Administrador");
  ok((await p.innerText("#log-resumo")).includes("de 23 registros"), "seller_001 vê só as próprias entradas, sem o Grupo_Controle");
  await p.fill("#log-tipo", "reativacao_mensagem_preparada");
  await p.click("#log-aplicar");
  await pronta(p);
  const res = await coluna(p, 7);
  ok(res.length === 1 && res[0].includes("<mascarado>") && !res[0].includes("cp1_"), "seller vê o código do cliente mascarado (Req 38.9)");
  await p.fill("#log-tipo", "grupo_controle");
  await p.click("#log-aplicar");
  await p.waitForSelector('[data-estado-tela="sem-resultado"]');
  ok(true, "seller não vê o Grupo_Controle (Req 22.6)");
  await p.click("#log-limpar");
  await pronta(p);
  await p.selectOption("#vendedor", "seller_002");
  await p.waitForFunction(() => window.painel.estado.sellerId === "seller_002");
  await pronta(p);
  ok((await p.innerText("#log-resumo")) === "Mostrando 1 a 1 de 1 registro", "troca de persona recarrega o log do outro seller");
  await axe(p, "seller");
  ok(p.erros.length === 0, `sem erros no console (${p.erros.join(" | ")})`);
  await p.context().close();
}

// ---- Erro por aba e "tentar de novo" ----
{
  const p = await abrir("/index.html?cenario=erro#/log");
  ok((await p.locator("#tentar-de-novo-eventos").count()) === 1, "erro em Eventos com tentar de novo próprio");
  await abrirAba(p, "metricas");
  ok((await p.locator("#tentar-de-novo-metricas").count()) === 1 && (await p.locator("#tentar-de-novo-eventos").count()) === 1, "cada aba com o próprio erro, sem id repetido");
  await p.evaluate(() => window.painel.api.definirCenario("normal"));
  await p.click("#tentar-de-novo-metricas");
  await pronta(p);
  ok((await p.locator("#log-abas-painel-metricas #grafico-confianca").count()) === 1, "tentar de novo carrega a aba");
  await axe(p, "erro em Eventos");
  await p.context().close();
}

// ---- Vazio ----
{
  const p = await abrir("/index.html?cenario=vazio#/log");
  ok((await p.locator('[data-estado-tela="vazio"]').count()) === 1, "Eventos vazio");
  for (const aba of ["indicadores", "pdca", "analise"]) await abrirAba(p, aba);
  ok((await p.innerText("#log-abas-painel-pdca")).includes("Ainda não há checkpoint"), "PDCA vazio");
  ok((await p.innerText("#log-abas-painel-indicadores")).includes("Ainda não há indicadores"), "Indicadores vazio");
  await p.context().close();
}

// ---- Larguras ----
for (const largura of [360, 768, 1024, 1440, 1920]) {
  const p = await abrir("/index.html#/log", { largura });
  const sem = async () => p.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth);
  let semRolagem = await sem();
  for (const aba of ["metricas", "indicadores", "pdca", "analise"]) {
    await abrirAba(p, aba);
    semRolagem = semRolagem && (await sem());
  }
  ok(semRolagem, `${largura} px: sem rolagem horizontal em nenhuma aba`);
  await p.context().close();
}

await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTodas as verificações passaram." : `\n${falhas} verificação(ões) falharam.`);
process.exit(falhas === 0 ? 0 : 1);

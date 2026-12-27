// Tela da Reativação em navegador real (tarefa 20.5; Req 43.1 a 43.8, 19.10; FE Req 11.7, 24.2, 24.7, 25.1;
// R-16, R-17; OpenAPI 1.11.0): fila com data de abertura e "ver mais" pelo cursor, excluídos com motivo e
// origem, Grupo_Controle só como quantidade, mensagem com contador e bloqueio acima de 300 caracteres, 404
// como "sem mensagem", agendamento, foco vindo do Destaque além da primeira página, não assinante pela
// resposta da fila, agente desabilitado (409), teclado, 360 px e axe.
// Requer: npm ci e npx playwright install chromium. Uso: node tests/frontend/axe/reativacao-navegador.mjs
import { readFileSync } from "node:fs";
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
const DADOS = JSON.parse(readFileSync(new URL("../../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const CARD = "card-reativacao-0001";
const PSEUDO_DO_CARD = DADOS.cards.find((c) => c.card_id === CARD).corpo.cliente_pseudo;
const pseudo = (n) => `cp1_${n.toString(16).padStart(32, "0")}`;
/**
 * Exemplo ampliado só para este teste: 30 elegíveis (o do Card na posição 26, além da primeira página), um com a
 * janela fechada, um com o limite mensal, excluídos de motivos com origem e 5 clientes no Grupo_Controle.
 */
function dadosAmpliados() {
  const d = structuredClone(DADOS);
  const base = d.reativacao_fila.find((i) => i.elegivel);
  const elegiveis = Array.from({ length: 29 }, (_, n) => ({ ...structuredClone(base), cliente_pseudo: pseudo(n + 1), card_id: null, janela_abre_em: `2018-08-${String(n + 1).padStart(2, "0")}` }));
  elegiveis[27].motivo_agendamento = "janela_fechada";
  elegiveis[27].janela_abre_em = "2018-10-30";
  elegiveis[28].motivo_agendamento = "ja_enviado_no_mes";
  const doCard = { ...structuredClone(base), janela_abre_em: "2018-09-10" };
  const excluidos = [
    { ...structuredClone(base), cliente_pseudo: pseudo(901), elegivel: false, contato: { opt_in: true, bloqueio: "atendimento_recentemente_aberto" }, card_id: null },
    { ...structuredClone(base), cliente_pseudo: pseudo(902), elegivel: false, contato: { opt_in: true, bloqueio: "reclamacao_em_aberto" }, card_id: null },
  ];
  d.reativacao_fila = [...d.reativacao_fila.filter((i) => !i.elegivel), ...excluidos, ...elegiveis, doCard];
  d.reativacao_controle = { seller_001: 5 };
  return d;
}
const abrir = async (caminho, { largura = 1280, dados = null } = {}) => {
  const ctx = await navegador.newContext({ viewport: { width: largura, height: 900 } });
  const p = await ctx.newPage();
  p.erros = [];
  p.on("pageerror", (e) => p.erros.push(e.message));
  p.on("console", (m) => m.type() === "error" && p.erros.push(m.text()));
  if (dados) await p.route("**/dados/exemplo.json", (r) => r.fulfill({ contentType: "application/json", body: JSON.stringify(dados) }));
  await p.goto(`${origem}${caminho}`, { waitUntil: "load" });
  await p.waitForFunction(() => window.painel && document.querySelector("main h1"));
  return p;
};
const pronta = (p) => p.waitForFunction(() => !document.querySelector('[data-view="reativacao"] [data-estado-tela="carregando"]') && document.querySelector("[data-conteudo]")?.children.length > 0);
const axe = async (p, rotulo) => {
  await p.evaluate(() => Promise.all(document.getAnimations().filter((a) => a.effect.getComputedTiming().iterations !== Infinity).map((a) => a.finished.catch(() => {}))));
  const r = await new AxeBuilder({ page: p }).withTags(TAGS).analyze();
  const graves = r.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
  ok(graves.length === 0, `${rotulo}: axe sem violações críticas ou graves${graves.map((v) => ` ${v.id}(${v.impact})`).join(";")}`);
  ok(r.violations.length === 0, `${rotulo}: axe sem violações${r.violations.map((v) => ` ${v.id}(${v.impact})`).join(";")}`);
};
const semRolagem = async (p, rotulo) => ok(await p.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `${rotulo}: sem rolagem horizontal`);
const sem = (p, rotulo) => ok(p.erros.length === 0, `${rotulo}: sem erros no console${p.erros.length ? `: ${p.erros.join(" | ")}` : ""}`);

// ---- Exemplo padrão: fila, resumo, mensagem, contador e bloqueio de "aprovar" ----
{
  const p = await abrir("/index.html#/reativacao");
  await pronta(p);
  const linha = p.locator("#lista-fila .lista__linha").first();
  const texto = await linha.innerText();
  ok(/Janela de contato aberta desde \d{2}\/\d{2}\/\d{4}/.test(texto), `elegível com a data de abertura da janela (Req 43.1): ${texto.replace(/\s+/g, " ")}`);
  ok(texto.includes("Relógios e presentes") && !texto.includes("relogios_presentes"), "categoria pelo nome de exibição, sem o identificador");
  ok(/chance de nova compra: \d+,\d{2}%/.test(texto) && texto.includes("comprou há pouco"), "cluster e chance de nova compra formatados");
  ok((await p.locator(".grupo-controle").innerText()).includes("0 clientes no grupo de comparação"), "Grupo_Controle só como quantidade (FE Req 24.7)");
  await axe(p, "fila de elegíveis");
  await linha.click();
  await p.waitForSelector(`[data-card="${CARD}"]`);
  const card = p.locator(`[data-card="${CARD}"]`);
  ok((await card.locator(".campo__contador").innerText()).includes("de 300 caracteres"), "contador de caracteres com o limite 300 (Req 43.3)");
  ok((await card.innerText()).includes("Oferta: cupom de 10% de desconto."), "oferta do S4 no Card");
  const acoes = await card.locator("button[data-acao]").evaluateAll((bs) => bs.map((b) => b.dataset.acao).filter((a) => !a.startsWith("feedback")));
  ok(JSON.stringify(acoes.sort()) === JSON.stringify(["aprovar", "editar", "registrar_pedido_opt_out", "rejeitar"]), `só as ações de acoes_permitidas (Req 25.1): ${acoes.join(", ")}`);
  await axe(p, "mensagem sugerida");
  const campo = p.locator(`#texto-${CARD}`);
  await campo.fill("a".repeat(301));
  const aprovar = card.locator('button[data-acao="aprovar"]');
  ok(await aprovar.isDisabled(), "acima de 300 caracteres, aprovar fica bloqueado (Req 43.4)");
  ok(await p.locator(`#excede-${CARD}`).isVisible(), "aviso de excesso visível");
  ok((await aprovar.getAttribute("aria-describedby")) === `excede-${CARD}`, "o botão aponta para o aviso");
  await axe(p, "mensagem acima do limite");
  await campo.fill("a".repeat(300));
  ok(!(await aprovar.isDisabled()) && !(await p.locator(`#excede-${CARD}`).isVisible()), "com 300 caracteres, aprovar volta");
  // 422 VALIDACAO_TEXTO do S6: checks junto ao campo, com o texto mantido (Req 43.10, FE Req 25.6).
  await campo.fill("Olá, use o cupom de 60% de desconto.");
  await card.locator('button[data-acao="editar"]').click();
  await p.waitForSelector(`#checks-${CARD}`);
  ok((await p.locator(`#checks-${CARD}`).innerText()).includes("O desconto passa do limite da sua loja"), "check acima_do_teto do S6 com o texto da Reativação");
  ok((await p.locator(`#texto-${CARD}`).inputValue()) === "Olá, use o cupom de 60% de desconto.", "o texto editado é mantido");
  ok((await p.locator(`#texto-${CARD}`).getAttribute("aria-invalid")) === "true", "campo marcado como inválido");
  await axe(p, "checks do S6");
  // Excluídos: motivo do contrato, sem origem para a própria Reativação.
  await p.click("#lista-excluido");
  await pronta(p);
  ok((await p.locator("#lista-fila .lista__linha").count()) === 2, "dois excluídos");
  ok((await p.locator("#lista-fila").innerText()).includes("não autorizou receber mensagens"), "motivo sem_opt_in (Req 43.2)");
  await p.locator("#lista-fila .lista__linha").first().click();
  await p.waitForSelector(".exclusao");
  ok((await p.locator(".exclusao").innerText()).includes("Motivo da exclusão"), "detalhe do excluído com o motivo");
  await axe(p, "excluídos");
  sem(p, "exemplo padrão");
  await p.context().close();
}

// ---- Exemplo ampliado: "ver mais", agendamento, origem, controle, 360 px e teclado ----
{
  const p = await abrir("/index.html#/reativacao", { dados: dadosAmpliados() });
  await pronta(p);
  ok((await p.locator("#lista-fila .lista__linha").count()) === 20, "primeira página com 20 clientes (limite)");
  ok((await p.locator(".paginacao__resumo").innerText()).includes("Mostrando 1 a 20 de 30 clientes"), "resumo da paginação com o total da API");
  ok((await p.locator(".grupo-controle").innerText()).includes("5 clientes no grupo de comparação") && (await p.locator(".grupo-controle li").count()) === 0, "controle como número, sem lista");
  await p.focus("#fila-ver-mais");
  await p.keyboard.press("Enter");
  await p.waitForFunction(() => document.querySelectorAll("#lista-fila .lista__linha").length === 30);
  ok(true, "ver mais segue proximo_cursor até o fim");
  ok((await p.locator("#fila-ver-mais").count()) === 0, "sem cursor, sem ver mais");
  ok(await p.evaluate(() => document.activeElement === document.querySelectorAll("#lista-fila .lista__linha")[20]), "o foco vai ao primeiro cliente novo");
  const textos = await p.locator("#lista-fila .lista__linha").allInnerTexts();
  const fechada = textos.findIndex((t) => t.includes("janela fechada"));
  ok(fechada >= 0 && textos[fechada].includes("Janela de contato abre em 30/10/2018"), "janela fechada com a data do próximo disparo");
  await p.locator("#lista-fila .lista__linha").nth(fechada).click();
  await p.waitForSelector('[data-estado-tela="agendado"]');
  ok((await p.locator('[data-estado-tela="agendado"]').innerText()).includes("30/10/2018"), "detalhe do agendamento, sem pedir a mensagem");
  const limite = textos.findIndex((t) => t.includes("limite do mês atingido"));
  ok(limite >= 0, "limite mensal com selo (R-17)");
  // Cliente sem Card na simulação: 404 vira "sem mensagem sugerida".
  await p.locator("#lista-fila .lista__linha").first().click();
  await p.waitForSelector('[data-estado-tela="sem-mensagem"]');
  ok(true, "404 da mensagem mostra 'sem mensagem sugerida'");
  await axe(p, "fila ampliada");
  await p.click("#lista-excluido");
  await pronta(p);
  const excl = await p.locator("#lista-fila").innerText();
  ok(excl.includes("tem atendimento recente em aberto") && excl.includes("Origem: Reviews + Alertas"), "atendimento recente com origem Reviews + Alertas (FE Req 24.2)");
  ok(excl.includes("tem reclamação em aberto"), "reclamação em aberto");
  await p.setViewportSize({ width: 360, height: 800 });
  // A barra lateral vira menu sobreposto com transição; a medida vale depois dela.
  await p.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished.catch(() => {}))));
  await p.waitForTimeout(400);
  await semRolagem(p, "excluídos em 360 px");
  await p.click("#lista-elegivel");
  await pronta(p);
  await semRolagem(p, "elegíveis em 360 px");
  await axe(p, "elegíveis em 360 px");
  sem(p, "exemplo ampliado");
  await p.context().close();
}

// ---- Destaque_Agente: foco no cliente além da primeira página ----
{
  const p = await abrir("/index.html#/inicio", { dados: dadosAmpliados() });
  await p.evaluate((id) => {
    window.painel.estado.definirFoco(id);
    location.hash = "#/reativacao";
  }, CARD);
  await p.waitForSelector(`[data-view="reativacao"] [data-card="${CARD}"]`);
  ok((await p.locator(`#lista-fila .lista__linha[data-item="${PSEUDO_DO_CARD}"]`).getAttribute("aria-current")) === "true", "a linha do cliente em foco fica selecionada");
  ok((await p.locator("#lista-fila .lista__linha").count()) > 20, "a tela seguiu o cursor até achar o cliente");
  sem(p, "foco do destaque");
  await p.context().close();
}

// ---- Não assinante (pela resposta da fila) e agente desabilitado (409) ----
{
  const p = await abrir("/index.html#/reativacao");
  await pronta(p);
  await p.selectOption("#vendedor", "seller_002");
  await p.waitForSelector('[data-estado-tela="nao-assinante"]');
  ok((await p.locator('[data-estado-tela="nao-assinante"]').innerText()).includes("assinantes do Olist Plus"), "seller sem assinatura vê o estado só para assinantes");
  await axe(p, "não assinante");
  await p.selectOption("#vendedor", "seller_001");
  await pronta(p);
  await p.evaluate(() => {
    window.painel.api.definirAgenteHabilitado("reativacao", false);
    return window.painel.recarregar();
  });
  await p.waitForSelector('[data-view="reativacao"] [data-estado-tela="desabilitado"]');
  ok(true, "409 AGENTE_DESABILITADO mostra o estado desligado");
  await axe(p, "agente desabilitado");
  sem(p, "assinatura e desabilitado");
  await p.context().close();
}

await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTudo certo." : `\n${falhas} falha(s).`);
process.exit(falhas === 0 ? 0 : 1);

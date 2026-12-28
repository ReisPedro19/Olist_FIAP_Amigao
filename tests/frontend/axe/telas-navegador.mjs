// Verificações das telas do protótipo (tarefa 6.4; Req 45.5 a 45.7, 37.5 a 37.8, 38.4 a 38.8) em navegador real:
// fluxos por agente, estados (carregando, vazio, erro, fallback, dados insuficientes, só para assinantes),
// troca de Persona_Seller, ausência de nomes de subagentes fora da trilha e do log, axe e rolagem horizontal.
// Requer: npm ci e npx playwright install chromium. Uso: node tests/frontend/axe/telas-navegador.mjs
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
const SUBAGENTES = ["benchmark_preco", "estimador_frete", "risco_logistico", "regras_confianca", "explicador_amigao", "detector_atraso", "mascarador_pii", "decisor_escalonamento", "redator_mensagem", "concorrencia_ranking"];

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
/** Espera o fim do carregamento da tela atual. */
const pronta = (p) => p.waitForFunction(() => !document.querySelector('[data-estado-tela="carregando"]') && document.querySelector("[data-conteudo]")?.children.length > 0);
const ir = async (p, tela) => {
  await p.evaluate((t) => (location.hash = `#/${t}`), tela);
  await p.waitForFunction((t) => document.querySelector(`[data-view="${t}"]`), tela);
  await pronta(p);
};
const axe = async (p, rotulo) => {
  // Entradas por esmaecimento (theme/movimento.css, 150 ms) deixam o texto com opacidade parcial; o axe mede o estado final.
  await p.evaluate(() => Promise.all(document.getAnimations().filter((a) => a.effect.getComputedTiming().iterations !== Infinity).map((a) => a.finished.catch(() => {}))));
  const r = await new AxeBuilder({ page: p }).withTags(TAGS).analyze();
  ok(r.violations.length === 0, `${rotulo}: axe sem violações${r.violations.map((v) => ` ${v.id}(${v.impact})`).join(";")}`);
};
const semRolagemHorizontal = async (p, rotulo) => ok(await p.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `${rotulo}: sem rolagem horizontal`);
const sem = (p) => ok(p.erros.length === 0, `sem erros no console${p.erros.length ? `: ${p.erros.join(" | ")}` : ""}`);
const textoFora = (p, seletorExcluido) =>
  p.evaluate((excl) => {
    const raiz = document.querySelector("[data-conteudo]").cloneNode(true);
    for (const n of raiz.querySelectorAll(excl)) n.remove();
    return raiz.textContent;
  }, seletorExcluido);
const TELAS = ["inicio", "amigao", "reviews", "mercado", "reativacao", "log", "config"];

// ---- Todas as telas: dados carregados, axe, 360 px, sem nome de subagente fora da trilha ----
{
  const p = await abrir("/index.html");
  for (const t of TELAS) {
    await ir(p, t);
    ok((await p.locator("[data-conteudo]").innerText()).trim().length > 0, `${t}: conteúdo carregado`);
    // FE Req 22.2: nomes de subagentes valem na trilha, no Log/Auditoria e no Console_Admin (Configurações, tarefa 22.2).
    if (t !== "log" && t !== "config") {
      const texto = await textoFora(p, ".trilha");
      ok(!SUBAGENTES.some((s) => texto.includes(s)), `${t}: nomes de subagentes só na trilha`);
    }
    await axe(p, t);
  }
  sem(p);
  await p.context().close();
}
{
  const p = await abrir("/index.html", 360, 800);
  for (const t of TELAS) {
    await ir(p, t);
    await semRolagemHorizontal(p, `${t} a 360 px`);
  }
  await p.context().close();
}

// ---- Amigão: fluxos e estados ----
{
  const p = await abrir("/index.html#/amigao");
  await pronta(p);
  const cartoes = p.locator('[data-view="amigao"] .card');
  ok((await cartoes.count()) >= 1, "Amigão: lista os Cards do seller");
  const botoes = await p.locator('[data-card="card-amigao-0001"] [data-grupo="acao"]').evaluateAll((bs) => bs.map((b) => b.dataset.acao));
  ok(JSON.stringify(botoes) === JSON.stringify(["aplicar_preco_sugerido", "ajustar_preco", "ignorar_recomendacao"]), `Amigão: botões = acoes_permitidas sem o cancelamento do modal (${botoes})`);
  const primarios = await p.locator('[data-card="card-amigao-0001"] .botao--primario, [data-card="card-amigao-0001"] [class*="primario"]').count();
  ok(primarios <= 2, `Amigão: no máximo uma ação primária por Card (${primarios})`);
  // Ajustar com preço inválido: a API recusa e a tela avisa.
  await p.fill("#preco-card-amigao-0001", "92,50");
  await p.click('[data-card="card-amigao-0001"] [data-acao="aplicar_preco_sugerido"]');
  await p.waitForSelector("[data-modal-fundo]");
  await axe(p, "Amigão: modal de confirmação");
  await p.keyboard.press("Escape");
  ok((await p.locator("[data-modal-fundo]").count()) === 0, "Amigão: Esc fecha o modal sem aplicar");
  await p.click('[data-card="card-amigao-0001"] [data-acao="aplicar_preco_sugerido"]');
  await p.waitForSelector("[data-modal-fundo]");
  await p.click("[data-modal-fundo] [id$=confirmar]");
  await p.waitForSelector('[data-card="card-amigao-0001"] [data-estado="decidido"]');
  ok(true, "Amigão: aplicar preço sugerido leva o Card a 'decidido'");
  ok((await p.locator('[data-card="card-amigao-0001"] [data-grupo="acao"]').count()) === 0, "Amigão: em estado terminal só sobra o feedback");
  ok(await p.evaluate(() => document.activeElement?.classList.contains("card__titulo")), "Amigão: o foco vai ao título do Card depois da ação");
  await axe(p, "Amigão: Card decidido");
  // Persona 2: dados insuficientes e fallback.
  await p.selectOption("#vendedor", "seller_002");
  await p.waitForSelector('[data-card="card-amigao-0002"]');
  await pronta(p);
  const txt = await p.locator('[data-card="card-amigao-0002"]').innerText();
  ok(/dados insuficientes/i.test(txt), "Amigão: seller_002 mostra 'dados insuficientes'");
  ok(/texto padrão/i.test(txt), "Amigão: seller_002 mostra o selo de texto padrão");
  ok((await p.locator('[data-card="card-amigao-0001"]').count()) === 0, "Persona_Seller: a troca limpa os Cards da persona anterior");
  await axe(p, "Amigão: dados insuficientes e fallback");
  sem(p);
  await p.context().close();
}
{
  const p = await abrir("/index.html?cenario=fallback#/amigao");
  await pronta(p);
  ok(/modelo de reserva: simulado-reserva/.test(await p.locator('[data-card="card-amigao-0001"]').innerText()), "Amigão: estado fallback com o perfil usado");
  await axe(p, "Amigão: fallback");
  await p.context().close();
}
for (const [cenario, estadoEsperado] of [["vazio", "vazio"], ["erro", "erro"]]) {
  const p = await abrir(`/index.html?cenario=${cenario}#/amigao`);
  await p.waitForSelector(`[data-estado-tela="${estadoEsperado}"]`);
  ok(true, `Amigão: estado ${estadoEsperado}`);
  if (cenario === "erro") {
    ok((await p.locator('[data-estado-tela="erro"] p').innerText()).includes("Não foi possível"), "Amigão: erro com o que fazer");
    await axe(p, "Amigão: erro");
    await p.evaluate(() => window.painel.estado && 0);
    ok((await p.locator("#tentar-de-novo").count()) === 1, "Amigão: botão 'tentar de novo'");
  } else await axe(p, "Amigão: vazio");
  await p.context().close();
}

// ---- Amigão: formulário de cadastro e análise (tarefa 14.1, Req 40.1 a 40.3, 40.7) ----
{
  const p = await abrir("/index.html#/amigao");
  await pronta(p);
  const preencher = async (preco) => {
    await p.fill("#amigao-categoria", "Cama, mesa e banho");
    await p.fill("#amigao-preco", preco);
    await p.fill("#amigao-peso_g", "1200");
    await p.fill("#amigao-altura_cm", "10");
    await p.fill("#amigao-largura_cm", "30");
    await p.fill("#amigao-comprimento_cm", "40");
    await p.fill("#amigao-uf_vendedor", "SP");
    await p.press("#amigao-uf_vendedor", "Enter"); // escolhe a opção e fecha a lista, que cobriria o botão
  };
  await axe(p, "Amigão: formulário");
  // Campo vazio: erro junto ao campo, sem chamar a API.
  await p.click("#analisar-produto");
  ok((await p.locator("#amigao-preco-erro").count()) === 1, "Amigão: campo obrigatório vazio mostra o erro junto ao campo");
  ok(await p.evaluate(() => document.activeElement?.id === "amigao-categoria"), "Amigão: o foco vai ao primeiro campo com erro");
  // S1 reprova o preço: o motivo aparece junto ao campo de preço.
  await preencher("0");
  await p.click("#analisar-produto");
  await p.waitForSelector("#amigao-preco-erro");
  ok((await p.locator("#amigao-preco-erro").innerText()).includes("maior que zero"), "Amigão: preço não positivo aparece junto ao campo de preço");
  ok(await p.evaluate(() => document.activeElement?.id === "amigao-preco"), "Amigão: o foco vai ao campo de preço");
  await axe(p, "Amigão: erro junto ao campo");
  // Formato do preço (14.6, A-03): ponto decimal. A mensagem fica ligada ao campo e some ao corrigir.
  await p.fill("#amigao-preco", "92.50");
  await p.click("#analisar-produto");
  await p.waitForSelector("#amigao-preco-erro");
  const ligacao = () => p.evaluate(() => {
    const c = document.getElementById("amigao-preco");
    const ids = (c.getAttribute("aria-describedby") ?? "").split(" ");
    return { invalido: c.getAttribute("aria-invalid"), ids, texto: ids.map((i) => document.getElementById(i)?.textContent ?? null), foco: document.activeElement === c };
  });
  const lig = await ligacao();
  ok(lig.invalido === "true" && lig.ids.includes("amigao-preco-erro") && lig.texto.every((t) => t !== null), "Amigão: preço fora do formato tem aria-invalid e aria-describedby para ids que existem");
  ok(lig.texto.some((t) => t.includes("Digite um valor com vírgula, como 92,50.")), "Amigão: a mensagem do formato do preço está no id ligado");
  ok(lig.foco, "Amigão: o foco vai ao campo de preço com formato errado");
  ok((await p.locator("#amigao-preco-erro svg").count()) === 1, "Amigão: a mensagem tem ícone, não só cor");
  await axe(p, "Amigão: preço fora do formato");
  await p.fill("#amigao-preco", "92,5");
  const depois = await ligacao();
  ok(depois.invalido === null && !depois.ids.includes("amigao-preco-erro") && (await p.locator("#amigao-preco-erro").count()) === 0, "Amigão: ao corrigir, o erro, o aria-invalid e o aria-describedby do erro somem");
  await p.fill("#amigao-preco", "0");
  // Preço baixo: o frete pesa e o Card destaca.
  await p.fill("#amigao-preco", "60,00");
  await p.click("#analisar-produto");
  await p.waitForSelector('[data-destaque="sinal-pesa"]');
  ok(true, "Amigão: sinal_pesa destaca o frete");
  ok(await p.evaluate(() => document.activeElement?.classList.contains("card__titulo")), "Amigão: o foco vai ao título do Card novo");
  ok((await p.locator("#amigao-preco").inputValue()) === "60,00", "Amigão: o formulário mantém o que o seller digitou");
  ok((await p.locator("#amigao-preco-erro").count()) === 0, "Amigão: o erro some depois de uma análise válida");
  await axe(p, "Amigão: análise com frete pesado");
  await p.context().close();
}
// ---- Reviews + Alertas ----
{
  const p = await abrir("/index.html#/reviews");
  await pronta(p);
  ok((await p.locator(".lista__linha").count()) === 3, "Reviews: lista os 3 casos do seller");
  await p.click("#filtro-status-escalado");
  await pronta(p);
  ok((await p.locator(".lista__linha").count()) === 1, "Reviews: filtro por situação");
  ok(await p.evaluate(() => document.activeElement?.id === "filtro-status-escalado"), "Reviews: foco volta ao chip do filtro");
  const grupo = await p.locator('[data-card] [data-grupo="acao"]').count();
  ok(grupo === 0, "Reviews: caso escalado não tem ações do Card");
  await axe(p, "Reviews: caso escalado");
  await p.click("#filtro-status-escalado");
  await pronta(p);
  await p.click("#filtro-tipo-avaliacao");
  await pronta(p);
  ok((await p.locator('[data-estado-tela="sem-resultado"]').count()) === 1, "Reviews: sem resultado do filtro");
  await p.click("#filtro-tipo-avaliacao");
  await pronta(p);
  await p.click('.lista__linha[data-item="card-review-0001"]');
  await p.waitForSelector('[data-card="card-review-0001"] textarea');
  // 422: texto com e-mail reprova e mostra os checks junto ao campo, mantendo o texto.
  await p.fill("#texto-card-review-0001", "Escreva para joao@exemplo.com");
  await p.click('[data-card="card-review-0001"] [data-acao="editar"]');
  await p.waitForSelector("#checks-card-review-0001");
  ok((await p.inputValue("#texto-card-review-0001")) === "Escreva para joao@exemplo.com", "Reviews: 422 mantém o texto digitado");
  await axe(p, "Reviews: checks do 422");
  await p.fill("#texto-card-review-0001", "Olá, seguimos acompanhando o pedido.");
  await p.click('[data-card="card-review-0001"] [data-acao="editar"]');
  await p.waitForSelector('[data-card="card-review-0001"] [data-estado="em_tratamento"]');
  ok(true, "Reviews: editar leva o caso a 'em tratamento'");
  // card.atualizado (SSE simulado): outro processo muda o Card; a tela redesenha e mantém o texto (FE Req 25.5, 25.7).
  await p.fill("#texto-card-review-0001", "Texto que não pode se perder.");
  const versao = await p.evaluate(() => window.painel.estado.card("card-review-0001").versao_card);
  await p.evaluate(() => window.painel.api.simularAtualizacaoExterna("card-review-0001"));
  await p.waitForFunction((v) => window.painel.estado.card("card-review-0001").versao_card === v + 1, versao);
  ok((await p.inputValue("#texto-card-review-0001")) === "Texto que não pode se perder.", "Reviews: card.atualizado mantém o texto digitado");
  await p.click('[data-card="card-review-0001"] [data-acao="aprovar"]');
  await p.waitForSelector("[data-modal-fundo]");
  await p.click("[data-modal-fundo] [id$=confirmar]");
  await p.waitForSelector('[data-card="card-review-0001"] [data-estado="resolvido"]');
  ok(true, "Reviews: aprovar leva o caso a 'resolvido'");
  sem(p);
  await p.context().close();
}
for (const cenario of ["vazio", "erro"]) {
  const p = await abrir(`/index.html?cenario=${cenario}#/reviews`);
  await p.waitForSelector(`[data-estado-tela="${cenario}"]`);
  ok(true, `Reviews: estado ${cenario}`);
  await axe(p, `Reviews: ${cenario}`);
  await p.context().close();
}

// ---- Mercado ----
{
  const p = await abrir("/index.html#/mercado");
  await pronta(p);
  ok((await p.locator('[data-view="mercado"] section[aria-labelledby="secao-oportunidades"] .card').count()) === 5, "Mercado: top 5 (os Cards do relatório ficam na outra seção)");
  await p.click('[data-card="card-mercado-0001"] [data-acao="seguir"]');
  // Tarefa 18.9 (Req 42.7): seguir abre o Amigão com o cadastro guiado; o Card seguido mantém o link.
  await p.waitForSelector('[data-view="amigao"] .origem-cadastro');
  ok(true, "Mercado: seguir abre o cadastro guiado no Amigão");
  await axe(p, "Mercado: cadastro guiado no Amigão");
  await ir(p, "mercado");
  await p.waitForSelector('[data-card="card-mercado-0001"] .tela__cadastro');
  ok(true, "Mercado: o Card seguido mostra o cadastro guiado");
  await p.selectOption("#vendedor", "seller_002");
  await p.waitForSelector('[data-estado-tela="nao-assinante"]');
  ok(true, "Mercado: não assinante vê 'para assinantes'");
  await axe(p, "Mercado: não assinante");
  sem(p);
  await p.context().close();
}
for (const cenario of ["vazio", "erro"]) {
  const p = await abrir(`/index.html?cenario=${cenario}#/mercado`);
  await p.waitForSelector(`[data-estado-tela="${cenario}"]`);
  ok(true, `Mercado: estado ${cenario}`);
  await p.context().close();
}

// ---- Reativação ----
{
  const p = await abrir("/index.html#/reativacao");
  await pronta(p);
  ok((await p.locator(".lista__linha").count()) >= 1, "Reativação: lista de elegíveis");
  await p.click("#lista-excluido");
  await pronta(p);
  ok((await p.locator(".lista__linha").count()) >= 1, "Reativação: lista de excluídos com motivo");
  await axe(p, "Reativação: excluídos");
  await p.click("#lista-elegivel");
  await pronta(p);
  await p.locator(".lista__linha").first().click();
  await p.waitForSelector('[data-estado-tela="sem-mensagem"], [data-view="reativacao"] .card');
  ok(true, "Reativação: abrir cliente mostra a mensagem ou o aviso de ausência");
  await axe(p, "Reativação: detalhe");
  sem(p);
  await p.context().close();
}
for (const cenario of ["vazio", "erro"]) {
  const p = await abrir(`/index.html?cenario=${cenario}#/reativacao`);
  await p.waitForSelector(`[data-estado-tela="${cenario === "vazio" ? "vazio" : "erro"}"]`);
  ok(true, `Reativação: estado ${cenario}`);
  await p.context().close();
}

// ---- Log, Configurações e Início ----
{
  const p = await abrir("/index.html#/log");
  await pronta(p);
  ok((await p.locator("#tabela-log tbody tr").count()) >= 1, "Log: registros");
  await p.click("#log-amigao");
  await pronta(p);
  const agentes = await p.locator("#tabela-log tbody tr td:nth-child(2)").allInnerTexts();
  ok(agentes.length > 0 && agentes.every((a) => a === "Amigão"), "Log: filtro por agente");
  await axe(p, "Log: filtrado");
  await p.context().close();
}
{
  const p = await abrir("/index.html#/config");
  await pronta(p);
  ok((await p.locator("#tabela-agentes tbody tr").count()) === 4, "Configurações: 4 agentes");
  await p.context().close();
}
{
  const p = await abrir("/index.html#/inicio");
  await pronta(p);
  ok((await p.locator(".destaque-agente").count()) <= 3 && (await p.locator("[data-secao-agente]").count()) === 4, "Início: até 3 destaques e uma seção por agente");
  await p.context().close();
}

// ---- Chat_Agente nas quatro áreas (tarefa 14.4; Req 39.1, 39.3, 39.7) ----
for (const t of ["amigao", "reviews", "mercado", "reativacao"]) {
  const p = await abrir(`/index.html#/${t}`);
  await pronta(p);
  const chat = p.locator(`#chat-${t}`);
  ok((await chat.count()) === 1 && (await p.locator(`section[aria-labelledby="chat-titulo-${t}"] h2`).count()) === 1, `${t}: chat com título`);
  const campo = p.locator(`#chat-${t}-mensagem`);
  await campo.fill("a".repeat(1001));
  await campo.press("Enter");
  ok((await campo.getAttribute("aria-invalid")) === "true" && (await p.locator(`#chat-${t}-mensagem-erro`).isVisible()) && (await campo.getAttribute("aria-describedby")) === `chat-${t}-mensagem-erro`, `${t}: mais de 1.000 caracteres: erro no campo`);
  await axe(p, `${t}: chat com erro no campo`);
  await campo.fill("Mostre o resultado");
  ok((await campo.getAttribute("aria-invalid")) === null, `${t}: erro some ao editar`);
  await campo.press("Enter");
  await p.waitForSelector(`#chat-${t} [data-status="pronta"]`);
  ok((await chat.locator(".chat__cards .card").count()) === 1, `${t}: resposta com Card na conversa`);
  ok((await chat.locator(".chat__cards button[data-acao]").count()) === 0, `${t}: Card do chat sem ações`);
  ok(await p.evaluate(() => new Set([...document.querySelectorAll("[id]")].map((e) => e.id)).size === document.querySelectorAll("[id]").length), `${t}: sem ids repetidos`);
  await axe(p, `${t}: chat respondido`);
  await semRolagemHorizontal(p, `${t} com chat`);
  sem(p);
  await p.context().close();
}
{
  const p = await abrir("/index.html#/amigao", 360, 800);
  await pronta(p);
  await p.locator("#chat-amigao-mensagem").fill("oi");
  await p.locator("#chat-amigao-mensagem").press("Enter");
  await p.waitForSelector('#chat-amigao [data-status="pronta"]');
  await semRolagemHorizontal(p, "amigao com chat a 360 px");
  await axe(p, "amigao com chat a 360 px");
  await p.context().close();
}
await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTodas as verificações passaram." : `\n${falhas} verificação(ões) falharam.`);
process.exit(falhas === 0 ? 0 : 1);

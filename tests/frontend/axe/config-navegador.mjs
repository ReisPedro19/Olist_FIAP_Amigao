// Tela Configurações (Console_Admin) em navegador real (tarefa principal 22.2; Req 44.1 a 44.8, 29.10, 29.12,
// 32.7, 34.9, 34.10, 36.4; fluxo F6.4 do gate 6.6): ligar e desligar um agente e ver o efeito na tela dele, trocar
// o modelo de IA de um agente e de um Subagente_IA, ver o histórico com as diferenças, restaurar uma versão com
// confirmação (cancelar não muda nada), 422 junto ao campo, Perfis_LLM (cadastrar, editar, ativar, testar) só com
// nome e presença do segredo, Modo_Simulado com o 422 `sem_perfil_real_ativo`, aviso de 80% do orçamento, uso de IA
// por agente e modelo, papel seller sem acesso, teclado, larguras de 360 a 1920 px sem rolagem horizontal e axe.
// Requer: npm ci e npx playwright install chromium. Uso: node tests/frontend/axe/config-navegador.mjs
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
const abrir = async (caminho = "/index.html#/config", { largura = 1280 } = {}) => {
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
const textoDe = (p, seletor) => p.locator(seletor).first().innerText();
const fecharNotificacoes = (p) => p.evaluate(() => document.querySelectorAll(".notificacoes .notificacao").forEach((n) => n.remove()));
/** Fecha as notificações abertas, executa a ação e devolve o texto da notificação nova. */
const notificacaoDe = async (p, acao) => {
  await fecharNotificacoes(p);
  await acao();
  await p.waitForSelector(".notificacoes .notificacao");
  return (await p.locator(".notificacoes .notificacao").last().innerText()).trim();
};

// ---- Estrutura, Ambiente, orçamento e segredos ----
{
  const p = await abrir();
  ok((await p.title()) === "Configurações | Olist Intelligent Marketplace", "título da aba");
  ok((await p.locator("main h1").count()) === 1, "um h1");
  ok((await p.locator("#tabela-agentes tbody tr").count()) === 4, "tabela com os 4 agentes");
  ok((await textoDe(p, "#tabela-agentes caption")) !== (await textoDe(p, "#secao-agentes")), "ID-20: a legenda da tabela não repete o título");
  const modo = await textoDe(p, "[data-modo-simulado]");
  ok(modo.startsWith("ligado") && modo.includes("Modo simulado"), `ID-20: Modo simulado diz "ligado" com o selo ao lado (${modo.replace(/\s+/g, " ")})`);
  const aviso = await textoDe(p, '[data-aviso="orcamento"]');
  ok(aviso.includes("82,5%") && aviso.includes("165.000") && aviso.includes("200.000"), "Req 34.9: aviso de 80% do orçamento com o percentual recebido");
  ok((await p.locator('[data-aviso="orcamento"]').getAttribute("role")) === "status", "aviso do orçamento anunciado (role status)");
  const perfis = await textoDe(p, "#tabela-perfis");
  ok(perfis.includes("OPENAI_API_KEY") && perfis.includes("ausente no cofre") && perfis.includes("AWS_BEDROCK_CREDENCIAL") && perfis.includes("presente no cofre"), "Req 32.7: nome do segredo e presença");
  ok(perfis.includes("transferência internacional") && perfis.includes("indisponível"), "transferência internacional e perfil indisponível");
  ok((await p.locator('#form-perfil input[type="password"], input[name*="chave"], input[name*="api_key"]').count()) === 0, "nenhum campo de valor de segredo");
  const uso = await textoDe(p, "#tabela-uso");
  ok(uso.includes("Amigão") && uso.includes("simulado-padrao") && uso.includes("61.000") && uso.includes("R$ 0,00") && uso.includes("3,0%") && uso.includes("120 ms") && uso.includes("sem base"), "Req 34.10: tokens, custo, reserva e latência por agente e modelo");
  const efetiva = await textoDe(p, "#tabela-efetiva");
  ok(efetiva.includes("llm.perfil") && efetiva.includes("Global") && efetiva.includes("frete.sinal_pesa_pct") && efetiva.includes("agente"), "Req 29.12: configuração efetiva com a origem");
  ok((await p.locator('[data-efetiva="explicador_amigao"] summary').count()) === 1, "efetiva do Subagente_IA recolhível");
  const historico = await textoDe(p, ".versoes");
  ok(historico.includes("Versão 2") && historico.includes("Versão 1") && historico.includes("admin:demo") && historico.includes("15/10/2018 12:00") && historico.includes("frete.sinal_pesa_pct"), "Req 44.6: versões com data, responsável e diferenças");
  ok((await p.locator("#diff-2 tbody tr").count()) === 1 && (await textoDe(p, "#diff-2 tbody tr")).includes("25") && (await textoDe(p, "#diff-2 tbody tr")).includes("20"), "diff da versão 2: antes 25, depois 20");
  ok((await p.locator("#reverter-2").count()) === 0 && (await p.locator("#reverter-1").count()) === 1, "a versão ativa não tem restaurar");
  await axe(p, "Configurações (1280 px)");
  await p.click('[data-efetiva="explicador_amigao"] summary');
  await axe(p, "Configurações com efetiva do subagente aberta");
  ok(p.erros.length === 0, `sem erros no console ${p.erros.join(" | ")}`);
  await p.context().close();
}

// ---- F6.4: desligar e ligar um agente; o efeito aparece na tela dele ----
{
  const p = await abrir();
  await p.uncheck("#cfg-habilitado");
  const n = await notificacaoDe(p, () => p.click("#config-salvar"));
  ok(/versão 3/.test(n), `desligar o Amigão cria a versão 3 (${n})`);
  await pronta(p);
  ok((await p.evaluate(() => document.activeElement?.id)) === "config-salvar", "foco volta ao botão salvar");
  ok((await textoDe(p, '#tabela-agentes tr[data-linha="amigao"]')).includes("desligado"), "tabela mostra o Amigão desligado");
  ok((await textoDe(p, ".versoes")).includes("Versão 3") && (await textoDe(p, "#diff-3")).includes("habilitado"), "histórico ganha a versão 3 com o campo habilitado");
  await p.evaluate(() => window.painel.irPara("amigao"));
  await p.waitForSelector('section[data-view="amigao"]');
  await pronta(p);
  ok((await p.locator('[data-estado-tela="desabilitado"]').count()) >= 1, "Req 29.10: a tela do Amigão mostra agente desabilitado");
  await p.evaluate(() => window.painel.irPara("config"));
  await p.waitForSelector("#cfg-habilitado");
  await pronta(p);
  await p.check("#cfg-habilitado");
  ok(/versão 4/.test(await notificacaoDe(p, () => p.click("#config-salvar"))), "ligar de novo cria a versão 4");
  ok((await notificacaoDe(p, () => p.click("#config-salvar"))).includes("Nada mudou"), "salvar sem mudança não cria versão (ADM-P15)");
  ok(p.erros.length === 0, `sem erros no console ${p.erros.join(" | ")}`);
  await p.context().close();
}

// ---- F6.4: trocar o modelo de IA do agente e do Subagente_IA ----
{
  const p = await abrir();
  await p.selectOption("#cfg-llm-perfil", "simulado-reserva");
  await p.selectOption("#cfg-subagentes-explicador_amigao-llm-perfil", "ollama-local");
  await p.uncheck("#cfg-llm-fallback-simulado-reserva");
  ok(/versão 3/.test(await notificacaoDe(p, () => p.click("#config-salvar"))), "trocar o modelo de IA cria versão nova");
  await pronta(p);
  ok((await textoDe(p, '#tabela-agentes tr[data-linha="amigao"]')).includes("simulado-reserva"), "tabela mostra o modelo efetivo novo");
  const diff = await textoDe(p, "#diff-3");
  ok(diff.includes("llm.perfil") && diff.includes("subagentes.explicador_amigao.llm.perfil") && diff.includes("ollama-local"), "diff com o modelo do agente e do subagente");
  const efetiva = await textoDe(p, "#tabela-efetiva");
  ok(/llm\.perfil\s+simulado-reserva\s+agente/.test(efetiva), "efetiva: llm.perfil vem do agente");
  await p.context().close();
}

// ---- 422 junto ao campo (Req 44.8) e erro local de número ----
{
  const p = await abrir();
  await p.fill("#cfg-llm-temperatura", "5");
  await p.fill("#cfg-limites-amostra_minima", "0");
  await p.click("#config-salvar");
  await p.waitForSelector("#cfg-llm-temperatura-erro");
  ok((await p.getAttribute("#cfg-llm-temperatura", "aria-invalid")) === "true" && (await textoDe(p, "#cfg-llm-temperatura-erro")).includes("fora do intervalo"), "temperatura 5: erro junto ao campo");
  ok((await textoDe(p, "#cfg-limites-amostra_minima-erro")).includes("a partir de 1"), "amostra 0: limiar_invalido junto ao campo");
  ok((await p.locator("#form-config .resumo-erros").count()) >= 1, "resumo com os dois erros");
  ok((await p.evaluate(() => document.activeElement?.id)) === "cfg-llm-temperatura", "foco no primeiro campo inválido");
  ok((await p.inputValue("#cfg-llm-temperatura")) === "5", "o valor digitado fica");
  await axe(p, "formulário com erros do 422");
  await p.fill("#cfg-llm-temperatura", "abc");
  await p.fill("#cfg-limites-amostra_minima", "");
  await p.click("#config-salvar");
  await p.waitForFunction(() => document.querySelector("#cfg-llm-temperatura-erro")?.textContent.includes("número"));
  ok(true, "texto que não é número: erro local antes de enviar");
  // Perfil inexistente na cadeia não tem controle próprio: aparece no topo do formulário com o caminho.
  await p.fill("#cfg-llm-temperatura", "");
  await p.selectOption("#config-item", "reviews_alertas");
  await pronta(p);
  ok((await p.evaluate(() => document.activeElement?.id)) === "config-item", "trocar o item mantém o foco no seletor");
  await p.selectOption("#cfg-llm-perfil", "openai-gpt");
  await p.click("#config-salvar");
  await p.waitForSelector("#cfg-llm-perfil-erro");
  ok((await textoDe(p, "#cfg-llm-perfil-erro")).includes("só aceita modelo de IA local"), "Reviews com modelo externo: perfil_externo_nao_permitido");
  ok(p.erros.length === 0, `sem erros no console ${p.erros.join(" | ")}`);
  await p.context().close();
}

// ---- Rollback com confirmação (Req 44.7) ----
{
  const p = await abrir();
  await p.focus("#reverter-1");
  await p.keyboard.press("Enter");
  await p.waitForSelector("[data-modal-fundo]");
  ok((await textoDe(p, "[role=dialog]")).includes("versão 1"), "modal cita a versão escolhida");
  ok((await p.evaluate(() => document.activeElement?.id)) === "modal-cancelar", "foco no cancelar");
  await axe(p, "modal de rollback");
  await p.keyboard.press("Escape");
  await p.waitForSelector("[data-modal-fundo]", { state: "detached" });
  ok((await p.evaluate(() => document.activeElement?.id)) === "reverter-1", "Esc fecha e devolve o foco");
  ok((await p.locator(".versao").count()) === 2, "cancelar não cria versão");
  await p.click("#reverter-1");
  const n = await notificacaoDe(p, () => p.click("#modal-confirmar"));
  ok(n.includes("versão 1") && n.includes("3"), `rollback cria versão nova (${n})`);
  await pronta(p);
  ok((await p.locator(".versao").count()) === 3 && (await textoDe(p, "#diff-3")).includes("25"), "versão 3 com o conteúdo da 1");
  ok((await p.evaluate(() => document.activeElement?.id)) === "secao-versoes", "foco no título do histórico");
  await p.context().close();
}

// ---- Perfis_LLM: testar, ativar (impedido), cadastrar, editar e 422 no campo ----
{
  const p = await abrir();
  ok((await notificacaoDe(p, () => p.click("#perfil-bedrock-claude-testar"))).includes("teste de conexão real ainda indisponível"), "teste do Bedrock falha com teste_indisponivel");
  ok((await textoDe(p, '#tabela-perfis tr[data-linha="bedrock-claude"]')).includes("falhou em 17/10/2018"), "último teste aparece na linha");
  ok((await p.evaluate(() => document.activeElement?.id)) === "perfil-bedrock-claude-testar", "foco volta ao botão testar");
  ok((await notificacaoDe(p, () => p.click("#perfil-openai-gpt-ativar"))).includes("segredo não está no cofre"), "ativar com segredo ausente: PERFIL_INDISPONIVEL");
  ok((await notificacaoDe(p, () => p.click("#perfil-bedrock-claude-ativar"))).includes("teste de conexão falhou"), "ativar com teste falho: impedido (Req 34.6)");
  ok((await textoDe(p, '#tabela-perfis tr[data-linha="bedrock-claude"]')).includes("inativo"), "o perfil continua inativo");
  ok((await notificacaoDe(p, () => p.click("#perfil-simulado-reserva-desativar"))).includes("desativado"), "desativar o simulado-reserva");
  ok((await p.evaluate(() => document.activeElement?.id)) === "perfil-simulado-reserva-ativar", "foco no botão que trocou para ativar");
  ok((await notificacaoDe(p, () => p.click("#perfil-simulado-reserva-ativar"))).includes("ativado"), "ativar de novo (simulado passa no teste)");
  // Cadastro com erros do 422 no caminho perfis[i].campo.
  await p.click("#perfil-novo");
  ok((await p.evaluate(() => document.activeElement?.id)) === "perfil-id", "foco no primeiro campo do cadastro");
  await p.fill("#perfil-id", "anthropic-claude");
  await p.selectOption("#perfil-provedor", "anthropic");
  await p.click("#perfil-salvar");
  await p.waitForSelector("#perfil-segredo_ref-erro");
  ok((await textoDe(p, "#perfil-modelo-erro")).includes("Preencha") && (await textoDe(p, "#perfil-regiao_processamento-erro")).includes("Preencha"), "422 perfis[5].campo aparece junto ao campo");
  await axe(p, "cadastro de perfil com erros");
  await p.fill("#perfil-segredo_ref", "sk-abcdefghijklmnopqrstuvwxyz123456");
  await p.fill("#perfil-modelo", "modelo-a-definir");
  await p.fill("#perfil-regiao_processamento", "us-east-1");
  await p.click("#perfil-salvar");
  await p.waitForTimeout(600);
  const erroSegredo = (await p.locator("#perfil-segredo_ref-erro").textContent().catch(() => "")) ?? "";
  ok(erroSegredo.includes("chave de acesso"), `valor com cara de chave: segredo_em_configuracao junto ao campo (${erroSegredo})`);
  await p.fill("#perfil-segredo_ref", "ANTHROPIC_API_KEY");
  ok((await notificacaoDe(p, () => p.click("#perfil-salvar"))).includes("cadastrado"), "cadastro aceito");
  const linha = await textoDe(p, '#tabela-perfis tr[data-linha="anthropic-claude"]');
  ok(linha.includes("ANTHROPIC_API_KEY") && linha.includes("ausente no cofre") && linha.includes("transferência internacional"), "perfil novo com nome do segredo, ausência e transferência");
  ok(!(await p.content()).includes("sk-abcdefghijklmnopqrstuvwxyz123456"), "o valor recusado não fica na página");
  await p.click("#perfil-anthropic-claude-editar");
  ok((await p.getAttribute("#perfil-id", "readonly")) !== null && (await p.inputValue("#perfil-modelo")) === "modelo-a-definir", "edição: id só leitura e valores atuais");
  await p.fill("#perfil-regiao_processamento", "br");
  ok((await notificacaoDe(p, () => p.click("#perfil-salvar"))).includes("salvo"), "edição aceita");
  ok(!(await textoDe(p, '#tabela-perfis tr[data-linha="anthropic-claude"]')).includes("transferência internacional"), "região do Brasil: sem transferência internacional");
  ok(p.erros.length === 0, `sem erros no console ${p.erros.join(" | ")}`);
  await p.context().close();
}

// ---- Modo_Simulado: 422 enquanto não há perfil real testado (ADM-P2) ----
{
  const p = await abrir();
  await p.click("#config-modo");
  await p.waitForSelector("#config-modo-erro");
  ok((await textoDe(p, "#config-modo-erro")).includes("ative antes um modelo de IA real"), "desligar o modo simulado sem perfil real: mensagem junto ao botão");
  ok((await p.evaluate(() => document.activeElement?.id)) === "config-modo", "foco fica no botão");
  ok((await textoDe(p, "[data-modo-simulado]")).startsWith("ligado"), "o modo continua ligado");
  await axe(p, "Modo simulado com o 422");
  await p.context().close();
}

// ---- Papel seller: sem acesso ----
{
  const p = await abrir("/index.html?papel=seller#/config");
  ok((await p.locator(".nav-item[data-tela='config']").count()) === 0 && p.url().endsWith("#/inicio"), "seller não vê nem abre Configurações");
  await p.context().close();
}

// ---- Teclado e larguras ----
{
  const p = await abrir();
  // Seletor nativo: o navegador cuida das setas. Aqui confere a troca de item e a operação por Espaço e Enter.
  await p.selectOption("#config-item", "reviews_alertas");
  await p.waitForSelector('section[data-item="reviews_alertas"]');
  await pronta(p);
  ok((await p.locator('section[data-item="reviews_alertas"]').count()) === 1, "troca do item pelo seletor");
  await p.focus("#cfg-habilitado");
  await p.keyboard.press("Space");
  ok((await p.isChecked("#cfg-habilitado")) === false, "teclado: Espaço desliga o agente");
  await p.focus("#config-salvar");
  ok(/versão 3/.test(await notificacaoDe(p, () => p.keyboard.press("Enter"))), "teclado: Enter salva");
  ok((await p.evaluate(() => document.activeElement?.id)) === "config-salvar", "foco no salvar depois de salvar");
  ok((await p.locator('[data-subagente="classificador"]').count()) === 1 && (await p.locator('[data-subagente="redator_review"]').count()) === 1, "Reviews: os dois Subagentes_IA no formulário");
  await p.context().close();
}
for (const largura of [360, 768, 1024, 1440, 1920]) {
  const p = await abrir("/index.html#/config", { largura });
  const rola = await p.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
  ok(!rola, `${largura} px: sem rolagem horizontal`);
  const alvos = await p.evaluate(() => [...document.querySelectorAll("[data-conteudo] button, [data-conteudo] select, [data-conteudo] .campo__marcar")].filter((e) => e.getClientRects().length).map((e) => e.getBoundingClientRect()).filter((r) => r.height < 44 || r.width < 44).length);
  ok(alvos === 0, `${largura} px: alvos de pelo menos 44 × 44 px (${alvos} menores)`);
  if (largura === 360) await axe(p, "Configurações (360 px)");
  await p.context().close();
}

await navegador.close();
servidor.close();
console.log(falhas ? `${falhas} falha(s)` : "tudo ok");
process.exit(falhas ? 1 : 0);

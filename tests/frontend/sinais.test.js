// Testes da tarefa fe 4.3 (FE Req 24.1, 24.2, 24.4 a 24.7). Foco visível, teclado e axe em navegador real:
// axe/sinais-navegador.mjs. A interface usa a API simulada, sem rede.
import { test } from "node:test";
import assert from "node:assert/strict";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { criarApiSimulada, ErroDaApi } from "../../Prototipo/api-simulada.js";
import { OPERACOES } from "../../Prototipo/api.js";
import { card } from "../../Prototipo/components/card.js";
import {
  abaPorTecla,
  abasDoLog,
  ativarAba,
  clienteCurto,
  entradaDeJornada,
  grupoDeControle,
  ligarAbas,
  ligarAnaliseHumana,
  motivoDeExclusao,
  nomeDoAgenteDeOrigem,
  notaDeSinal,
  notasDeSinais,
  ocultarPii,
  painelAnaliseHumana,
  registrarDecisao,
} from "../../Prototipo/components/sinais.js";
import { readFileSync } from "node:fs";

const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const api = (extra = {}) => criarApiSimulada({ dados: { ...DADOS, ...extra }, agendaChat: async () => {} });
const PSEUDO = "cp1_275379c2eac80538b2575058117a5d67";

const risco = { tipo: "risco_logistico_alto", origem: "amigao", resumo: "Amigão indicou risco logístico alto nesta rota." };
const atendimento = { tipo: "atendimento_recentemente_aberto", origem: "reviews_alertas", resumo: "Reviews + Alertas tem atendimento aberto para este cliente." };
const jornada = { tipo: "log_de_jornada", origem: "reviews_alertas", resumo: "Reviews + Alertas registrou atraso de entrega." };

// ---- Req 24.1: nota com agente de origem e resumo ----
test("a nota mostra o nome do agente de origem e o resumo, com ícone (Req 24.1)", () => {
  const h = paraHtml(notaDeSinal(risco));
  assert.ok(h.includes("Informação de Amigão"));
  assert.ok(h.includes("Amigão indicou risco logístico alto nesta rota."));
  assert.match(h, /<svg[^>]*aria-hidden="true"/);
  assert.match(h, /data-sinal="risco_logistico_alto"/);
});
test("o nome do agente vem do id técnico do contrato", () => {
  assert.equal(nomeDoAgenteDeOrigem("reviews_alertas"), "Reviews + Alertas");
  assert.equal(nomeDoAgenteDeOrigem("mercado"), "Olist Plus · Mercado");
  assert.equal(nomeDoAgenteDeOrigem("reativacao"), "Olist Plus · Reativação");
  assert.equal(nomeDoAgenteDeOrigem("outro"), null);
  assert.equal(nomeDoAgenteDeOrigem(undefined), null);
});
test("sem sinais, a lista não é desenhada", () => {
  assert.equal(notasDeSinais([]), null);
  assert.equal(notasDeSinais(undefined), null);
});
test("as notas seguem a ordem recebida, em lista rotulada", () => {
  const h = paraHtml(notasDeSinais([risco, atendimento]));
  assert.match(h, /^<ul[^>]*aria-label="Informações de outros agentes"/);
  assert.ok(h.indexOf("Amigão indicou") < h.indexOf("Reviews + Alertas tem"));
});
test("sinal com origem desconhecida ou sem resumo não vira nota", () => {
  assert.equal(notaDeSinal({ tipo: "padrao_recorrente", origem: "inexistente", resumo: "x" }), null);
  assert.equal(notaDeSinal({ tipo: "padrao_recorrente", origem: "amigao", resumo: "  " }), null);
  assert.equal(notaDeSinal(null), null);
});
test("texto da API não vira marcação", () => {
  const h = paraHtml(notaDeSinal({ ...risco, resumo: '<img src=x onerror="alert(1)">' }));
  assert.ok(!h.includes("<img"));
  assert.ok(h.includes("&lt;img"));
});
test("o Card mostra a nota depois do texto e antes do rodapé", () => {
  const h = paraHtml(card({ agente: "reviews", titulo: "Caso", texto: "Texto do caso.", confianca: "alta", dataReferencia: "2018-10-17", n: 3, notas: notasDeSinais([risco]) }));
  assert.ok(h.indexOf('class="card__texto"') < h.indexOf('data-sinais'));
  assert.ok(h.indexOf("data-sinais") < h.indexOf("<footer"));
});
test("o Card sem notas fica como antes", () => {
  const h = paraHtml(card({ agente: "amigao", titulo: "Caso", confianca: "alta", notas: notasDeSinais([]) }));
  assert.ok(!h.includes("data-sinais"));
});

// ---- Req 24.6: log_de_jornada só no Log/Auditoria ----
test("log_de_jornada nunca vira nota de Card (Req 24.6)", () => {
  assert.equal(notaDeSinal(jornada), null);
  assert.equal(notasDeSinais([jornada]), null);
  const h = paraHtml(notasDeSinais([jornada, risco]));
  assert.ok(!h.includes("log_de_jornada"));
  assert.ok(!h.includes("registrou atraso"));
  assert.ok(h.includes("Amigão indicou"));
});
test("a entrada de jornada traduz o evento e mostra categoria, UF e caso", () => {
  const h = paraHtml(entradaDeJornada({ evento: "iminente", categoria_canonica: "moveis_decoracao", uf_destino: "RJ", caso_id: "caso-001", severidade: "media" }));
  assert.ok(h.includes("atraso iminente"));
  assert.ok(h.includes("Categoria: moveis decoracao"));
  assert.ok(h.includes("UF de destino: RJ"));
  assert.ok(h.includes("Caso: caso-001"));
  assert.match(h, /data-sinal="log_de_jornada"/);
});

// ---- Req 24.4: só cliente_pseudo ----
test("e-mail, CPF e telefone no texto da API são ocultados (Req 24.4)", () => {
  assert.equal(ocultarPii("Contato ana@exemplo.com.br"), "Contato dado oculto");
  assert.ok(!ocultarPii("CPF 123.456.789-09 do cliente").includes("123.456.789-09"));
  assert.ok(!ocultarPii("Ligue (11) 91234-5678 hoje").includes("91234"));
  assert.equal(ocultarPii("Reviews + Alertas tem atendimento aberto."), "Reviews + Alertas tem atendimento aberto.");
});
test("a nota oculta PII que venha no resumo", () => {
  const h = paraHtml(notaDeSinal({ ...atendimento, resumo: "Cliente ana@exemplo.com com atendimento aberto." }));
  assert.ok(!h.includes("ana@exemplo.com"));
  assert.ok(h.includes("dado oculto"));
});
test("o cliente aparece só pela forma curta do cliente_pseudo", () => {
  assert.equal(clienteCurto(PSEUDO), "····5d67");
  const h = paraHtml(motivoDeExclusao({ clientePseudo: PSEUDO, motivo: "sem_opt_in" }));
  assert.ok(h.includes("Cliente ····5d67"));
  assert.ok(!h.includes(PSEUDO));
});

// ---- Req 24.2: motivo de exclusão e origem ----
test("exclusão por atendimento recente mostra o motivo e a origem Reviews + Alertas (Req 24.2)", () => {
  const h = paraHtml(motivoDeExclusao({ clientePseudo: PSEUDO, motivo: "atendimento_recentemente_aberto", origem: null }));
  assert.ok(h.includes("Motivo da exclusão: tem atendimento recente em aberto"));
  assert.ok(h.includes("Origem: Reviews + Alertas"));
});
test("a origem do atendimento recente é Reviews + Alertas mesmo se a API mandar outra", () => {
  const h = paraHtml(motivoDeExclusao({ clientePseudo: PSEUDO, motivo: "atendimento_recentemente_aberto", origem: "amigao" }));
  assert.ok(h.includes("Origem: Reviews + Alertas"));
  assert.ok(!h.includes("Origem: Amigão"));
});
test("outros motivos mostram a origem só quando a API a informa", () => {
  const sem = paraHtml(motivoDeExclusao({ clientePseudo: PSEUDO, motivo: "sem_opt_in", origem: null }));
  assert.ok(sem.includes("não autorizou receber mensagens"));
  assert.ok(!sem.includes("Origem:"));
  const com = paraHtml(motivoDeExclusao({ clientePseudo: PSEUDO, motivo: "reclamacao_em_aberto", origem: "reviews_alertas" }));
  assert.ok(com.includes("Origem: Reviews + Alertas"));
});
test("motivo fora da tabela aparece como veio; cliente é obrigatório", () => {
  assert.ok(paraHtml(motivoDeExclusao({ clientePseudo: PSEUDO, motivo: "motivo_novo" })).includes("motivo_novo"));
  assert.throws(() => motivoDeExclusao({ motivo: "sem_opt_in" }), TypeError);
});
test("a API simulada informa a origem da exclusão por atendimento recente", async () => {
  const fila = structuredClone(DADOS.reativacao_fila);
  fila[0] = { ...fila[0], elegivel: false, contato: { opt_in: true, bloqueio: "atendimento_recentemente_aberto" } };
  const r = await api({ reativacao_fila: fila }).listarFilaReativacao({ sellerId: fila[0].seller_id, status: "excluido" });
  const item = r.itens.find((i) => i.cliente_pseudo === fila[0].cliente_pseudo);
  assert.equal(item.motivo_exclusao, "atendimento_recentemente_aberto");
  assert.equal(item.origem_exclusao, "reviews_alertas");
  const h = paraHtml(motivoDeExclusao({ clientePseudo: item.cliente_pseudo, motivo: item.motivo_exclusao, origem: item.origem_exclusao }));
  assert.ok(h.includes("Origem: Reviews + Alertas"));
});

// ---- Req 24.7: grupo de controle ----
test("o grupo de controle mostra só a quantidade, sem lista (Req 24.7)", () => {
  const h = paraHtml(grupoDeControle(5));
  assert.ok(h.includes("5 clientes no grupo de comparação"));
  assert.ok(!h.includes("<li") && !h.includes("<ul"));
  assert.ok(h.includes("não aparecem na lista"));
  assert.ok(paraHtml(grupoDeControle(1)).includes("1 cliente no grupo de comparação"));
  assert.ok(paraHtml(grupoDeControle(0)).includes("0 clientes no grupo de comparação"));
});
test("quantidade inválida do grupo de controle lança erro", () => {
  for (const n of [-1, 1.5, "3", null, undefined, NaN]) assert.throws(() => grupoDeControle(n), RangeError);
});
test("a quantidade vem do resumo da API simulada", async () => {
  const sellerId = DADOS.personas[0].seller_id;
  assert.equal((await api().obterResumoReativacao({ sellerId })).controle, 0);
  const r = await api({ reativacao_controle: { [sellerId]: 7 } }).obterResumoReativacao({ sellerId });
  assert.equal(r.controle, 7);
  assert.ok(paraHtml(grupoDeControle(r.controle)).includes("7 clientes"));
  assert.ok(!Object.keys(r).some((k) => /cliente_pseudo|itens/.test(k)));
});

// ---- Req 24.5: aba "Análise humana" só para o Administrador ----
const painelRegistro = { tag: "div", attrs: { id: "painel-registro" }, filhos: ["Registro do log"] };
const ITEM = { id: "ah-001", sinal: { origem: "reviews_alertas", dimensao: "uf", valor: "AM", contagem: 6, janela_dias: 30, limiar: 5, evidencias: ["caso-001"] }, status: "pendente", decisao: null, responsavel: null, ts: "2018-10-17T12:00:00+00:00" };

test("o seller não recebe aba nem fila (Req 24.5)", () => {
  const no = abasDoLog({ administrador: false, painelRegistro, itens: [ITEM] });
  assert.equal(no, painelRegistro);
  assert.ok(!paraHtml(no).includes("Análise humana"));
  assert.equal(abasDoLog({ painelRegistro }), painelRegistro);
});
test("o Administrador recebe as abas Registro e Análise humana, com ARIA", () => {
  const h = paraHtml(abasDoLog({ administrador: true, painelRegistro, itens: [ITEM] }));
  assert.match(h, /role="tablist"/);
  assert.equal((h.match(/role="tab"/g) ?? []).length, 2);
  assert.match(h, /id="log-aba-registro"[^>]*aria-selected="true"|aria-selected="true"[^>]*id="log-aba-registro"/);
  assert.match(h, /id="log-aba-analise"[^>]*tabindex="-1"|tabindex="-1"[^>]*id="log-aba-analise"/);
  assert.match(h, /id="log-painel-analise"[^>]*hidden|hidden[^>]*id="log-painel-analise"/);
  assert.ok(h.includes("Análise humana"));
  assert.ok(h.includes("Registro do log"));
  assert.throws(() => abasDoLog({ administrador: true }), TypeError);
});
test("a fila mostra o padrão e as três decisões (Req 24.5)", () => {
  const h = paraHtml(painelAnaliseHumana({ itens: [ITEM] }));
  assert.ok(h.includes("<strong"));
  assert.ok(h.includes("AM"));
  assert.ok(h.includes("Agrupado por: UF de destino"));
  assert.ok(!h.includes("limiar") && !h.includes("Dimensão"));
  assert.ok(h.includes("Reviews + Alertas"));
  assert.ok(h.includes("6 ocorrências em 30 dias"));
  assert.ok(h.includes("valor mínimo para alerta: 5"));
  for (const d of ["piloto no Mercado", "revisão PDCA", "sem ação"]) assert.ok(h.includes(`>${d}<`), d);
  assert.equal((h.match(/data-decisao=/g) ?? []).length, 3);
  assert.match(h, /role="group"[^>]*aria-label="Decisão para este padrão"/);
  assert.match(h, /aria-label="decidir piloto no Mercado"/);
  assert.match(h, /role="status"/);
});
test("item decidido mostra a decisão e não oferece botões", () => {
  const h = paraHtml(painelAnaliseHumana({ itens: [{ ...ITEM, status: "decidido", decisao: "revisao_pdca" }] }));
  assert.ok(h.includes("Decisão registrada: revisão PDCA"));
  assert.ok(!h.includes("data-decisao"));
});
test("fila vazia mostra o texto de vazio", () => {
  assert.ok(paraHtml(painelAnaliseHumana({ itens: [] })).includes("Nenhum padrão recorrente à espera de decisão."));
});
test("a API simulada só entrega a fila ao Administrador", async () => {
  const a = api();
  assert.ok(OPERACOES.includes("listarAnaliseHumana") && OPERACOES.includes("decidirAnaliseHumana"));
  await assert.rejects(a.listarAnaliseHumana({ papel: "seller" }), (e) => e instanceof ErroDaApi && e.status === 403 && e.codigo === "ACESSO_NEGADO");
  const r = await a.listarAnaliseHumana({ papel: "administrador" });
  assert.ok(r.itens.length >= 1);
  assert.ok(r.itens.every((i) => i.status === "pendente" && i.sinal.evidencias.every((e) => typeof e === "string")));
  assert.ok(!JSON.stringify(r).includes("cliente_pseudo"));
});
test("registrar a decisão grava na API e a repetição é recusada", async () => {
  const a = api();
  const [item] = (await a.listarAnaliseHumana({ papel: "administrador" })).itens;
  const ok = await registrarDecisao(item, "piloto_mercado", (id, decisao) => a.decidirAnaliseHumana({ papel: "administrador", id, decisao }));
  assert.equal(ok.ok, true);
  assert.equal(ok.texto, "Decisão registrada: piloto no Mercado");
  assert.equal(ok.item.status, "decidido");
  const pendentes = await a.listarAnaliseHumana({ papel: "administrador", status: "pendente" });
  assert.ok(!pendentes.itens.some((i) => i.id === item.id));
  await assert.rejects(a.decidirAnaliseHumana({ papel: "administrador", id: item.id, decisao: "sem_acao" }), (e) => e.status === 422 && e.codigo === "ACAO_NAO_PERMITIDA");
  const log = await a.consultarLog({ sellerId: DADOS.personas[0].seller_id });
  assert.ok(Array.isArray(log.itens));
});
test("erro da API vira o aviso de falha, sem derrubar a tela", async () => {
  const r = await registrarDecisao(ITEM, "sem_acao", () => Promise.reject(new Error("falha")));
  assert.deepEqual({ ok: r.ok, texto: r.texto }, { ok: false, texto: "Não foi possível registrar a decisão. Tente de novo em alguns segundos." });
  await assert.rejects(registrarDecisao(ITEM, "outra", async () => ({})), RangeError);
});
test("item já decidido não chama a API de novo", async () => {
  let chamadas = 0;
  const r = await registrarDecisao({ ...ITEM, status: "decidido", decisao: "sem_acao" }, "piloto_mercado", async () => chamadas++);
  assert.equal(chamadas, 0);
  assert.equal(r.ok, false);
});

// ---- Teclado das abas ----
test("setas, Home e End circulam entre as abas", () => {
  assert.equal(abaPorTecla("ArrowRight", 0, 2), 1);
  assert.equal(abaPorTecla("ArrowRight", 1, 2), 0);
  assert.equal(abaPorTecla("ArrowLeft", 0, 2), 1);
  assert.equal(abaPorTecla("Home", 1, 2), 0);
  assert.equal(abaPorTecla("End", 0, 2), 1);
  assert.equal(abaPorTecla("Tab", 0, 2), null);
  assert.equal(abaPorTecla("ArrowRight", 0, 0), null);
});

/** Elemento mínimo para exercitar delegação sem DOM. */
function elemento(attrs = {}, extra = {}) {
  const a = { ...attrs };
  const e = {
    ...extra,
    attrs: a,
    getAttribute: (n) => a[n] ?? null,
    setAttribute: (n, v) => void (a[n] = String(v)),
    removeAttribute: (n) => void delete a[n],
    focus() {
      e.focado = true;
    },
  };
  return e;
}
test("ativarAba troca aria-selected, tabindex e o painel visível", () => {
  const abas = [elemento({ role: "tab", "aria-selected": "true", tabindex: "0", "aria-controls": "p1" }), elemento({ role: "tab", "aria-selected": "false", tabindex: "-1", "aria-controls": "p2" })];
  const paineis = { p1: elemento({}), p2: elemento({ hidden: "" }) };
  const raiz = { querySelectorAll: () => abas, querySelector: (s) => paineis[s.slice(1)] };
  ativarAba(raiz, abas[1]);
  assert.equal(abas[0].getAttribute("aria-selected"), "false");
  assert.equal(abas[1].getAttribute("aria-selected"), "true");
  assert.equal(abas[1].getAttribute("tabindex"), "0");
  assert.equal(abas[0].getAttribute("tabindex"), "-1");
  assert.equal(paineis.p2.getAttribute("hidden"), null);
  assert.equal(paineis.p1.getAttribute("hidden"), "");
});
test("ligarAbas move o foco com as setas e desliga ao final", () => {
  const abas = [elemento({ role: "tab", "aria-selected": "true", "aria-controls": "p1" }), elemento({ role: "tab", "aria-selected": "false", "aria-controls": "p2" })];
  for (const a of abas) a.closest = () => a;
  const ouvintes = new Map();
  const raiz = { contains: () => true, querySelectorAll: () => abas, querySelector: () => null, addEventListener: (t, f) => ouvintes.set(t, f), removeEventListener: (t) => ouvintes.delete(t) };
  const desligar = ligarAbas(raiz);
  let impedido = false;
  ouvintes.get("keydown")({ key: "ArrowRight", target: abas[0], preventDefault: () => (impedido = true) });
  assert.equal(impedido, true);
  assert.equal(abas[1].focado, true);
  assert.equal(abas[1].getAttribute("aria-selected"), "true");
  ouvintes.get("click")({ target: abas[0] });
  assert.equal(abas[0].getAttribute("aria-selected"), "true");
  desligar();
  assert.equal(ouvintes.size, 0);
});

// ---- Botões de decisão ----
test("ligarAnaliseHumana desabilita durante o envio, anuncia o resultado e ignora clique duplo", async () => {
  const botoes = ["piloto_mercado", "revisao_pdca", "sem_acao"].map((d) => elemento({ "data-decisao": d }));
  const estado = elemento({}, { textContent: "" });
  const removidos = [];
  const grupo = elemento({}, { parentNode: { removeChild: (n) => removidos.push(n) } });
  const itemEl = elemento({ "data-item": "ah-001" }, { querySelectorAll: () => botoes, querySelector: (s) => (s === ".analise__estado" ? estado : s === ".analise__decisoes" ? grupo : null) });
  for (const b of botoes) b.closest = (s) => (s === "[data-decisao]" ? b : itemEl);
  const ouvintes = new Map();
  const raiz = { contains: () => true, addEventListener: (t, f) => ouvintes.set(t, f), removeEventListener: (t) => ouvintes.delete(t) };
  const chamadas = [];
  let liberar;
  const trava = new Promise((r) => (liberar = r));
  ligarAnaliseHumana(raiz, { aoDecidir: async (id, d) => (chamadas.push([id, d]), trava) });
  const primeiro = ouvintes.get("click")({ target: botoes[1] });
  assert.ok(botoes.every((b) => b.getAttribute("disabled") === ""));
  await ouvintes.get("click")({ target: botoes[2] });
  assert.deepEqual(chamadas, [["ah-001", "revisao_pdca"]]);
  liberar({});
  await primeiro;
  assert.equal(estado.textContent, "Decisão registrada: revisão PDCA");
  assert.equal(itemEl.getAttribute("data-status"), "decidido");
  assert.deepEqual(removidos, [grupo]);
  assert.equal(estado.focado, true, "sucesso: o foco vai para a região de status");
  assert.equal(estado.getAttribute("tabindex"), "-1");
  assert.throws(() => ligarAnaliseHumana(raiz, {}), TypeError);
});
test("no erro, os botões voltam e o aviso aparece", async () => {
  const botoes = [elemento({ "data-decisao": "sem_acao" })];
  const estado = elemento({}, { textContent: "" });
  const itemEl = elemento({ "data-item": "ah-009" }, { querySelectorAll: () => botoes, querySelector: () => estado });
  botoes[0].closest = (s) => (s === "[data-decisao]" ? botoes[0] : itemEl);
  const ouvintes = new Map();
  ligarAnaliseHumana({ contains: () => true, addEventListener: (t, f) => ouvintes.set(t, f), removeEventListener() {} }, { aoDecidir: () => Promise.reject(new Error("x")) });
  await ouvintes.get("click")({ target: botoes[0] });
  assert.equal(botoes[0].getAttribute("disabled"), null);
  assert.equal(botoes[0].focado, true, "erro: o foco volta ao botão acionado");
  assert.ok(estado.textContent.startsWith("Não foi possível registrar a decisão."));
  assert.equal(itemEl.getAttribute("data-status"), null);
});

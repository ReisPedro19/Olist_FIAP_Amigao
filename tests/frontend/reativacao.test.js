// Testes de exemplo da tarefa 20.5 (Req 43.1 a 43.10, 19.10; FE Req 14, 24.2, 24.7, 25.1, 25.6; R-16, R-17;
// OpenAPI 1.11.0): API simulada da Reativação (fila, resumo e mensagem), S6 simulado contra a fixture do
// back-end, microcopy e montagem da tela. O comportamento no navegador e o axe estão em
// axe/reativacao-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { blocoDeChecks } from "../../Prototipo/components/acoes.js";
import { CHECKS_S6, LIMITE_MAXIMO_FILA, MOTIVOS_AGENDAMENTO, MOTIVOS_EXCLUSAO, criarApiSimulada, revisarMensagemReativacao, revisarTexto } from "../../Prototipo/api-simulada.js";
import { SINAIS } from "../../Prototipo/i18n/pt-BR.js";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { cardMensagem } from "../../Prototipo/views/_cards.js";
import { TEXTOS } from "../../Prototipo/views/_textos.js";
import { detalheDoCliente, linhaDoCliente, nomeDaCategoria, paginacaoDaFila, secaoResumo } from "../../Prototipo/views/reativacao.js";

const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const S6 = JSON.parse(readFileSync(new URL("./s6.referencia.json", import.meta.url), "utf8"));
const SELLER = "seller_001";
const NAO_ASSINANTE = "seller_002";
const CARD = "card-reativacao-0001";
const ATOR = { usuario_id: `seller:${SELLER}`, papel: "seller" };
const T = TEXTOS.reativacao;
const NOMES = new Map(DADOS.categorias.map((c) => [c.valor, c.rotulo]));
const novaApi = (dados = DADOS, opcoes = {}) => criarApiSimulada({ dados: structuredClone(dados), ...opcoes });
const pseudo = (n) => `cp1_${n.toString(16).padStart(32, "0")}`;
let seq = 0;
const pedido = (card, tipo, payload = { texto_editado: null, preco: null }) => ({ id_acao: `a-${++seq}`, tipo, card_id: card.card_id, versao_card: card.versao_card, payload, ator: ATOR });
const rejeita = (promessa, status, codigo) => assert.rejects(promessa, (e) => e.status === status && e.codigo === codigo);
const html = (no) => paraHtml(Array.isArray(no) ? { tag: "div", attrs: {}, filhos: no.filter(Boolean) } : no);
const cardDe = (id = CARD) => structuredClone(DADOS.cards.find((c) => c.card_id === id));
/** Chaves de `ItemFilaReativacao` (OpenAPI 1.11.0): as obrigatórias e as permitidas (`additionalProperties: false`). */
const ITEM_OBRIGATORIAS = ["cliente_pseudo", "card_id", "estado", "abertura_janela", "motivo_exclusao", "origem_exclusao"];
const ITEM_PERMITIDAS = new Set([...ITEM_OBRIGATORIAS, "cluster_rfm", "categoria_principal", "score_propensao", "janela", "motivo_agendamento"]);
const FILA_CHAVES = ["assinante", "data_referencia", "itens", "proximo_cursor", "seller_id", "status", "total"];
const RESUMO_CHAVES = ["assinante", "controle", "data_referencia", "elegiveis", "excluidos", "por_agendamento", "por_estado_mensagem", "por_motivo_exclusao", "seller_id"];
/** Exemplo com mais clientes, para a paginação e os motivos (o arquivo real tem 3). */
function dadosComFila(linhas, extra = {}) {
  const d = structuredClone(DADOS);
  d.reativacao_fila = linhas;
  return Object.assign(d, extra);
}
const elegivel = (n, o = {}) => ({ cliente_pseudo: pseudo(n), seller_id: SELLER, cluster_rfm: "recente_alto_valor", categoria_principal: "relogios_presentes", score_propensao: 0.004, janela: { inicio_dias: 4, fim_dias: 120 }, janela_abre_em: "2018-09-01", elegivel: true, contato: { opt_in: true, bloqueio: null }, card_id: null, ...o });
const excluido = (n, bloqueio, o = {}) => ({ ...elegivel(n), elegivel: false, contato: { opt_in: false, bloqueio }, ...o });

// ---- API simulada: contrato 1.11.0 ----
test("fila de elegíveis no contrato 1.11.0: total, cursor, card_id, estado, abertura e motivos nulos (Req 43.1, 43.9)", async () => {
  const fila = await novaApi().listarFilaReativacao({ sellerId: SELLER });
  assert.deepEqual(Object.keys(fila).sort(), FILA_CHAVES);
  assert.deepEqual([fila.status, fila.assinante, fila.total, fila.proximo_cursor], ["elegivel", true, 1, null]);
  const [i] = fila.itens;
  for (const k of ITEM_OBRIGATORIAS) assert.ok(Object.hasOwn(i, k), k);
  assert.ok(Object.keys(i).every((k) => ITEM_PERMITIDAS.has(k)), Object.keys(i).join(","));
  assert.deepEqual([i.card_id, i.estado, i.abertura_janela, i.motivo_exclusao, i.origem_exclusao, i.motivo_agendamento], [CARD, "sugerida", "2018-08-28", null, null, null]);
});
test("excluídos com motivo do contrato e origem; sem o motivo inventado 'fora_da_janela' (Req 43.2)", async () => {
  const fila = await novaApi().listarFilaReativacao({ sellerId: SELLER, status: "excluido" });
  assert.equal(fila.total, 2);
  for (const i of fila.itens) {
    assert.ok(Object.keys(i).every((k) => ITEM_PERMITIDAS.has(k)));
    assert.deepEqual([i.card_id, i.estado, i.abertura_janela, i.motivo_exclusao, i.origem_exclusao], [null, null, null, "sem_opt_in", "reativacao"]);
  }
  assert.ok(!readFileSync(new URL("../../Prototipo/api-simulada.js", import.meta.url), "utf8").includes("fora_da_janela"));
  assert.ok(!Object.hasOwn(T.motivos_exclusao, "fora_da_janela"));
  assert.throws(() => novaApi(dadosComFila([excluido(1, "fora_da_janela")])), RangeError, "motivo fora do contrato não é inventado");
  assert.throws(() => novaApi(dadosComFila([elegivel(1, { motivo_agendamento: "outro" })])), RangeError);
});
test("origem: reclamação e atendimento vêm do Reviews + Alertas; opt-out cai em sem_opt_in", async () => {
  const api = novaApi(dadosComFila([excluido(1, "reclamacao_em_aberto"), excluido(2, "atendimento_recentemente_aberto"), excluido(3, "opt_out"), excluido(4, null, { motivo_exclusao: "categoria_sem_janela" })]));
  const { itens } = await api.listarFilaReativacao({ sellerId: SELLER, status: "excluido" });
  assert.deepEqual(itens.map((i) => [i.motivo_exclusao, i.origem_exclusao]), [["reclamacao_em_aberto", "reviews_alertas"], ["atendimento_recentemente_aberto", "reviews_alertas"], ["sem_opt_in", "reativacao"], ["categoria_sem_janela", "reativacao"]]);
});
test("limite e cursor: páginas na ordem D-A3, cursor desconhecido e limite fora do intervalo dão 400", async () => {
  const linhas = [elegivel(1, { janela_abre_em: "2018-09-02", score_propensao: 0.1 }), elegivel(2, { janela_abre_em: "2018-09-01", score_propensao: 0.01 }), elegivel(3, { janela_abre_em: "2018-09-02", score_propensao: 0.2 }), elegivel(4, { janela_abre_em: "2018-09-02", score_propensao: 0.2 })];
  const api = novaApi(dadosComFila(linhas));
  const p1 = await api.listarFilaReativacao({ sellerId: SELLER, limite: 2 });
  const p2 = await api.listarFilaReativacao({ sellerId: SELLER, limite: 2, cursor: p1.proximo_cursor });
  assert.deepEqual([...p1.itens, ...p2.itens].map((i) => i.cliente_pseudo), [pseudo(2), pseudo(3), pseudo(4), pseudo(1)], "abertura crescente, score decrescente, pseudônimo crescente");
  assert.deepEqual([p1.total, p2.total, p2.proximo_cursor], [4, 4, null]);
  await rejeita(api.listarFilaReativacao({ sellerId: SELLER, cursor: "nao-e-cursor" }), 400, "REQUISICAO_INVALIDA");
  await rejeita(api.listarFilaReativacao({ sellerId: SELLER, status: "excluido", cursor: p1.proximo_cursor }), 400, "REQUISICAO_INVALIDA");
  for (const limite of [0, LIMITE_MAXIMO_FILA + 1, 1.5]) await rejeita(api.listarFilaReativacao({ sellerId: SELLER, limite }), 400, "REQUISICAO_INVALIDA");
  await rejeita(api.listarFilaReativacao({ sellerId: SELLER, status: "controle" }), 400, "REQUISICAO_INVALIDA");
});
test("resumo 1.11.0: assinante, por_motivo_exclusao, por_agendamento e por_estado_mensagem, só números (R-16)", async () => {
  const api = novaApi(dadosComFila([elegivel(1, { card_id: CARD, cliente_pseudo: cardDe().corpo.cliente_pseudo }), elegivel(2, { motivo_agendamento: "janela_fechada" }), excluido(3, "sem_opt_in")], { reativacao_controle: { [SELLER]: 4 } }));
  const r = await api.obterResumoReativacao({ sellerId: SELLER });
  assert.deepEqual(Object.keys(r).sort(), RESUMO_CHAVES);
  assert.deepEqual([r.assinante, r.elegiveis, r.excluidos, r.controle], [true, 2, 1, 4]);
  assert.deepEqual(Object.keys(r.por_motivo_exclusao), MOTIVOS_EXCLUSAO);
  assert.equal(r.por_motivo_exclusao.sem_opt_in, 1);
  assert.deepEqual(r.por_agendamento, { mensagem_disponivel: 1, janela_fechada: 1, ja_enviado_no_mes: 0 });
  assert.deepEqual(r.por_estado_mensagem, { sem_mensagem: 1, sugerida: 1, aprovada: 0, rejeitada: 0, contato_confirmado: 0, indisponivel: 0 });
  assert.ok(!JSON.stringify(r).includes("cp1_"), "o resumo não lista clientes");
});
test("portão de assinatura (F-D2): não assinante recebe fila vazia, resumo zerado e 404 na mensagem", async () => {
  const api = novaApi();
  const fila = await api.listarFilaReativacao({ sellerId: NAO_ASSINANTE });
  assert.deepEqual([fila.assinante, fila.itens, fila.total, fila.proximo_cursor], [false, [], 0, null]);
  const r = await api.obterResumoReativacao({ sellerId: NAO_ASSINANTE });
  assert.deepEqual([r.assinante, r.elegiveis, r.excluidos, r.controle], [false, 0, 0, 0]);
  assert.ok(Object.values(r.por_motivo_exclusao).every((n) => n === 0) && Object.keys(r.por_motivo_exclusao).length === 6);
  await rejeita(api.obterMensagemReativacao({ sellerId: NAO_ASSINANTE, clientePseudo: cardDe().corpo.cliente_pseudo }), 404, "RECURSO_NAO_ENCONTRADO");
});
test("agente desabilitado: fila, resumo e mensagem respondem 409 AGENTE_DESABILITADO", async () => {
  const api = novaApi();
  api.definirAgenteHabilitado("reativacao", false);
  await rejeita(api.listarFilaReativacao({ sellerId: SELLER }), 409, "AGENTE_DESABILITADO");
  await rejeita(api.obterResumoReativacao({ sellerId: SELLER }), 409, "AGENTE_DESABILITADO");
  await rejeita(api.obterMensagemReativacao({ sellerId: SELLER, clientePseudo: cardDe().corpo.cliente_pseudo }), 409, "AGENTE_DESABILITADO");
});
test("mensagem: o Card do elegível; excluído, desconhecido e sem Card dão o mesmo 404 (R-16, Req 19.16)", async () => {
  const api = novaApi();
  const c = await api.obterMensagemReativacao({ sellerId: SELLER, clientePseudo: cardDe().corpo.cliente_pseudo });
  assert.equal(c.card_id, CARD);
  const excl = (await api.listarFilaReativacao({ sellerId: SELLER, status: "excluido" })).itens[0].cliente_pseudo;
  for (const p of [excl, pseudo(999)]) await rejeita(api.obterMensagemReativacao({ sellerId: SELLER, clientePseudo: p }), 404, "RECURSO_NAO_ENCONTRADO");
});
test("aprovar leva o elegível a ja_enviado_no_mes e o Card continua aberto ao seller (R-17, RAPI-P6)", async () => {
  const api = novaApi();
  const c = await api.obterCard(CARD);
  await api.enviarAcao(pedido(c, "aprovar"));
  const [i] = (await api.listarFilaReativacao({ sellerId: SELLER })).itens;
  assert.deepEqual([i.card_id, i.estado, i.motivo_agendamento], [CARD, "aprovada", "ja_enviado_no_mes"]);
  assert.equal((await api.obterMensagemReativacao({ sellerId: SELLER, clientePseudo: c.corpo.cliente_pseudo })).estado, "aprovada");
  assert.equal((await api.obterResumoReativacao({ sellerId: SELLER })).por_agendamento.ja_enviado_no_mes, 1);
});
test("pedido de opt-out registrado tira o cliente dos elegíveis e o põe nos excluídos (Req 21.4, RAPI-P7)", async () => {
  const api = novaApi();
  const c = await api.obterCard(CARD);
  await api.enviarAcao(pedido(c, "registrar_pedido_opt_out"));
  assert.equal((await api.listarFilaReativacao({ sellerId: SELLER })).total, 0);
  const excl = await api.listarFilaReativacao({ sellerId: SELLER, status: "excluido" });
  assert.deepEqual(excl.itens.find((i) => i.cliente_pseudo === c.corpo.cliente_pseudo)?.motivo_exclusao, "sem_opt_in");
});

// ---- S6 simulado ----
test("S6 simulado igual ao back-end em todos os casos da fixture (Req 19.8, 19.9, 43.10; R-13)", () => {
  assert.ok(S6.casos.length >= 60);
  for (const c of S6.casos) assert.deepEqual(revisarMensagemReativacao(c.texto, S6.ofertas[c.oferta]), c.checks, `${c.oferta}: ${c.texto.slice(0, 80)}`);
  assert.deepEqual(new Set(S6.casos.flatMap((c) => c.checks)), new Set(CHECKS_S6), "a fixture cobre os 10 checks");
});
test("a mensagem do Card de exemplo passa no S6 simulado e no do back-end (exemplo alinhado ao S6)", () => {
  const c = cardDe();
  assert.deepEqual(revisarMensagemReativacao(c.corpo.mensagem.texto, c.corpo.oferta), []);
  assert.equal(c.corpo.oferta.cupom.valor_pct, c.corpo.oferta.cupom.piso, "D-A2: o cupom é o piso da Alçada");
  assert.equal(c.corpo.mensagem.caracteres, [...c.corpo.mensagem.texto].length);
  assert.deepEqual(revisarTexto(c.corpo.mensagem.texto, { tipoDeCard: "reativacao_mensagem", oferta: c.corpo.oferta }), []);
});
test("editar com texto reprovado responde 422 VALIDACAO_TEXTO com os checks do S6 e não muda o Card (Req 43.10)", async () => {
  const api = novaApi();
  const c = await api.obterCard(CARD);
  await assert.rejects(api.enviarAcao(pedido(c, "editar", { texto_editado: "Olá, use o cupom de 60% de desconto.", preco: null })), (e) => e.status === 422 && e.codigo === "VALIDACAO_TEXTO" && e.detalhes.map((d) => d.motivo).join() === "acima_do_teto");
  assert.equal((await api.obterCard(CARD)).versao_card, c.versao_card);
});

// ---- Microcopy (FE Req 14) ----
test("microcopy: os 6 motivos de exclusão do contrato, iguais ao glossário de sinais (FE Req 14.6)", () => {
  assert.deepEqual(Object.keys(T.motivos_exclusao), MOTIVOS_EXCLUSAO);
  assert.deepEqual(Object.keys(SINAIS.exclusao.motivos), MOTIVOS_EXCLUSAO, "sem motivo fora do contrato no glossário de sinais");
  for (const m of MOTIVOS_EXCLUSAO) assert.equal(T.motivos_exclusao[m], SINAIS.exclusao.motivos[m], m);
  assert.deepEqual(Object.keys(T.motivos_agendamento), MOTIVOS_AGENDAMENTO);
  assert.deepEqual(Object.keys(T.selo_agendamento), MOTIVOS_AGENDAMENTO);
  assert.deepEqual(Object.keys(T.checks), CHECKS_S6);
  assert.deepEqual(Object.keys(T.motivos_indisponivel).sort(), ["acima_do_teto", "cupom_zerado", "ja_enviado_no_mes"]);
});
test("microcopy no tom de voz: sem exclamação, sem caixa alta, sem jargão e frases de até 20 palavras (FE Req 14.1, 14.5, 14.8)", () => {
  const textos = [];
  const juntar = (v) => (typeof v === "string" ? textos.push(v) : typeof v === "function" ? textos.push(String(v("01/01/2018"))) : typeof v === "object" ? Object.values(v).forEach(juntar) : null);
  juntar(T);
  for (const t of textos) {
    assert.ok(!t.includes("!"), t);
    assert.ok(!/(?<![\p{L}])[A-ZÁÉÍÓÚÇ]{3,}(?![\p{L}])/u.test(t.replace("RFM", "")), t);
    assert.ok(!/Card|Data_Referencia|cliente_pseudo|Grupo_Controle|score/.test(t), t);
    for (const frase of t.split(/[.?]\s/)) assert.ok(frase.split(/\s+/).length <= 20, frase);
  }
});
test("blocoDeChecks usa o glossário do S6 quando a tela pede (Req 43.10, FE Req 25.6)", () => {
  const h = html(blocoDeChecks({ id: "x", motivos: ["acima_do_teto", "check_novo"], textos: T.checks }));
  assert.ok(h.includes(T.checks.acima_do_teto));
  assert.ok(h.includes("role=\"alert\""));
  assert.ok(!html(blocoDeChecks({ id: "y", motivos: ["acima_do_teto"] })).includes(T.checks.acima_do_teto), "o Reviews continua no glossário do S7");
});

// ---- Montagem da tela ----
test("linha do elegível: cluster, categoria pelo nome da API, chance e data de abertura formatadas (Req 43.1)", () => {
  const l = linhaDoCliente({ cliente_pseudo: pseudo(7), card_id: null, estado: null, abertura_janela: "2018-08-28", cluster_rfm: "antigo_baixo_valor", categoria_principal: "relogios_presentes", score_propensao: 0.1234, motivo_exclusao: null, origem_exclusao: null, motivo_agendamento: null }, { nomes: NOMES });
  assert.equal(l.titulo, "Cliente ····0007");
  assert.equal(l.resumo, "comprou há mais tempo e está na metade que menos gastou · Relógios e presentes · chance de nova compra: 12,34%");
  assert.equal(l.meta, "Janela de contato aberta desde 28/08/2018");
  assert.equal(l.selos.length, 0);
  const fechada = linhaDoCliente({ cliente_pseudo: pseudo(8), abertura_janela: "2018-10-30", motivo_agendamento: "janela_fechada", categoria_principal: "categoria_sem_nome" }, { nomes: NOMES });
  assert.equal(fechada.meta, "Janela de contato abre em 30/10/2018");
  assert.ok(!fechada.resumo.includes("categoria_sem_nome"), "sem nome da API, o identificador não aparece (FE Req 14.9)");
  assert.ok(html(fechada.selos).includes("janela fechada"));
  assert.equal(nomeDaCategoria(NOMES, "relogios_presentes"), "Relógios e presentes");
  assert.equal(nomeDaCategoria(NOMES, null), null);
});
test("linha do excluído: motivo e origem só quando é de outro agente (FE Req 24.2)", () => {
  const l = linhaDoCliente({ cliente_pseudo: pseudo(9), motivo_exclusao: "atendimento_recentemente_aberto", origem_exclusao: "reviews_alertas" }, { nomes: NOMES });
  assert.deepEqual([l.resumo, l.meta], ["tem atendimento recente em aberto", "Origem: Reviews + Alertas"]);
  assert.equal(linhaDoCliente({ cliente_pseudo: pseudo(9), motivo_exclusao: "sem_opt_in", origem_exclusao: "reativacao" }, { nomes: NOMES }).meta, undefined);
});
test("resumo mostra o Grupo_Controle só como quantidade e a paginação segue o total da API (FE Req 24.7, 11.7)", () => {
  const h = html(secaoResumo({ elegiveis: 1234, excluidos: 5, controle: 7 }, "elegivel"));
  assert.ok(h.includes("1.234") && h.includes("7 clientes no grupo de comparação"));
  assert.ok(!h.includes("<li"), "sem lista de clientes de controle");
  assert.ok(h.includes('id="lista-elegivel"') && h.includes('aria-pressed="true"'));
  assert.equal(paginacaoDaFila({ mostrados: 3, total: 3, cursor: null }), null);
  const p = html(paginacaoDaFila({ mostrados: 20, total: 87, cursor: "c" }));
  assert.ok(p.includes("Mostrando 1 a 20 de 87 clientes") && p.includes('id="fila-ver-mais"'));
  assert.ok(!html(paginacaoDaFila({ mostrados: 87, total: 87, cursor: null, erro: { codigo: "ERRO_INTERNO" } })).includes("fila-ver-mais"));
});
test("detalhe: excluído, agendado, carregando, 404, desabilitado, erro e Card (Req 43.3, 43.8; R-16)", () => {
  const base = { checks: new Map(), textoEditado: null, nomes: NOMES };
  assert.ok(html(detalheDoCliente(null, base)).includes("detalhe-vazio"));
  const ex = html(detalheDoCliente({ cliente_pseudo: pseudo(1), motivo_exclusao: "reclamacao_em_aberto", origem_exclusao: "reviews_alertas" }, base));
  assert.ok(ex.includes("tem reclamação em aberto") && ex.includes("Reviews + Alertas"));
  const ag = html(detalheDoCliente({ cliente_pseudo: pseudo(2), card_id: null, abertura_janela: "2018-10-30", motivo_agendamento: "janela_fechada", motivo_exclusao: null }, base));
  assert.ok(ag.includes('data-estado-tela="agendado"') && ag.includes("30/10/2018"));
  const el = { cliente_pseudo: pseudo(3), card_id: null, motivo_exclusao: null, motivo_agendamento: null };
  assert.ok(html(detalheDoCliente(el, { ...base, mensagem: undefined })).includes('data-estado-tela="carregando"'));
  assert.ok(html(detalheDoCliente(el, { ...base, mensagem: false })).includes(T.sem_mensagem));
  assert.ok(html(detalheDoCliente(el, { ...base, mensagem: { desabilitado: true } })).includes('data-estado-tela="desabilitado"'));
  assert.ok(html(detalheDoCliente(el, { ...base, mensagem: { erro: { codigo: "ERRO_INTERNO", correlacao: "c-1" } } })).includes('data-estado-tela="erro"'));
  const c = cardDe();
  assert.ok(html(detalheDoCliente(el, { ...base, mensagem: c, card: c })).includes(`data-card="${CARD}"`));
});
test("Card da mensagem: oferta, contador n de 300, aviso oculto e só para leitura fora de sugerida (Req 43.3, 43.5)", () => {
  const c = cardDe();
  const h = html(cardMensagem(c, { checks: new Map(), textoEditado: null }));
  assert.ok(h.includes("Oferta: cupom de 10% de desconto.") && h.includes(T.nao_enviada));
  assert.ok(h.includes(`${c.corpo.mensagem.caracteres} de 300 caracteres`));
  assert.match(h, new RegExp(`id="excede-${CARD}"[^>]*hidden|hidden[^>]*id="excede-${CARD}"`));
  const aprovada = { ...c, estado: "aprovada", acoes_permitidas: ["confirmar_reativacao", "registrar_pedido_opt_out", "feedback_util", "feedback_nao_util"], corpo: { ...c.corpo, status: "aprovada" } };
  const ha = html(cardMensagem(aprovada, { checks: new Map(), textoEditado: null }));
  assert.ok(!ha.includes("<textarea") && ha.includes("<blockquote") && ha.includes(c.corpo.mensagem.texto.slice(0, 20)));
});
test("oferta indisponível: o motivo aparece e não há ações de aprovação nem campo (Req 43.8)", () => {
  const c = cardDe();
  const ind = { ...c, estado: "indisponivel", acoes_permitidas: ["feedback_util", "feedback_nao_util"], corpo: { ...c.corpo, status: "indisponivel", oferta: { tipo: "indisponivel", categoria_sugerida: null, coocorrencia_n: 0, cupom: null, motivo: "cupom_zerado" } } };
  delete ind.corpo.mensagem;
  const h = html(cardMensagem(ind, { checks: new Map(), textoEditado: null }));
  assert.ok(h.includes(T.motivos_indisponivel.cupom_zerado));
  for (const a of ["aprovar", "editar", "rejeitar"]) assert.ok(!h.includes(`data-acao="${a}"`), a);
  assert.ok(!h.includes("<textarea"));
});
test("texto editado acima de 300: aprovar sai desabilitado e aponta para o aviso (Req 43.4)", () => {
  const h = html(cardMensagem(cardDe(), { checks: new Map(), textoEditado: "a".repeat(301) }));
  assert.match(h, /<button[^>]*data-acao="aprovar"[^>]*>/);
  const botao = h.match(/<button[^>]*data-acao="aprovar"[^>]*>/)[0];
  assert.ok(/\sdisabled/.test(botao) && botao.includes(`aria-describedby="excede-${CARD}"`));
  assert.ok(!/<p[^>]*id="excede-[^"]*"[^>]*hidden/.test(h), "o aviso aparece");
});
test("checks do 422 junto ao campo, com o texto do S6 (Req 43.10, FE Req 25.6)", () => {
  const h = html(cardMensagem(cardDe(), { checks: new Map([[CARD, ["pii", "url_nao_autorizada"]]]), textoEditado: "x" }));
  assert.ok(h.includes(T.checks.pii) && h.includes(T.checks.url_nao_autorizada));
  assert.ok(h.includes('aria-invalid="true"'));
});
test("dado da API não vira marcação na linha, no detalhe nem no Card", () => {
  const ataque = '<img src=x onerror="alert(1)">';
  const c = cardDe();
  c.corpo.mensagem.texto = ataque;
  c.corpo.oferta = { tipo: "cross_sell", categoria_sugerida: "x", coocorrencia_n: 1, cupom: null, motivo: null };
  const h = html(cardMensagem({ ...c, estado: "aprovada", acoes_permitidas: ["confirmar_reativacao"] }, { checks: new Map(), textoEditado: null, nomeCategoria: () => ataque }));
  const l = html(linhaDoCliente({ cliente_pseudo: pseudo(1), motivo_exclusao: ataque, origem_exclusao: ataque }, { nomes: NOMES }).resumo);
  for (const s of [h, l]) assert.ok(!s.includes("<img") && s.includes("&lt;img"));
  assert.ok(!readFileSync(new URL("../../Prototipo/views/reativacao.js", import.meta.url), "utf8").includes("innerHTML"));
});
test("código da API com nome de propriedade do objeto ('toString', 'constructor') aparece como texto (regressão do fast-check)", () => {
  for (const codigo of ["toString", "constructor", "valueOf", "__proto__"]) {
    const ex = linhaDoCliente({ cliente_pseudo: pseudo(1), motivo_exclusao: codigo, origem_exclusao: null }, { nomes: NOMES });
    assert.equal(ex.resumo, codigo);
    const el = linhaDoCliente({ cliente_pseudo: pseudo(2), abertura_janela: "2018-08-28", cluster_rfm: codigo, estado: codigo, motivo_agendamento: codigo, motivo_exclusao: null }, { nomes: NOMES });
    assert.equal(typeof el.resumo, "string");
    assert.ok(html(el.selos).includes(codigo === "__proto__" ? "__proto__" : codigo));
  }
});
test("microcopy revisada pelo designer-ux-a11y: um termo por conceito na Reativação (FE Req 14.3, 14.6; Req 43.2, 43.8)", async () => {
  const { rotuloDaAcao } = await import("../../Prototipo/components/acoes.js");
  // O Card é uma mensagem: os rótulos falam de "mensagem", não de "rascunho".
  assert.deepEqual([rotuloDaAcao("aprovar", "reativacao_mensagem"), rotuloDaAcao("rejeitar", "reativacao_mensagem"), rotuloDaAcao("rejeitar", "review_resposta")], ["aprovar mensagem", "rejeitar mensagem", "rejeitar rascunho"]);
  // Limite mensal com o mesmo termo no selo, no agendamento e na oferta indisponível.
  for (const t of [T.selo_agendamento.ja_enviado_no_mes, T.motivos_agendamento.ja_enviado_no_mes(), T.motivos_indisponivel.ja_enviado_no_mes]) assert.match(t, /limite/);
  // "Excluídos" no resumo, no chip e no vazio.
  assert.deepEqual([T.excluidos, T.lista_excluido, T.vazio_excluidos], ["Clientes excluídos", "Excluídos", "Nenhum cliente excluído agora."]);
  // Cluster com o termo de referência (mediana da base como "metade").
  for (const t of Object.values(T.clusters)) assert.match(t, /metade que (mais|menos) gastou$/);
});

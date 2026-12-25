// Testes da tarefa fe 4.12 (Req FE 12.6, 12.10, 25.4, 25.7; gate 6.6, A-02): "desfazer" na notificação
// das ações reversíveis do Amigão. A reversão segue `POST /v1/acoes/{id_acao_revertida}/reversao`
// (principal 13.7) na API simulada.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ACOES_REVERSIVEIS, JANELA_REVERSAO_MS, criarApiSimulada } from "../../Prototipo/api-simulada.js";
import { criarControladorDeAcoes } from "../../Prototipo/components/acoes.js";
import { DURACAO_COM_ACAO_MS } from "../../Prototipo/components/notificacao.js";
import { ACAO_CONCLUIDA, CONTROLES, ERROS, NOTIFICACAO } from "../../Prototipo/i18n/pt-BR.js";
import { criarEstado } from "../../Prototipo/state.js";

const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const ID_COM_ALVO = "card-amigao-0001";
const ATOR = { usuario_id: "seller:seller_001", papel: "seller" };
const INICIO = `${DADOS.meta.data_referencia}T12:00:00+00:00`;

/** API simulada com relógio que o teste avança. */
function apiComRelogio() {
  let ms = Date.parse(INICIO);
  const api = criarApiSimulada({ dados: structuredClone(DADOS), relogio: () => new Date(ms).toISOString() });
  return { api, avancar: (d) => (ms += d) };
}
const aplicar = async (api, id = "a-1") => {
  const card = await api.obterCard(ID_COM_ALVO);
  return { antes: card, resposta: await api.enviarAcao({ id_acao: id, tipo: "aplicar_preco_sugerido", card_id: ID_COM_ALVO, versao_card: card.versao_card, payload: { texto_editado: null, preco: null }, ator: ATOR }) };
};
const motivoDe = async (p) => {
  try {
    await p;
  } catch (e) {
    return { codigo: e.codigo, status: e.status, motivo: e.detalhes?.[0]?.motivo };
  }
  assert.fail("era esperado erro");
};

// ---- API simulada (contrato da reversão) ----

test("ação reversível do Amigão traz a oferta `reversao.reversivel_ate` = instante + janela (Req 46.15)", async () => {
  const { api } = apiComRelogio();
  const { resposta } = await aplicar(api);
  assert.ok(resposta.reversao, "oferta de desfazer ausente");
  assert.equal(Date.parse(resposta.reversao.reversivel_ate) - Date.parse(INICIO), JANELA_REVERSAO_MS);
  // `ignorar` do Mercado também é reversível (principal 18.15, `ACOES_REVERSIVEIS_DO_MERCADO`; tarefa 18.9).
  assert.deepEqual(ACOES_REVERSIVEIS, ["aplicar_preco_sugerido", "ajustar_preco", "ignorar_recomendacao", "ignorar"]);
});

test("feedback não é reversível: sem oferta de desfazer", async () => {
  const { api } = apiComRelogio();
  const card = await api.obterCard(ID_COM_ALVO);
  const r = await api.enviarAcao({ id_acao: "f-1", tipo: "feedback_util", card_id: ID_COM_ALVO, versao_card: card.versao_card, payload: { texto_editado: null, preco: null }, ator: ATOR });
  assert.equal(r.reversao, undefined);
  assert.deepEqual(await motivoDe(api.reverterAcao("f-1", { id_acao: "r-1", versao_card: card.versao_card, ator: ATOR })), { codigo: "ACAO_NAO_PERMITIDA", status: 422, motivo: "acao_nao_reversivel" });
});

test("reversão devolve o Card anterior com versão nova e as ações de volta (Req 12.10, 25.7)", async () => {
  const { api } = apiComRelogio();
  const { antes, resposta } = await aplicar(api);
  const r = await api.reverterAcao("a-1", { id_acao: "r-1", versao_card: resposta.card.versao_card, ator: ATOR });
  assert.equal(r.aceita, true);
  assert.equal(r.id_acao, "r-1");
  assert.equal(r.id_acao_revertida, "a-1");
  assert.equal(r.card.versao_card, resposta.card.versao_card + 1);
  assert.equal(r.card.estado, "analisado");
  assert.deepEqual(r.card.acoes_permitidas, antes.acoes_permitidas);
  assert.deepEqual(r.card.corpo.decisao, antes.corpo.decisao);
  const log = await api.consultarLog({ sellerId: "seller_001", tipoEvento: "reversao_registrada" });
  assert.equal(log.itens.length, 1);
  assert.equal(log.itens[0].acao, "aplicar_preco_sugerido");
});

test("mesmo id_acao reenviado devolve o mesmo resultado; id_acao reutilizado em outra ação é recusado", async () => {
  const { api } = apiComRelogio();
  const { resposta } = await aplicar(api);
  const pedido = { id_acao: "r-1", versao_card: resposta.card.versao_card, ator: ATOR };
  const r1 = await api.reverterAcao("a-1", pedido);
  const r2 = await api.reverterAcao("a-1", pedido);
  assert.deepEqual(r2, r1);
  const log = await api.consultarLog({ sellerId: "seller_001", tipoEvento: "reversao_registrada" });
  assert.equal(log.itens.length, 1, "reenvio não gera nova entrada no log");
  assert.equal((await motivoDe(api.reverterAcao("outra", pedido))).motivo, "id_acao_reutilizado");
});

test("segunda reversão com id novo é recusada com `acao_ja_revertida`", async () => {
  const { api } = apiComRelogio();
  const { resposta } = await aplicar(api);
  const r1 = await api.reverterAcao("a-1", { id_acao: "r-1", versao_card: resposta.card.versao_card, ator: ATOR });
  assert.equal((await motivoDe(api.reverterAcao("a-1", { id_acao: "r-2", versao_card: r1.card.versao_card, ator: ATOR }))).motivo, "acao_ja_revertida");
});

test("janela vencida no relógio injetado: 422 `janela_vencida` e o Card não muda", async () => {
  const { api, avancar } = apiComRelogio();
  const { resposta } = await aplicar(api);
  avancar(JANELA_REVERSAO_MS + 1);
  assert.deepEqual(await motivoDe(api.reverterAcao("a-1", { id_acao: "r-1", versao_card: resposta.card.versao_card, ator: ATOR })), { codigo: "ACAO_NAO_PERMITIDA", status: 422, motivo: "janela_vencida" });
  assert.equal((await api.obterCard(ID_COM_ALVO)).versao_card, resposta.card.versao_card);
});

test("versão antiga dá 409 com o Card atual; Card que mudou depois dá `card_mudou_depois`", async () => {
  const { api } = apiComRelogio();
  const { antes, resposta } = await aplicar(api);
  let e;
  await api.reverterAcao("a-1", { id_acao: "r-1", versao_card: antes.versao_card, ator: ATOR }).catch((x) => (e = x));
  assert.equal(e.codigo, "CONFLITO_VERSAO");
  assert.equal(e.detalhes[0].card_atual.versao_card, resposta.card.versao_card);
  const mudado = api.simularAtualizacaoExterna(ID_COM_ALVO);
  assert.equal((await motivoDe(api.reverterAcao("a-1", { id_acao: "r-2", versao_card: mudado.versao_card, ator: ATOR }))).motivo, "card_mudou_depois");
});

test("reversão sem ator seller, ou de ação inexistente, dá 403", async () => {
  const { api } = apiComRelogio();
  const { resposta } = await aplicar(api);
  assert.equal((await motivoDe(api.reverterAcao("a-1", { id_acao: "r-1", versao_card: resposta.card.versao_card }))).codigo, "ACESSO_NEGADO");
  assert.equal((await motivoDe(api.reverterAcao("nao-existe", { id_acao: "r-2", versao_card: 1, ator: ATOR }))).codigo, "ACESSO_NEGADO");
});

// ---- Controlador de ações: "desfazer" na notificação (Req 12.6, 12.10, 25.4, 25.7) ----

/** API simulada + estado + controlador, com notificações e resultados de reversão capturados. */
function montar({ envolverApi = (a) => a } = {}) {
  const base = apiComRelogio();
  const api = envolverApi(base.api);
  const estado = criarEstado();
  const avisos = [];
  const revertidos = [];
  let seq = 0;
  const controlador = criarControladorDeAcoes({
    api,
    estado,
    confirmar: async () => true,
    notificar: (n) => avisos.push(n),
    ator: () => ATOR,
    gerarId: () => `id-${++seq}`,
    aoReverter: (r) => revertidos.push(r),
  });
  return { ...base, api, estado, controlador, avisos, revertidos };
}
const carregarCard = async (m) => {
  m.estado.aplicarCard(await m.api.obterCard(ID_COM_ALVO));
  return m.estado.card(ID_COM_ALVO);
};

test("ação reversível: a notificação de sucesso traz `aoDesfazer`; feedback não traz (Req 12.6)", async () => {
  const m = montar();
  const card = await carregarCard(m);
  await m.controlador.executar({ card, acao: "aplicar_preco_sugerido" });
  assert.equal(m.avisos.at(-1).texto, ACAO_CONCLUIDA.aplicar_preco_sugerido);
  assert.equal(typeof m.avisos.at(-1).aoDesfazer, "function");
  await m.controlador.executar({ card: m.estado.card(ID_COM_ALVO), acao: "feedback_util" });
  assert.deepEqual(m.avisos.at(-1), { texto: ACAO_CONCLUIDA.feedback_util, tipo: "sucesso" });
});

test("desfazer envia a reversão com id_acao novo e a versão exibida, troca o Card e anuncia (Req 12.10, 25.4, 25.7)", async () => {
  const m = montar({
    envolverApi: (a) => ({ ...a, reverterAcao: (id, p) => (pedidos.push([id, p]), a.reverterAcao(id, p)) }),
  });
  const pedidos = [];
  const antes = await carregarCard(m);
  const { idAcao, card: decidido } = await m.controlador.executar({ card: antes, acao: "aplicar_preco_sugerido" });
  const r = await m.avisos.at(-1).aoDesfazer();
  assert.equal(pedidos.length, 1);
  const [idRevertida, corpo] = pedidos[0];
  assert.equal(idRevertida, idAcao);
  assert.notEqual(corpo.id_acao, idAcao, "a reversão usa um id_acao próprio");
  assert.equal(corpo.versao_card, decidido.versao_card);
  assert.deepEqual(corpo.ator, ATOR);
  assert.equal(r.resultado, "desfeita");
  const atual = m.estado.card(ID_COM_ALVO);
  assert.equal(atual.versao_card, decidido.versao_card + 1);
  assert.equal(atual.estado, "analisado");
  assert.deepEqual(atual.acoes_permitidas, antes.acoes_permitidas);
  assert.deepEqual(m.avisos.at(-1), { texto: NOTIFICACAO.desfeito, tipo: "sucesso" });
  assert.deepEqual(m.revertidos.map((x) => [x.resultado, x.cardId, x.acao]), [["desfeita", ID_COM_ALVO, "aplicar_preco_sugerido"]]);
});

test("falha transitória: aviso de erro com nova tentativa que reenvia o MESMO id_acao (Req 25.4)", async () => {
  const pedidos = [];
  let falhas = 1;
  const m = montar({
    envolverApi: (a) => ({
      ...a,
      reverterAcao: async (id, p) => {
        pedidos.push(p.id_acao);
        if (falhas-- > 0) throw Object.assign(new Error("rede"), { codigo: "SEM_CONEXAO" });
        return a.reverterAcao(id, p);
      },
    }),
  });
  const card = await carregarCard(m);
  await m.controlador.executar({ card, acao: "ajustar_preco", payload: { texto_editado: null, preco: "99.90" } });
  const r1 = await m.avisos.at(-1).aoDesfazer();
  assert.equal(r1.resultado, "tentar_de_novo");
  assert.equal(m.avisos.at(-1).texto, NOTIFICACAO.falha_ao_desfazer);
  assert.equal(m.avisos.at(-1).tipo, "erro");
  const r2 = await m.avisos.at(-1).aoDesfazer();
  assert.equal(r2.resultado, "desfeita");
  assert.equal(pedidos.length, 2);
  assert.equal(pedidos[0], pedidos[1], "a nova tentativa reutiliza o id_acao");
  assert.equal(m.estado.card(ID_COM_ALVO).estado, "analisado");
});

test("janela vencida: mensagem clara em pt-BR e o Card continua decidido", async () => {
  const m = montar();
  const card = await carregarCard(m);
  await m.controlador.executar({ card, acao: "ignorar_recomendacao" });
  const desfazer = m.avisos.at(-1).aoDesfazer;
  m.avancar(JANELA_REVERSAO_MS + 1000);
  const r = await desfazer();
  assert.equal(r.resultado, "recusada");
  assert.equal(r.motivo, "janela_vencida");
  assert.deepEqual(m.avisos.at(-1), { texto: NOTIFICACAO.desfazer_recusado.janela_vencida, tipo: "erro" });
  assert.equal(m.estado.card(ID_COM_ALVO).estado, "decidido");
});

test("segundo desfazer da mesma ação: id_acao novo e mensagem `acao_ja_revertida`", async () => {
  const pedidos = [];
  const m = montar({ envolverApi: (a) => ({ ...a, reverterAcao: (id, p) => (pedidos.push(p.id_acao), a.reverterAcao(id, p)) }) });
  const card = await carregarCard(m);
  await m.controlador.executar({ card, acao: "aplicar_preco_sugerido" });
  const desfazer = m.avisos.at(-1).aoDesfazer;
  await desfazer();
  const r = await desfazer();
  assert.equal(r.motivo, "acao_ja_revertida");
  assert.notEqual(pedidos[0], pedidos[1]);
  assert.equal(m.avisos.at(-1).texto, NOTIFICACAO.desfazer_recusado.acao_ja_revertida);
});

test("Card mudou depois (card.atualizado com versão maior): recusa `card_mudou_depois` e mantém a versão nova (Req 25.7)", async () => {
  const m = montar();
  const card = await carregarCard(m);
  await m.controlador.executar({ card, acao: "aplicar_preco_sugerido" });
  const externo = m.api.simularAtualizacaoExterna(ID_COM_ALVO);
  m.estado.aplicarCard(externo);
  const r = await m.avisos.at(-1).aoDesfazer();
  assert.equal(r.motivo, "card_mudou_depois");
  assert.equal(m.avisos.at(-1).texto, NOTIFICACAO.desfazer_recusado.card_mudou_depois);
  assert.equal(m.estado.card(ID_COM_ALVO).versao_card, externo.versao_card);
});

test("textos de recusa existem para cada motivo do contrato e motivo novo usa a mensagem geral", async () => {
  for (const motivo of ["janela_vencida", "acao_ja_revertida", "card_mudou_depois", "acao_nao_reversivel"]) assert.equal(typeof NOTIFICACAO.desfazer_recusado[motivo], "string", motivo);
  const m = montar({
    envolverApi: (a) => ({ ...a, reverterAcao: async () => Promise.reject(Object.assign(new Error("x"), { status: 422, codigo: "ACAO_NAO_PERMITIDA", detalhes: [{ motivo: "motivo_futuro" }] })) }),
  });
  const card = await carregarCard(m);
  await m.controlador.executar({ card, acao: "aplicar_preco_sugerido" });
  await m.avisos.at(-1).aoDesfazer();
  assert.equal(m.avisos.at(-1).texto, ERROS.ACAO_NAO_PERMITIDA);
});

// O foco no botão da ação desfeita (Req 12.10) depende do DOM e é coberto por tests/frontend/axe/desfazer-navegador.mjs.
test("falha transitória ao desfazer oferece 'tentar de novo' em 15 s; recusa por já revertida é 'info' (WCAG 2.2.1)", async () => {
  assert.equal(DURACAO_COM_ACAO_MS, 15000);
  const m = montar({ envolverApi: (a) => ({ ...a, reverterAcao: async () => Promise.reject(Object.assign(new Error("x"), { status: 503, codigo: "ERRO_INTERNO" })) }) });
  const card = await carregarCard(m);
  await m.controlador.executar({ card, acao: "aplicar_preco_sugerido" });
  await m.avisos.at(-1).aoDesfazer();
  assert.equal(m.avisos.at(-1).rotuloAcao, CONTROLES.tentar_de_novo);
  const r = montar({
    envolverApi: (a) => ({ ...a, reverterAcao: async () => Promise.reject(Object.assign(new Error("x"), { status: 422, codigo: "ACAO_NAO_PERMITIDA", detalhes: [{ motivo: "acao_ja_revertida" }] })) }),
  });
  await r.controlador.executar({ card: await carregarCard(r), acao: "aplicar_preco_sugerido" });
  await r.avisos.at(-1).aoDesfazer();
  assert.equal(r.avisos.at(-1).tipo, "info");
});

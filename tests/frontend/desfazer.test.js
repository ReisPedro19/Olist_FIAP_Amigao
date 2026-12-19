// Testes da tarefa fe 4.12 (Req FE 12.6, 12.10, 25.4, 25.7; gate 6.6, A-02): "desfazer" na notificação
// das ações reversíveis do Amigão. A reversão segue `POST /v1/acoes/{id_acao_revertida}/reversao`
// (principal 13.7) na API simulada.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ACOES_REVERSIVEIS, JANELA_REVERSAO_MS, criarApiSimulada } from "../../Prototipo/api-simulada.js";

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
  assert.deepEqual(ACOES_REVERSIVEIS, ["aplicar_preco_sugerido", "ajustar_preco", "ignorar_recomendacao"]);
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

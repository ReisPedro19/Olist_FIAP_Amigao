// Testes da tarefa 14.2 (Req 40.4, 40.5, 40.6, 40.9, 40.10, 9.9): fluxo "aplicar preço sugerido" com a
// API simulada, que segue o contrato do OpenAPI. O modal e o foco no navegador estão em
// axe/amigao-aplicar-preco-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { criarControladorDeAcoes } from "../../Prototipo/components/acoes.js";
import { opcoesDaConfirmacao } from "../../Prototipo/components/modal.js";
import { criarApiSimulada } from "../../Prototipo/api-simulada.js";
import { ERROS } from "../../Prototipo/i18n/pt-BR.js";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { criarEstado } from "../../Prototipo/state.js";
import { cardAmigao, textoDaConfirmacaoDoPreco } from "../../Prototipo/views/amigao.js";
const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const ID_COM_ALVO = "card-amigao-0001";
const ID_SEM_ALVO = "card-amigao-0002";
const html = (c) => paraHtml(cardAmigao(c));
/** Monta API simulada, estado e controlador. `confirma` decide o que o modal responde. */
function montar({ confirma = true, envolverApi = (a) => a } = {}) {
  const api = envolverApi(criarApiSimulada({ dados: structuredClone(DADOS) }));
  const estado = criarEstado();
  const modais = [];
  const avisos = [];
  let seq = 0;
  const controlador = criarControladorDeAcoes({
    api,
    estado,
    confirmar: async (o) => (modais.push(o), confirma),
    notificar: (n) => avisos.push(n),
    ator: () => ({ usuario_id: "seller:seller_001", papel: "seller" }),
    gerarId: () => `id-${++seq}`,
    textoDaConfirmacao: textoDaConfirmacaoDoPreco,
  });
  return { api, estado, controlador, modais, avisos };
}
const carregar = async (m, id) => {
  const card = await m.api.obterCard(id);
  m.estado.aplicarCard(card);
  return m.estado.card(id);
};
test("aplicar pede confirmação com o preço sugerido formatado do Card (Req 40.4)", async () => {
  const m = montar();
  const card = await carregar(m, ID_COM_ALVO);
  const r = await m.controlador.executar({ card, acao: "aplicar_preco_sugerido" });
  assert.equal(m.modais.length, 1);
  assert.equal(m.modais[0].titulo, "Aplicar o preço sugerido?");
  assert.ok(m.modais[0].texto.includes("R$ 110,65"), m.modais[0].texto);
  assert.equal(m.modais[0].texto, "O campo de preço será preenchido com R$ 110,65. Você pode editar depois.", "não promete mudança no cadastro");
  assert.equal(m.modais[0].rotuloConfirmar, "aplicar preço sugerido");
  assert.equal(r.resultado, "concluida");
});
test("confirmar aplica o Preco_Alvo, sobe a versão e o Card vira decidido (Req 40.5, 9.9)", async () => {
  const m = montar();
  const card = await carregar(m, ID_COM_ALVO);
  const r = await m.controlador.executar({ card, acao: "aplicar_preco_sugerido" });
  const novo = m.estado.card(ID_COM_ALVO);
  assert.equal(novo.versao_card, card.versao_card + 1);
  assert.equal(novo.estado, "decidido");
  assert.equal(novo.corpo.decisao.preco_final, card.corpo.preco_alvo);
  assert.equal(r.card.versao_card, novo.versao_card);
  // O campo de preço mostra o valor aplicado, ainda editável (Req 40.9).
  const h = html(novo);
  assert.ok(h.includes('value="110,65"'), "campo preenchido");
  assert.ok(h.includes(">Preço aplicado</label>") && h.includes("Você pode editar este valor."), "rótulo curto e a frase na dica do campo");
  const entrada = h.match(/<input[^>]*id="preco-card-amigao-0001"[^>]*>/)[0];
  assert.ok(!/disabled|readonly/.test(entrada), entrada);
});
test("cancelar não chama a API, não muda o Card nem a versão (Req 40.6, ADR-005)", async () => {
  let chamadas = 0;
  const m = montar({
    confirma: false,
    envolverApi: (a) => ({ ...a, obterCard: a.obterCard, enviarAcao: (p) => (chamadas++, a.enviarAcao(p)) }),
  });
  const card = await carregar(m, ID_COM_ALVO);
  const antes = structuredClone(card);
  const r = await m.controlador.executar({ card, acao: "aplicar_preco_sugerido" });
  assert.equal(r.resultado, "cancelada");
  assert.equal(chamadas, 0);
  assert.deepEqual(m.estado.card(ID_COM_ALVO), antes);
  assert.equal(m.avisos.length, 0);
});
test("Property 62 (contraparte do front-end): abrir e cancelar a confirmação, com qualquer preço digitado, não chama a API nem muda o Card", async () => {
  // Feature: olist-ai-agents-marketplace, Property 62: Aplicar preço sugerido
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 5 }), fc.string({ maxLength: 12 }), async (vezes, digitado) => {
      void digitado; // o campo de preço é lido só por `ajustar_preco`; editar não envia nada
      let chamadas = 0;
      const m = montar({ confirma: false, envolverApi: (a) => ({ ...a, enviarAcao: (p) => (chamadas++, a.enviarAcao(p)) }) });
      const card = await carregar(m, ID_COM_ALVO);
      const antes = structuredClone(card);
      for (let i = 0; i < vezes; i++) assert.equal((await m.controlador.executar({ card, acao: "aplicar_preco_sugerido" })).resultado, "cancelada");
      assert.equal(chamadas, 0);
      assert.deepEqual(m.estado.card(ID_COM_ALVO), antes);
    }),
    { numRuns: 100 },
  );
});
test("com Preco_Alvo nulo a ação aparece desabilitada, com o motivo escrito, e não é botão de ação (Req 40.10)", async () => {
  const m = montar();
  const card = await carregar(m, ID_SEM_ALVO);
  assert.ok(!card.acoes_permitidas.includes("aplicar_preco_sugerido"));
  const h = html(card);
  const botao = h.match(/<button[^>]*aria-describedby="motivo-aplicar-card-amigao-0002"[^>]*>/)?.[0];
  assert.ok(botao && /disabled/.test(botao), "botão desabilitado ligado ao motivo");
  assert.ok(!botao.includes("data-acao="), "fora do conjunto de ações");
  assert.ok(h.includes('id="motivo-aplicar-card-amigao-0002"') && h.includes("Indisponível: Não há vendas comparáveis suficientes para sugerir um preço"), "motivo visível em texto");
  assert.equal(h.match(/data-acao="aplicar_preco_sugerido"/g), null);
  // Se o servidor insistir, o controlador também recusa.
  const r = await m.controlador.executar({ card, acao: "aplicar_preco_sugerido" });
  assert.equal(r.resultado, "nao_permitida");
  assert.equal(m.modais.length, 0);
});
test("com Preco_Alvo a ação não aparece desabilitada (Req 40.10)", async () => {
  const card = await carregar(montar(), ID_COM_ALVO);
  const h = html(card);
  assert.ok(!h.includes("motivo-aplicar-") && h.includes('data-acao="aplicar_preco_sugerido"'));
});
test("o seller ajusta o preço e a ação ajustar_preco leva o valor digitado (Req 40.9)", async () => {
  const m = montar();
  const card = await carregar(m, ID_COM_ALVO);
  const r = await m.controlador.executar({ card, acao: "ajustar_preco", payload: { texto_editado: null, preco: "99.90" } });
  assert.equal(r.resultado, "concluida");
  assert.equal(m.modais.length, 0, "ajustar não pede confirmação");
  const novo = m.estado.card(ID_COM_ALVO);
  assert.equal(novo.corpo.decisao.acao, "ajustar_preco");
  assert.equal(novo.corpo.decisao.preco_final, "99.90");
  assert.ok(html(novo).includes('value="99,90"'));
});
test("conflito de versão: mostra o Card atual e a mensagem clara (Req 25.5)", async () => {
  const m = montar();
  const card = await carregar(m, ID_COM_ALVO);
  // Outro lugar muda o Card antes do clique.
  m.api.simularAtualizacaoExterna(ID_COM_ALVO);
  const r = await m.controlador.executar({ card, acao: "aplicar_preco_sugerido" });
  assert.equal(r.resultado, "conflito");
  assert.equal(r.card.versao_card, card.versao_card + 1);
  assert.equal(m.estado.card(ID_COM_ALVO).versao_card, card.versao_card + 1);
  assert.deepEqual(m.avisos.at(-1), { texto: ERROS.CONFLITO_VERSAO, tipo: "info" });
});
test("erro de rede ou 500 mantém o Card, avisa e a nova tentativa reusa o mesmo id_acao (Req 25.4)", async () => {
  for (const falha of [{ codigo: "SEM_CONEXAO" }, { status: 500, codigo: "ERRO_INTERNO" }]) {
    let falhou = false;
    const enviados = [];
    const m = montar({
      envolverApi: (a) => ({
        ...a,
        enviarAcao: async (p) => {
          enviados.push(p);
          if (!falhou) {
            falhou = true;
            throw Object.assign(new Error("falha"), falha);
          }
          return a.enviarAcao(p);
        },
      }),
    });
    const card = await carregar(m, ID_COM_ALVO);
    const r1 = await m.controlador.executar({ card, acao: "aplicar_preco_sugerido" });
    assert.equal(r1.resultado, "tentar_de_novo");
    assert.equal(m.estado.card(ID_COM_ALVO).versao_card, card.versao_card, "Card mantido");
    assert.equal(m.avisos.at(-1).tipo, "erro");
    const r2 = await m.controlador.executar({ card: m.estado.card(ID_COM_ALVO), acao: "aplicar_preco_sugerido" });
    assert.equal(r2.resultado, "concluida");
    assert.equal(enviados.length, 2);
    assert.equal(enviados[0].id_acao, enviados[1].id_acao, "mesmo id_acao");
    assert.equal(enviados[1].versao_card, card.versao_card);
    assert.equal(m.estado.card(ID_COM_ALVO).versao_card, card.versao_card + 1, "aplicado uma vez só");
  }
});
test("a ação seguinte, depois de uma resposta definitiva, usa outro id_acao", async () => {
  const enviados = [];
  const m = montar({ envolverApi: (a) => ({ ...a, enviarAcao: (p) => (enviados.push(p.id_acao), a.enviarAcao(p)) }) });
  const card = await carregar(m, ID_COM_ALVO);
  await m.controlador.executar({ card, acao: "aplicar_preco_sugerido" });
  const c2 = await carregar(m, ID_COM_ALVO);
  const r = await m.controlador.executar({ card: c2, acao: "feedback_util" });
  assert.equal(r.resultado, "concluida");
  assert.equal(new Set(enviados).size, enviados.length);
});
test("o texto do modal só muda para o aplicar preço sugerido com Preco_Alvo", () => {
  const c = DADOS.cards.find((x) => x.card_id === ID_COM_ALVO);
  assert.ok(textoDaConfirmacaoDoPreco({ card: c, acao: "aplicar_preco_sugerido" }).includes("R$ 110,65"));
  assert.equal(textoDaConfirmacaoDoPreco({ card: c, acao: "escalar" }), undefined);
  assert.equal(textoDaConfirmacaoDoPreco({ card: DADOS.cards.find((x) => x.card_id === ID_SEM_ALVO), acao: "aplicar_preco_sugerido" }), undefined);
  assert.equal(opcoesDaConfirmacao("aplicar_preco_sugerido").titulo, "Aplicar o preço sugerido?");
});

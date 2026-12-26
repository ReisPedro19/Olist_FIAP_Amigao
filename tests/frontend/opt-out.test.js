// Tarefas fe 4.10 e fe 4.11 (FE Req 25.8, 12.4; principal 16.5, Req 21.4, 21.9): ação "registrar pedido de opt-out do
// cliente" com confirmação. API simulada e controlador reais. O modal e o foco no navegador estão em
// axe/opt-out-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { acoesDoCard, criarControladorDeAcoes, VARIANTE_DA_ACAO } from "../../Prototipo/components/acoes.js";
import { opcoesDaConfirmacao, requerConfirmacao } from "../../Prototipo/components/modal.js";
import { criarApiSimulada } from "../../Prototipo/api-simulada.js";
import { ACAO_CONCLUIDA, ACOES } from "../../Prototipo/i18n/pt-BR.js";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { criarEstado } from "../../Prototipo/state.js";
import { cardCaso, cardMensagem } from "../../Prototipo/views/_cards.js";
const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const ACAO = "registrar_pedido_opt_out";
const embrulhar = (nos) => ({ tag: "div", attrs: {}, filhos: nos.filter(Boolean) });
/** Monta API simulada (opcionalmente com falhas de rede programadas), estado e controlador. */
function montar({ confirma = true, falhasDeRede = 0 } = {}) {
  const simulada = criarApiSimulada({ dados: structuredClone(DADOS) });
  const pedidos = [];
  let falhas = falhasDeRede;
  const api = {
    obterCard: (id) => simulada.obterCard(id),
    async enviarAcao(pedido) {
      pedidos.push(pedido);
      if (falhas-- > 0) throw Object.assign(new Error("rede"), { status: 0, codigo: "SEM_CONEXAO", detalhes: [] });
      return simulada.enviarAcao(pedido);
    },
  };
  const estado = criarEstado();
  const modais = [];
  const avisos = [];
  const controlador = criarControladorDeAcoes({
    api,
    estado,
    confirmar: async (o) => (modais.push(o), confirma),
    notificar: (n) => avisos.push(n),
    ator: () => ({ usuario_id: "seller:seller_001", papel: "seller" }),
    gerarId: (() => {
      let n = 0;
      return () => `id-${++n}`;
    })(),
  });
  const carregar = async (id) => {
    estado.aplicarCard(await simulada.obterCard(id));
    return estado.card(id);
  };
  return { simulada, estado, controlador, pedidos, modais, avisos, carregar };
}
test("o botão aparece só com a ação em acoes_permitidas, como secundário e com rótulo curto com verbo (Req 7.4, 25.1)", async () => {
  const m = montar();
  const caso = await m.carregar("card-review-0001");
  const html = paraHtml(embrulhar(acoesDoCard(caso)));
  assert.match(html, /data-acao="registrar_pedido_opt_out"/);
  assert.equal(VARIANTE_DA_ACAO[ACAO], "secundario");
  assert.ok(ACOES[ACAO].rotulo.split(/\s+/).length <= 4 && !ACOES[ACAO].rotulo.includes("!"), ACOES[ACAO].rotulo);
  const sem = { ...caso, acoes_permitidas: caso.acoes_permitidas.filter((a) => a !== ACAO) };
  assert.doesNotMatch(paraHtml(embrulhar(acoesDoCard(sem))), /registrar_pedido_opt_out/);
});
test("a confirmação explica que a Plataforma deixa de sugerir contato e não é destrutiva nem pública como opt_out", () => {
  assert.ok(requerConfirmacao(ACAO));
  assert.equal(requerConfirmacao("opt_out"), false, "`opt_out` não é ação pública");
  const o = opcoesDaConfirmacao(ACAO, { tipoDeCard: "review_caso" });
  assert.match(o.texto, /deixará de sugerir contato/);
  assert.ok(o.titulo.endsWith("?") && !`${o.titulo}${o.texto}`.includes("!"));
  assert.equal(o.rotuloConfirmar, ACOES[ACAO].rotulo);
});
test("confirmar envia id_acao, versao_card e payload vazio; o Card de review passa a ter contato bloqueado e versão + 1", async () => {
  const m = montar();
  const caso = await m.carregar("card-review-0001");
  const r = await m.controlador.executar({ card: caso, acao: ACAO });
  assert.equal(m.modais.length, 1);
  assert.equal(r.resultado, "concluida");
  assert.deepEqual(m.pedidos.map((p) => [p.id_acao, p.tipo, p.versao_card, p.payload]), [["id-1", ACAO, caso.versao_card, { texto_editado: null, preco: null }]]);
  const novo = m.estado.card("card-review-0001");
  assert.equal(novo.versao_card, caso.versao_card + 1);
  assert.equal(novo.estado, caso.estado, "o caso segue no mesmo estado, como no back-end");
  assert.deepEqual(novo.corpo.contato, { opt_in: false, bloqueio: "opt_out" });
  assert.ok(!novo.acoes_permitidas.includes(ACAO) && !novo.acoes_permitidas.includes("aprovar"));
  assert.equal(m.avisos.at(-1).texto, ACAO_CONCLUIDA[ACAO]);
  assert.equal(m.avisos.at(-1).aoDesfazer, undefined, "opt-out não oferece desfazer");
});
test("na Reativação a mensagem vai para rejeitada, como a máquina de estados do back-end", async () => {
  for (const [id, status] of [["card-reativacao-0001", "sugerida"]]) {
    const m = montar();
    const c = await m.carregar(id);
    assert.equal(c.estado, status);
    await m.controlador.executar({ card: c, acao: ACAO });
    const novo = m.estado.card(id);
    assert.equal(novo.estado, "rejeitada");
    assert.equal(novo.corpo.status, "rejeitada");
    assert.equal(novo.versao_card, c.versao_card + 1);
    assert.deepEqual(novo.acoes_permitidas, ["feedback_util", "feedback_nao_util"]);
  }
  const m = montar();
  let c = await m.carregar("card-reativacao-0001");
  await m.controlador.executar({ card: c, acao: "aprovar" });
  c = m.estado.card("card-reativacao-0001");
  assert.equal(c.estado, "aprovada");
  await m.controlador.executar({ card: c, acao: ACAO });
  assert.equal(m.estado.card("card-reativacao-0001").estado, "rejeitada", "também a partir de aprovada");
});
test("cancelar o modal não envia nada nem muda o Card", async () => {
  const m = montar({ confirma: false });
  const caso = await m.carregar("card-review-0001");
  const r = await m.controlador.executar({ card: caso, acao: ACAO });
  assert.equal(r.resultado, "cancelada");
  assert.equal(m.pedidos.length, 0);
  assert.equal(m.estado.card("card-review-0001").versao_card, caso.versao_card);
});
test("falha de rede: a nova tentativa reutiliza o id_acao; depois de concluída, uma nova intenção usa outro (Req 25.4)", async () => {
  const m = montar({ falhasDeRede: 1 });
  const caso = await m.carregar("card-review-0001");
  const primeira = await m.controlador.executar({ card: caso, acao: ACAO });
  assert.equal(primeira.resultado, "tentar_de_novo");
  const segunda = await m.controlador.executar({ card: caso, acao: ACAO });
  assert.equal(segunda.resultado, "concluida");
  assert.deepEqual(m.pedidos.map((p) => p.id_acao), ["id-1", "id-1"]);
  // Outro Card, outra intenção: id novo.
  const outro = await m.carregar("card-reativacao-0001");
  await m.controlador.executar({ card: outro, acao: ACAO });
  assert.equal(m.pedidos.at(-1).id_acao, "id-2");
});
test("a API simulada recusa a ação quando o contato já está bloqueado e repete a resposta para o mesmo id_acao (R-15)", async () => {
  const m = montar();
  const caso = await m.carregar("card-review-0001");
  const pedido = { id_acao: "id-fixo", tipo: ACAO, card_id: caso.card_id, versao_card: caso.versao_card, payload: { texto_editado: null, preco: null }, ator: { usuario_id: "seller:seller_001", papel: "seller" } };
  const a = await m.simulada.enviarAcao(pedido);
  const b = await m.simulada.enviarAcao(pedido);
  assert.deepEqual(b, a);
  await assert.rejects(m.simulada.enviarAcao({ ...pedido, id_acao: "id-outro", versao_card: a.card.versao_card }), (e) => e.status === 422 && e.codigo === "ACAO_NAO_PERMITIDA");
});

// ---- Tarefa fe 4.11 (FE Req 25.8, 25.4, 12.4): confirmação e `id_acao` do opt-out nas duas telas ----
const CARDS_COM_OPT_OUT = ["card-review-0001", "card-reativacao-0001"];
/** Erros que deixam o resultado desconhecido (rede, tempo esgotado, 5xx): pedem nova tentativa com o mesmo id. */
const erroTransitorioArb = fc.oneof(
  fc.constant({ status: 0, codigo: "SEM_CONEXAO" }),
  fc.constant({ status: 0, codigo: "TEMPO_ESGOTADO" }),
  fc.integer({ min: 500, max: 599 }).map((status) => ({ status, codigo: "ERRO_INTERNO" })),
);
/** Como `montar`, com a lista de falhas que a API devolve antes de passar o pedido à simulada, e o modal programável. */
function montarComFalhas(falhas, respostasDoModal = []) {
  const simulada = criarApiSimulada({ dados: structuredClone(DADOS) });
  const pedidos = [];
  const fila = [...falhas];
  const api = {
    obterCard: (id) => simulada.obterCard(id),
    async enviarAcao(pedido) {
      pedidos.push(structuredClone(pedido));
      const f = fila.shift();
      if (f) throw Object.assign(new Error(f.codigo), { detalhes: [], ...f });
      return simulada.enviarAcao(pedido);
    },
  };
  const estado = criarEstado();
  const modais = [];
  const respostas = [...respostasDoModal];
  let n = 0;
  const controlador = criarControladorDeAcoes({
    api,
    estado,
    confirmar: async (o) => (modais.push(o), respostas.length ? respostas.shift() : true),
    notificar: () => {},
    ator: () => ({ usuario_id: "seller:seller_001", papel: "seller" }),
    gerarId: () => `id-${++n}`,
  });
  const carregar = async (id) => {
    estado.aplicarCard(await simulada.obterCard(id));
    return estado.card(id);
  };
  return { estado, controlador, pedidos, modais, carregar };
}
test("Reviews e Reativação: o modal de confirmação abre antes do envio, com o texto do opt-out e o rótulo da ação (Req 25.8, 12.4)", async () => {
  for (const id of CARDS_COM_OPT_OUT) {
    const m = montarComFalhas([], [false, true]);
    const c = await m.carregar(id);
    assert.equal((await m.controlador.executar({ card: c, acao: ACAO })).resultado, "cancelada", id);
    assert.equal(m.pedidos.length, 0, `${id}: nada vai à API antes de confirmar`);
    assert.equal((await m.controlador.executar({ card: c, acao: ACAO })).resultado, "concluida", id);
    assert.equal(m.modais.length, 2);
    for (const o of m.modais) {
      assert.equal(o.titulo, "Parar de contatar este cliente?");
      assert.equal(o.texto, "A Plataforma deixará de sugerir contato a esse cliente.");
      assert.equal(o.rotuloConfirmar, ACOES[ACAO].rotulo);
      assert.equal(o.destrutivo, false);
    }
    assert.equal(m.pedidos.length, 1);
    assert.equal(m.pedidos[0].tipo, ACAO, "o tipo enviado é `registrar_pedido_opt_out`, nunca `opt_out`");
  }
});
test("telas: o botão de opt-out aparece no Card do caso e no Card da mensagem quando permitido (Req 25.8)", () => {
  const ctx = { checks: new Map(), textoEditado: null };
  for (const [id, desenhar] of [["card-review-0001", cardCaso], ["card-reativacao-0001", cardMensagem]]) {
    const c = DADOS.cards.find((x) => x.card_id === id);
    assert.ok(c.acoes_permitidas.includes(ACAO), id);
    const h = paraHtml(desenhar(c, ctx));
    assert.equal((h.match(/data-acao="registrar_pedido_opt_out"/g) ?? []).length, 1, id);
    const tag = h.match(new RegExp(`<button[^>]*data-acao="${ACAO}"[^>]*>`))[0];
    assert.match(tag, /class="[^"]*\bbotao--secundario\b/, `${id}: botão secundário (Req 25.8)`);
    assert.ok(!/data-acao="opt_out"/.test(h), `${id}: \`opt_out\` não é ação do Card`);
  }
});
test("qualquer sequência de falhas transitórias reenvia o mesmo id_acao até concluir; a próxima intenção usa outro (Req 25.4, 25.8, 100+ execuções)", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...CARDS_COM_OPT_OUT), fc.array(erroTransitorioArb, { maxLength: 5 }), async (id, falhas) => {
      const m = montarComFalhas(falhas);
      const c = await m.carregar(id);
      const resultados = [];
      for (let i = 0; i <= falhas.length; i++) resultados.push((await m.controlador.executar({ card: c, acao: ACAO })).resultado);
      assert.deepEqual(resultados, [...falhas.map(() => "tentar_de_novo"), "concluida"]);
      assert.equal(m.modais.length, falhas.length + 1, "cada tentativa passa pela confirmação");
      assert.equal(m.pedidos.length, falhas.length + 1);
      assert.deepEqual(new Set(m.pedidos.map((p) => p.id_acao)), new Set(["id-1"]), "mesmo id_acao em todas as tentativas");
      for (const p of m.pedidos) assert.deepEqual([p.tipo, p.card_id, p.versao_card, p.payload], [ACAO, id, c.versao_card, { texto_editado: null, preco: null }]);
      assert.equal(m.estado.card(id).versao_card, c.versao_card + 1, "o efeito acontece uma vez");
      // Nova intenção, no outro Card: id novo.
      const outroId = CARDS_COM_OPT_OUT.find((x) => x !== id);
      await m.controlador.executar({ card: await m.carregar(outroId), acao: ACAO });
      assert.equal(m.pedidos.at(-1).id_acao, "id-2");
    }),
    { numRuns: 100 },
  );
});
test("cancelar a confirmação entre tentativas não descarta o id_acao pendente (Req 25.4, 25.8)", async () => {
  const m = montarComFalhas([{ status: 0, codigo: "SEM_CONEXAO" }], [true, false, true]);
  const c = await m.carregar("card-reativacao-0001");
  assert.equal((await m.controlador.executar({ card: c, acao: ACAO })).resultado, "tentar_de_novo");
  assert.equal((await m.controlador.executar({ card: c, acao: ACAO })).resultado, "cancelada");
  assert.equal((await m.controlador.executar({ card: c, acao: ACAO })).resultado, "concluida");
  assert.deepEqual(m.pedidos.map((p) => p.id_acao), ["id-1", "id-1"], "o servidor pode ter processado a primeira; a nova tentativa repete o id");
});
test("resposta definitiva (409 ou 422) encerra a ação: a nova tentativa é outra intenção, com id_acao novo (Req 25.4, 25.5, 25.8)", async () => {
  for (const definitivo of [
    { status: 409, codigo: "CONFLITO_VERSAO" },
    { status: 422, codigo: "ACAO_NAO_PERMITIDA" },
  ]) {
    const m = montarComFalhas([definitivo]);
    const c = await m.carregar("card-review-0001");
    const r = await m.controlador.executar({ card: c, acao: ACAO });
    assert.notEqual(r.resultado, "tentar_de_novo", definitivo.codigo);
    const atual = m.estado.card("card-review-0001");
    assert.equal((await m.controlador.executar({ card: atual, acao: ACAO })).resultado, "concluida", definitivo.codigo);
    assert.deepEqual(m.pedidos.map((p) => p.id_acao), ["id-1", "id-2"], definitivo.codigo);
  }
});

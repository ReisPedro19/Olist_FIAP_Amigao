// Testes do componente `acoes` (FE Req 25.1 a 25.6, 12.4; tarefa fe 2.9). A Property F8 por geração
// aleatória de Cards está em acoes.property.test.js (tarefa 2.14). O comportamento com DOM está em
// axe/acoes-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { ACAO_CONCLUIDA, ACOES, ERROS } from "../../Prototipo/i18n/pt-BR.js";
import { criarEstado } from "../../Prototipo/state.js";
import {
  ACOES_CONHECIDAS,
  VARIANTE_DA_ACAO,
  acoesDoCard,
  blocoDeChecks,
  chaveDaAcao,
  criarControladorDeAcoes,
  criarRegistroDeIdAcao,
  erroTransitorio,
  rotuloDaAcao,
  separarAcoes,
  textoDoEstado,
} from "../../Prototipo/components/acoes.js";
const cardBase = (extra = {}) => ({
  card_id: "c1",
  versao_card: 3,
  tipo: "review_caso",
  estado: "aberto",
  acoes_permitidas: ["aprovar", "editar", "rejeitar", "escalar", "registrar_pedido_opt_out", "feedback_util", "feedback_nao_util"],
  ...extra,
});
const botoesDe = (card) => [...paraHtml({ tag: "div", attrs: {}, filhos: acoesDoCard(card).filter(Boolean) }).matchAll(/data-acao="([a-z_]+)"/g)].map((m) => m[1]);
test("cada ação conhecida tem rótulo, variante e uma variante válida (Req 7.1, 25.1)", () => {
  assert.deepEqual([...ACOES_CONHECIDAS].sort(), Object.keys(VARIANTE_DA_ACAO).sort());
  for (const a of ACOES_CONHECIDAS) {
    assert.ok(["primario", "secundario", "terciario", "destrutivo"].includes(VARIANTE_DA_ACAO[a]), a);
    assert.ok(ACAO_CONCLUIDA[a], `texto de resultado de ${a}`);
  }
  assert.equal(VARIANTE_DA_ACAO.rejeitar, "destrutivo");
  assert.equal(VARIANTE_DA_ACAO.registrar_pedido_opt_out, "secundario", "Req 25.8");
});
test("renderiza exatamente as ações permitidas, na ordem recebida (Req 25.1)", () => {
  assert.deepEqual(botoesDe(cardBase()), cardBase().acoes_permitidas);
  assert.deepEqual(botoesDe(cardBase({ acoes_permitidas: ["feedback_nao_util", "feedback_util"] })), ["feedback_nao_util", "feedback_util"]);
  assert.deepEqual(botoesDe(cardBase({ acoes_permitidas: ["gerar_rascunho", "escalar", "feedback_util", "feedback_nao_util"] })), ["gerar_rascunho", "escalar", "feedback_util", "feedback_nao_util"]);
});
test("estado terminal mostra só o feedback e o estado em texto (Req 25.2, 25.3)", () => {
  const c = cardBase({ estado: "escalado", acoes_permitidas: ["feedback_util", "feedback_nao_util"] });
  assert.deepEqual(botoesDe(c), ["feedback_util", "feedback_nao_util"]);
  assert.ok(paraHtml(acoesDoCard(c)[0]).includes("Estado: escalado"));
  assert.ok(!paraHtml({ tag: "div", attrs: {}, filhos: acoesDoCard(c).filter(Boolean) }).includes('data-grupo="acao"'));
  assert.equal(textoDoEstado("contato_confirmado"), "contato confirmado");
  assert.equal(textoDoEstado("estado_novo"), "estado novo");
});
test("rótulo muda por tipo de Card: aprovar mensagem na Reativação (Req 7.4)", () => {
  assert.equal(rotuloDaAcao("aprovar", "review_caso"), "aprovar resposta");
  assert.equal(rotuloDaAcao("aprovar", "reativacao_mensagem"), "aprovar mensagem");
  assert.ok(paraHtml({ tag: "div", attrs: {}, filhos: acoesDoCard(cardBase({ tipo: "reativacao_mensagem" })).filter(Boolean) }).includes("aprovar mensagem"));
});
test("ação desconhecida, repetida ou lista inválida é erro de contrato", () => {
  assert.throws(() => separarAcoes(["aprovar", "apagar_tudo"]), RangeError);
  assert.throws(() => separarAcoes(["aprovar", "aprovar"]), RangeError);
  assert.throws(() => separarAcoes("aprovar"), TypeError);
  assert.throws(() => acoesDoCard(cardBase({ acoes_permitidas: ["invalida"] })), RangeError);
});
test("checks reprovados junto ao campo, com os textos do glossário (Req 25.6)", () => {
  const h = paraHtml(blocoDeChecks({ id: "c", motivos: ["vazamento_pii", "vazamento_pii", "tom_agressivo", "check_novo"] }));
  assert.ok(h.includes('role="alert"') && h.includes("O texto traz dado pessoal."));
  assert.equal((h.match(/O texto traz dado pessoal\./g) ?? []).length, 1, "sem repetir");
  assert.ok(h.includes(ERROS.VALIDACAO_TEXTO), "check desconhecido usa a mensagem geral");
  assert.equal(blocoDeChecks({ id: "c", motivos: [] }), null);
  assert.throws(() => blocoDeChecks({}), TypeError);
});
test("registro de id_acao: mesmo id para a mesma chave até liberar (Req 25.4)", () => {
  let n = 0;
  const r = criarRegistroDeIdAcao(() => `id-${++n}`);
  assert.equal(r.obter("k"), "id-1");
  assert.equal(r.obter("k"), "id-1");
  assert.equal(r.obter("outra"), "id-2");
  r.liberar("k");
  assert.equal(r.obter("k"), "id-3");
  const c = cardBase();
  assert.notEqual(chaveDaAcao(c, "editar", { texto_editado: "a", preco: null }), chaveDaAcao(c, "editar", { texto_editado: "b", preco: null }));
  assert.notEqual(chaveDaAcao(c, "editar", null), chaveDaAcao({ ...c, versao_card: 4 }, "editar", null));
});
test("erros transitórios: rede, tempo esgotado e 5xx; 4xx é definitivo", () => {
  assert.ok(erroTransitorio({ codigo: "SEM_CONEXAO" }) && erroTransitorio({}) && erroTransitorio({ status: 503 }) && erroTransitorio({ status: 408, codigo: "TEMPO_ESGOTADO" }));
  assert.ok(!erroTransitorio({ status: 409 }) && !erroTransitorio({ status: 422 }) && !erroTransitorio({ status: 403 }));
});
// ---- Controlador, com API, confirmação e notificação simuladas ----
function montar({ roteiro = [], confirmou = true } = {}) {
  const estado = criarEstado({ sellerId: "s1" });
  const card = cardBase();
  estado.aplicarCard(card);
  const pedidos = [];
  const avisos = [];
  const confirmacoes = [];
  let n = 0;
  const api = {
    async enviarAcao(p) {
      pedidos.push(p);
      const passo = roteiro.shift();
      if (passo?.erro) throw Object.assign(new Error("erro"), passo.erro);
      return { aceita: true, id_acao: p.id_acao, validacao: { valida: true, checks: [] }, card: passo?.card ?? { ...card, versao_card: p.versao_card + 1, estado: "aprovada", acoes_permitidas: ["feedback_util", "feedback_nao_util"] } };
    },
    async obterCard() {
      return { ...card, versao_card: 9, estado: "em_tratamento" };
    },
  };
  const controlador = criarControladorDeAcoes({
    api,
    estado,
    confirmar: async (o) => (confirmacoes.push(o), confirmou),
    notificar: (a) => avisos.push(a),
    ator: () => ({ usuario_id: "seller:s1", papel: "seller" }),
    gerarId: () => `id-${++n}`,
  });
  return { controlador, estado, card, pedidos, avisos, confirmacoes };
}
test("ação concluída: envia id, versão e ator, aplica o Card novo e avisa (Req 25.4, 25.7)", async () => {
  const { controlador, estado, card, pedidos, avisos } = montar();
  const r = await controlador.executar({ card, acao: "editar", payload: { texto_editado: "oi", preco: null } });
  assert.equal(r.resultado, "concluida");
  assert.deepEqual(pedidos[0], { id_acao: "id-1", tipo: "editar", card_id: "c1", versao_card: 3, payload: { texto_editado: "oi", preco: null }, ator: { usuario_id: "seller:s1", papel: "seller" } });
  assert.equal(estado.card("c1").versao_card, 4);
  assert.deepEqual(avisos, [{ texto: ACAO_CONCLUIDA.editar, tipo: "sucesso" }]);
});
test("nova ação depois de concluída gera outro id_acao (Req 25.4)", async () => {
  const { controlador, card, pedidos } = montar();
  await controlador.executar({ card, acao: "editar" });
  await controlador.executar({ card, acao: "editar" });
  assert.deepEqual(pedidos.map((p) => p.id_acao), ["id-1", "id-2"]);
});
test("depois de falha de rede, a nova tentativa reutiliza o id_acao (Req 25.4)", async () => {
  const { controlador, card, pedidos, avisos } = montar({ roteiro: [{ erro: { codigo: "SEM_CONEXAO" } }, { erro: { status: 503 } }] });
  const r1 = await controlador.executar({ card, acao: "editar" });
  assert.equal(r1.resultado, "tentar_de_novo");
  const r2 = await controlador.executar({ card, acao: "editar" });
  assert.equal(r2.resultado, "tentar_de_novo");
  const r3 = await controlador.executar({ card, acao: "editar" });
  assert.equal(r3.resultado, "concluida");
  assert.deepEqual(pedidos.map((p) => p.id_acao), ["id-1", "id-1", "id-1"]);
  assert.equal(avisos.filter((a) => a.tipo === "erro").length, 2);
  const depois = await controlador.executar({ card: { ...card, versao_card: 4 }, acao: "editar" });
  assert.equal(depois.resultado, "concluida");
  assert.equal(pedidos[3].id_acao, "id-2");
});
test("dois cliques seguidos enviam um só pedido", async () => {
  const { controlador, card, pedidos } = montar();
  const [a, b] = await Promise.all([controlador.executar({ card, acao: "editar" }), controlador.executar({ card, acao: "editar" })]);
  assert.deepEqual([a.resultado, b.resultado].sort(), ["concluida", "em_andamento"]);
  assert.equal(pedidos.length, 1);
});
test("409: usa o Card do erro ou busca de novo, mantém o texto e avisa (Req 25.5)", async () => {
  const atual = { ...cardBase(), versao_card: 7, estado: "em_tratamento" };
  const { controlador, estado, card, avisos } = montar({ roteiro: [{ erro: { status: 409, codigo: "CONFLITO_VERSAO", detalhes: [{ campo: "versao_card", motivo: "versao_desatualizada", card_atual: atual }] } }] });
  const r = await controlador.executar({ card, acao: "editar", payload: { texto_editado: "meu texto", preco: null } });
  assert.equal(r.resultado, "conflito");
  assert.equal(estado.card("c1").versao_card, 7);
  assert.equal(estado.textoEditado("c1"), "meu texto");
  assert.deepEqual(avisos.at(-1), { texto: ERROS.CONFLITO_VERSAO_COM_TEXTO, tipo: "info" });
  const b = montar({ roteiro: [{ erro: { status: 409, codigo: "CONFLITO_VERSAO", detalhes: [] } }] });
  const r2 = await b.controlador.executar({ card: b.card, acao: "escalar" });
  assert.equal(r2.resultado, "conflito");
  assert.equal(b.estado.card("c1").versao_card, 9, "buscou o Card atual");
  assert.deepEqual(b.avisos.at(-1), { texto: ERROS.CONFLITO_VERSAO, tipo: "info" }, "sem texto editado, sem a frase sobre o texto");
});
  assert.equal(idDepois.resultado, "nao_permitida", "o Card novo não tem mais a ação, então nada é enviado");
});
test("422 VALIDACAO_TEXTO: devolve os checks, mantém texto e Card (Req 25.6)", async () => {
  const erro = { status: 422, codigo: "VALIDACAO_TEXTO", detalhes: [{ campo: "texto_editado", motivo: "vazamento_pii" }, { campo: "texto_editado", motivo: "limite_frases" }] };
  const { controlador, estado, card } = montar({ roteiro: [{ erro }] });
  const r = await controlador.executar({ card, acao: "editar", payload: { texto_editado: "texto ruim", preco: null } });
  assert.deepEqual([r.resultado, r.motivos, r.textoEditado], ["validacao", ["vazamento_pii", "limite_frases"], "texto ruim"]);
  assert.equal(estado.card("c1").versao_card, 3);
  assert.equal(estado.textoEditado("c1"), "texto ruim");
});
test("422 ACAO_NAO_PERMITIDA e outros erros definitivos liberam o id e avisam", async () => {
  const a = montar({ roteiro: [{ erro: { status: 422, codigo: "ACAO_NAO_PERMITIDA" } }] });
  assert.equal((await a.controlador.executar({ card: a.card, acao: "editar" })).resultado, "nao_permitida");
  assert.equal(a.estado.card("c1").versao_card, 9);
  const b = montar({ roteiro: [{ erro: { status: 403, codigo: "ACESSO_NEGADO", correlacao: "cor-1" } }] });
  const r = await b.controlador.executar({ card: b.card, acao: "editar" });
  assert.deepEqual([r.resultado, r.codigo], ["erro", "ACESSO_NEGADO"]);
  assert.ok(b.avisos.at(-1).texto.includes("cor-1"), "código de suporte na mensagem");
  assert.equal(b.controlador.registro.tem(chaveDaAcao(b.card, "editar", { texto_editado: null, preco: null })), false);
});
test("ações críticas pedem confirmação e cancelar não envia nada (Req 12.3, 12.4, 25.8)", async () => {
  const cancelada = montar({ confirmou: false });
  const r = await cancelada.controlador.executar({ card: cancelada.card, acao: "registrar_pedido_opt_out" });
  assert.equal(r.resultado, "cancelada");
  assert.equal(cancelada.pedidos.length, 0);
  assert.match(cancelada.confirmacoes[0].texto, /deixará de sugerir contato/);
  const ok = montar();
  assert.equal((await ok.controlador.executar({ card: ok.card, acao: "aprovar" })).resultado, "concluida");
  assert.equal(ok.confirmacoes[0].rotuloConfirmar, "aprovar resposta");
  const sem = montar();
  await sem.controlador.executar({ card: sem.card, acao: "editar" });
  assert.equal(sem.confirmacoes.length, 0, "editar não pede confirmação");
});
test("ação fora de acoes_permitidas não é enviada (Req 25.1)", async () => {
  const { controlador, card, pedidos } = montar();
  const r = await controlador.executar({ card, acao: "gerar_rascunho" });
  assert.equal(r.resultado, "nao_permitida");
  assert.equal(pedidos.length, 0);
});
test("nenhuma ação de confirmação está faltando no glossário", () => {
  for (const [nome, a] of Object.entries(ACOES)) if (a.confirmacao) assert.ok(a.confirmacao.titulo && a.confirmacao.texto, nome);
});
test("o código não usa innerHTML nem a data atual para regra", () => {
  for (const f of ["components/acoes.js", "state.js"]) {
    const fonte = readFileSync(new URL(`../../Prototipo/${f}`, import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    assert.doesNotMatch(fonte, /innerHTML|outerHTML|insertAdjacentHTML/, f);
    assert.doesNotMatch(fonte, /new Date\(|Date\.now\(/, f);
  }
});

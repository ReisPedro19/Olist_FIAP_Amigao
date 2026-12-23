// Testes da tarefa 17.2 (Req 41.1 a 41.9, 41.14, 15.3, 21.9; FE Req 23.6, 23.7): Card do caso, contador de frases,
// caso escalado, contato bloqueado, `obterCaso`, ordem e cursor da API real. A montagem no navegador está em
// axe/reviews-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { criarApiSimulada } from "../../Prototipo/api-simulada.js";
import { ErroDaApi, OPERACOES, conferirContrato } from "../../Prototipo/api.js";
import { criarReviewsReal, MAX_PAGINAS } from "../../Prototipo/api-reviews-real.js";
import { contarFrases } from "../../Prototipo/components/formulario.js";
import { ACAO_RECUSADA, CHECKS_VALIDACAO } from "../../Prototipo/i18n/pt-BR.js";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { cardCaso } from "../../Prototipo/views/_cards.js";
import { TEXTOS } from "../../Prototipo/views/_textos.js";
const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const novaApi = () => criarApiSimulada({ dados: DADOS });
const cardDe = (id) => structuredClone(DADOS.cards.find((c) => c.card_id === id));
const html = (c, o = {}) => paraHtml(cardCaso(c, { checks: new Map(), textoEditado: undefined, ...o }));
const pedido = (card, tipo, payload = { texto_editado: null, preco: null }) => ({ id_acao: `a-${tipo}-${card.versao_card}`, tipo, card_id: card.card_id, versao_card: card.versao_card, payload, ator: { usuario_id: `seller:${card.seller_id}`, papel: "seller" } });
test("o contrato da API exige `obterCaso` e a simulada o entrega", async () => {
  assert.ok(OPERACOES.includes("obterCaso"));
  const api = conferirContrato(novaApi());
  const c = await api.obterCaso("caso-0001");
  assert.equal(c.card_id, "card-review-0001");
  await assert.rejects(api.obterCaso("caso-inexistente"), (e) => e instanceof ErroDaApi && e.codigo === "RECURSO_NAO_ENCONTRADO" && e.status === 404);
});
test("listarCasosReviews filtra por severidade e segue a ordem do Req 41.14 (escalado, severidade, mais antigo)", async () => {
  const api = novaApi();
  const todos = await api.listarCasosReviews({ sellerId: "seller_001" });
  assert.deepEqual(todos.itens.map((c) => c.card_id), ["card-review-0002", "card-review-0001", "card-review-0003"]);
  const medias = await api.listarCasosReviews({ sellerId: "seller_001", severidade: "media" });
  assert.deepEqual(medias.itens.map((c) => c.corpo.classificacao.severidade), ["media", "media"]);
  assert.equal((await api.listarCasosReviews({ sellerId: "seller_001", severidade: "baixa" })).itens.length, 0);
});
test("Card do caso aberto: resposta editável com contador de 4 frases, motivo, tempo, mensagem e aviso de dado sensível (Req 41.2, 41.4, 41.6; FE 23.7)", () => {
  const h = html(cardDe("card-review-0001"));
  assert.ok(h.includes('data-contador-tipo="frases"') || h.includes("de 4 frases"), "contador com limite 4");
  assert.ok(h.includes("0 de 4 frases") || /\d+ de 4 frases/.test(h));
  assert.ok(h.includes("Motivo: atraso na entrega · Aberto hoje"), "motivo e tempo desde a abertura");
  assert.ok(h.includes("dado sensível"), "aviso de dado sensível");
  for (const acao of ["aprovar", "editar", "rejeitar", "escalar"]) assert.ok(h.includes(`data-acao="${acao}"`), acao);
});
test("Card escalado: sem campo de resposta, com o motivo e sem botões de tratamento (Req 41.8, 41.12)", () => {
  const c = cardDe("card-review-0002");
  assert.equal(c.corpo.rascunho, undefined);
  const h = html(c);
  assert.ok(!h.includes("<textarea"), "sem resposta sugerida");
  assert.ok(h.includes(TEXTOS.reviews.sem_resposta_escalado));
  assert.ok(h.includes("Motivo: "), "motivo do escalonamento");
  for (const acao of ["aprovar", "editar", "rejeitar", "escalar"]) assert.ok(!h.includes(`data-acao="${acao}"`), acao);
});
test("mensagem do cliente aparece só como veio da API, em nó de texto (Req 41.9)", () => {
  const c = cardDe("card-review-0001");
  c.corpo.mensagem_cliente = "Meu pedido não chegou <script>x</script> <mascarado>";
  const h = html(c);
  assert.ok(h.includes("Mensagem do cliente (dados pessoais ocultados)"));
  assert.ok(!h.includes("<script>"), "não vira marcação");
  assert.ok(h.includes("&lt;mascarado&gt;"));
});
test("contato bloqueado: sem `aprovar`, com o aviso e a recusa 422 `contato_bloqueado` em `editar` (Req 15.3, 21.9)", async () => {
  const c = cardDe("card-review-0003");
  assert.ok(!c.acoes_permitidas.includes("aprovar"));
  const h = html(c);
  assert.ok(!h.includes('data-acao="aprovar"'));
  assert.ok(h.includes("não pode ser aprovada nem editada"), "o aviso não promete edição");
  assert.ok(!/pode editar o texto/.test(JSON.stringify(TEXTOS.reviews.bloqueios)));
  const api = novaApi();
  const atual = await api.obterCard(c.card_id);
  await assert.rejects(api.enviarAcao(pedido(atual, "editar", { texto_editado: "Olá, vamos acompanhar o pedido.", preco: null })), (e) => e.status === 422 && e.codigo === "ACAO_NAO_PERMITIDA" && e.detalhes[0].motivo === "contato_bloqueado");
  assert.ok(ACAO_RECUSADA.contato_bloqueado.length > 0);
  assert.ok(!/[A-ZÁÉÍÓÚ]{3,}|!/.test(ACAO_RECUSADA.contato_bloqueado), "sem caixa alta nem exclamação");
});
test("com opt-out registrado o Card não oferece o pedido de opt-out nem `aprovar`", async () => {
  const api = novaApi();
  const c = await api.obterCard("card-review-0001");
  const r = await api.enviarAcao(pedido(c, "registrar_pedido_opt_out"));
  assert.equal(r.card.corpo.contato.bloqueio, "opt_out");
  assert.ok(!r.card.acoes_permitidas.includes("aprovar") && !r.card.acoes_permitidas.includes("registrar_pedido_opt_out"));
  assert.ok(html(r.card).includes("pediu para não receber mensagens"));
});
test("a revisão simulada aceita 4 frases na resposta do Reviews e recusa 5 com `limite_frases`", async () => {
  const api = novaApi();
  const c = await api.obterCard("card-review-0001");
  const quatro = "Olá. Sentimos muito. Vamos verificar. Voltamos logo.";
  assert.equal(contarFrases(quatro), 4);
  const r = await api.enviarAcao(pedido(c, "editar", { texto_editado: quatro, preco: null }));
  assert.equal(r.aceita, true);
  const cinco = `${quatro} Obrigado.`;
  assert.equal(contarFrases(cinco), 5);
  await assert.rejects(api.enviarAcao({ ...pedido(r.card, "editar", { texto_editado: cinco, preco: null }), id_acao: "outra" }), (e) => e.codigo === "VALIDACAO_TEXTO" && e.detalhes.some((d) => d.motivo === "limite_frases"));
});
test("422 VALIDACAO_TEXTO: os 5 checks aparecem junto ao campo e o campo fica `aria-invalid` ligado ao bloco", () => {
  const motivos = ["vazamento_pii", "card_ilegivel", "limite_frases", "termo_proibido", "tom_agressivo"];
  const c = cardDe("card-review-0001");
  const h = html(c, { checks: new Map([[c.card_id, motivos]]) });
  assert.equal((h.match(/<li>/g) ?? []).length >= 5, true);
  for (const m of motivos) assert.ok(h.includes(CHECKS_VALIDACAO[m]), m);
  assert.ok(h.includes('aria-invalid="true"'));
  assert.ok(/aria-describedby="[^"]*checks-card-review-0001/.test(h));
  assert.ok(!html(c).includes('aria-invalid="true"'), "sem checks, o campo não é marcado");
});
test("contarFrases segue `contar_frases` do back-end: espaço depois de .!?… ou quebra de linha; número e sigla sem espaço não separam", () => {
  const casos = [
    ["", 0],
    ["Uma frase.", 1],
    ["Sem ponto final", 1],
    ["Uma. Duas? Três!", 3],
    ["Reticências... e fim", 2],
    ["Custa R$ 1.234,50 hoje.", 1],
    ["Fale com a.b.c sem espaço.", 1],
    ["Linha um\nlinha dois", 2],
    ["Oi.\n\nTchau", 2],
    ["Um… dois", 2],
    ["   ", 0],
  ];
  for (const [texto, esperado] of casos) assert.equal(contarFrases(texto), esperado, JSON.stringify(texto));
});
// ---- API real ----
const resposta = (corpo, status = 200) => ({ ok: status < 400, status, json: async () => corpo });
const card = (n) => ({ card_id: `card-${n}` });
test("API real: segue `proximo_cursor` mesmo com página menor que `limite` e para no cursor nulo (OpenAPI 1.6.2)", async () => {
  const chamadas = [];
  const paginas = { "": { itens: [card(1)], total: 3, proximo_cursor: "c2" }, c2: { itens: [], total: 3, proximo_cursor: "c3" }, c3: { itens: [card(2), card(3)], total: 3, proximo_cursor: null } };
  const fetchImpl = async (url, init) => {
    const u = new URL(url, "http://api");
    chamadas.push({ u, init });
    return resposta(paginas[u.searchParams.get("cursor") ?? ""]);
  };
  const api = criarReviewsReal({ base: "http://api", fetchImpl, cabecalhos: () => ({ Authorization: "Bearer t" }) });
  const r = await api.listarCasosReviews({ sellerId: "seller_001", tipo: "atraso", severidade: "alta", status: "aberto" });
  assert.deepEqual(r.itens.map((c) => c.card_id), ["card-1", "card-2", "card-3"]);
  assert.equal(r.total, 3);
  assert.equal(chamadas.length, 3);
  const p = chamadas[0].u;
  assert.equal(p.pathname, "/v1/reviews/casos");
  assert.deepEqual([p.searchParams.get("seller_id"), p.searchParams.get("tipo"), p.searchParams.get("severidade"), p.searchParams.get("status"), p.searchParams.get("limite")], ["seller_001", "atraso", "alta", "aberto", "100"]);
  assert.equal(chamadas[0].init.headers.Authorization, "Bearer t");
  assert.equal(chamadas[1].u.searchParams.get("cursor"), "c2");
});
test("API real: cursor repetido ou sem fim para na trava, sem laço infinito", async () => {
  let n = 0;
  const igual = criarReviewsReal({ fetchImpl: async () => (n++, resposta({ itens: [card(n)], total: 9, proximo_cursor: "mesmo" })) });
  assert.equal((await igual.listarCasosReviews()).itens.length, 2);
  n = 0;
  const sempre = criarReviewsReal({ fetchImpl: async () => (n++, resposta({ itens: [], total: 0, proximo_cursor: `c${n}` })) });
  await sempre.listarCasosReviews();
  assert.equal(n, MAX_PAGINAS);
});
test("API real: `obterCaso` busca `/v1/reviews/casos/{id}` e traduz erro e falha de rede em ErroDaApi", async () => {
  let url;
  const ok = criarReviewsReal({ base: "http://api", fetchImpl: async (u) => ((url = u), resposta(card(7))) });
  assert.equal((await ok.obterCaso("caso/0 1")).card_id, "card-7");
  assert.equal(url, "http://api/v1/reviews/casos/caso%2F0%201");
  const naoAchou = criarReviewsReal({ fetchImpl: async () => resposta({ codigo: "RECURSO_NAO_ENCONTRADO", correlacao: "c-1", detalhes: [] }, 404) });
  await assert.rejects(naoAchou.obterCaso("x"), (e) => e instanceof ErroDaApi && e.status === 404 && e.codigo === "RECURSO_NAO_ENCONTRADO" && e.correlacao === "c-1");
  const semRede = criarReviewsReal({ fetchImpl: async () => Promise.reject(new TypeError("falhou")) });
  await assert.rejects(semRede.listarCasosReviews(), (e) => e instanceof ErroDaApi && e.status === 0 && e.codigo === "ERRO_INTERNO");
});

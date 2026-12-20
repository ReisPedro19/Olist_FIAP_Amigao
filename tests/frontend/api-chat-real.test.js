// Testes da tarefa 14.4 (Req 39.3, 39.7, 46.2): leitor de SSE sobre POST, com bytes simulados.
import { test } from "node:test";
import assert from "node:assert/strict";
import fc from "fast-check";
import { criarChatReal, lerQuadro, lerStreamSse } from "../../Prototipo/api-chat-real.js";
import { ErroDaApi } from "../../Prototipo/api-simulada.js";
const enc = new TextEncoder();
const corpoDe = (pedacos, { falhaNoFim = false } = {}) => {
  let i = 0;
  return new ReadableStream({
    pull(c) {
      if (i < pedacos.length) c.enqueue(typeof pedacos[i] === "string" ? enc.encode(pedacos[i++]) : pedacos[i++]);
      else if (falhaNoFim) c.error(new TypeError("rede caiu"));
      else c.close();
    },
  });
};
const quadro = (evento, dado) => `event: ${evento}\ndata: ${JSON.stringify(dado)}\n\n`;
const FIM = { correlacao: "c-1", texto_final: "Olá. Tudo bem.", substituido: false, cards: [], perfil: "p", fallback: false };
const STREAM = `retry: 3000\n\n: keepalive\n\n${quadro("chat.delta", { correlacao: "c-1", texto: "Olá." })}: keepalive\n\n${quadro("chat.delta", { correlacao: "c-1", texto: "Tudo bem." })}${quadro("chat.fim", FIM)}`;
const resposta = (corpo, { status = 200, tipo = "text/event-stream" } = {}) => ({ ok: status < 400, status, headers: { get: (n) => (n.toLowerCase() === "content-type" ? tipo : null) }, body: corpo, json: async () => JSON.parse(corpo) });
async function rodar(fetchImpl, pedido = {}) {
  const eventos = [];
  const conversar = criarChatReal({ base: "http://api", fetchImpl });
  await conversar({ agente: "reviews", sellerId: "s1", mensagem: "oi", ...pedido }, { aoEvento: (e) => eventos.push(e) });
  return eventos;
}
test("lerQuadro: ignora comentário e retry, junta linhas data, tira um espaço depois de ':'", () => {
  assert.equal(lerQuadro(": keepalive"), null);
  assert.equal(lerQuadro("retry: 3000"), null);
  assert.deepEqual(lerQuadro("event: chat.delta\ndata: a\ndata:  b"), { evento: "chat.delta", dado: "a\n b" });
});
test("lerStreamSse: o resultado não depende de onde o stream é partido, nem do UTF-8 no meio de um caractere (propriedade)", async () => {
  const bytes = enc.encode(STREAM.replaceAll("\n", "\r\n").replaceAll("Olá", "Olá é"));
  const esperado = [];
  await lerStreamSse(corpoDe([bytes]), (q) => void esperado.push(q));
  assert.equal(esperado.filter((q) => q.evento === "chat.delta").length, 2);
  await fc.assert(
    fc.asyncProperty(fc.uniqueArray(fc.integer({ min: 1, max: bytes.length - 1 }), { maxLength: 12 }), async (cortes) => {
      const pontos = [0, ...cortes.sort((a, b) => a - b), bytes.length];
      const pedacos = pontos.slice(1).map((p, i) => bytes.slice(pontos[i], p));
      const lidos = [];
      await lerStreamSse(corpoDe(pedacos), (q) => void lidos.push(q));
      assert.deepEqual(lidos, esperado);
    }),
    { numRuns: 100 },
  );
});
test("faz POST em /v1/agentes/{id}/chat com seller_id e mensagem, e entrega delta e fim (Req 39.3)", async () => {
  let chamada;
  const eventos = await rodar(async (url, init) => {
    chamada = { url, init };
    return resposta(corpoDe([STREAM.slice(0, 70), STREAM.slice(70)]));
  });
  assert.equal(chamada.url, "http://api/v1/agentes/reviews_alertas/chat");
  assert.equal(chamada.init.method, "POST");
  assert.deepEqual(JSON.parse(chamada.init.body), { seller_id: "s1", mensagem: "oi" });
  assert.deepEqual(eventos.map((e) => e.tipo), ["chat.delta", "chat.delta", "chat.fim"]);
  assert.equal(eventos[0].dado.texto, "Olá.");
  assert.equal(eventos.at(-1).dado.texto_final, "Olá. Tudo bem.");
});
test("cabeçalhos extras entram antes e não sobrescrevem Content-Type nem Accept", async () => {
  let init;
  const conversar = criarChatReal({ base: "http://api", cabecalhos: () => ({ Authorization: "Bearer t", "Content-Type": "text/plain", Accept: "*/*" }), fetchImpl: async (_u, i) => ((init = i), resposta(corpoDe([STREAM]))) });
  await conversar({ agente: "amigao", sellerId: "s1", mensagem: "oi" }, { aoEvento() {} });
  assert.deepEqual(init.headers, { Authorization: "Bearer t", "Content-Type": "application/json", Accept: "text/event-stream" });
});
test("chat.fim com substituido e Card chega inteiro (Req 39.7)", async () => {
  const fim = { ...FIM, substituido: true, cards: [{ card_id: "c9" }] };
  const eventos = await rodar(async () => resposta(corpoDe([quadro("chat.fim", fim)])));
  assert.deepEqual(eventos.map((e) => e.dado), [fim]);
});
test("evento erro encerra a leitura e vira {tipo: 'erro'}", async () => {
  const eventos = await rodar(async () => resposta(corpoDe([quadro("chat.delta", { correlacao: "c", texto: "A." }), quadro("erro", { codigo: "ERRO_INTERNO", mensagem: "x", correlacao: "c" }), quadro("chat.delta", { correlacao: "c", texto: "não" })])));
  assert.deepEqual(eventos.map((e) => e.tipo), ["chat.delta", "erro"]);
  assert.equal(eventos[1].dado.codigo, "ERRO_INTERNO");
});
test("queda no meio do stream ou corpo sem chat.fim vira erro, uma vez só", async () => {
  const meio = await rodar(async () => resposta(corpoDe([quadro("chat.delta", { correlacao: "c", texto: "A." })], { falhaNoFim: true })));
  assert.deepEqual(meio.map((e) => e.tipo), ["chat.delta", "erro"]);
  const cortado = await rodar(async () => resposta(corpoDe([quadro("chat.delta", { correlacao: "c", texto: "A." }), "event: chat.fim\ndata: {\"corr"])));
  assert.deepEqual(cortado.map((e) => e.tipo), ["chat.delta", "erro"]);
  const ilegivel = await rodar(async () => resposta(corpoDe(["event: chat.delta\ndata: {nao-json\n\n"])));
  assert.deepEqual(ilegivel.map((e) => e.tipo), ["erro"]);
});
test("JSON de erro antes do stream rejeita com ErroDaApi, sem eventos", async () => {
  const corpo = JSON.stringify({ codigo: "AGENTE_DESABILITADO", mensagem: "x", correlacao: "c-7", detalhes: [{ campo: "mensagem", motivo: "mensagem_longa" }] });
  await assert.rejects(
    rodar(async () => resposta(corpo, { status: 409, tipo: "application/json" })),
    (e) => e instanceof ErroDaApi && e.status === 409 && e.codigo === "AGENTE_DESABILITADO" && e.correlacao === "c-7" && e.detalhes[0].motivo === "mensagem_longa",
  );
  await assert.rejects(rodar(async () => resposta("<html>", { status: 502, tipo: "text/html" })), (e) => e.status === 502 && e.codigo === "ERRO_INTERNO");
  await assert.rejects(rodar(async () => resposta("{}", { tipo: "application/json" })), (e) => e.codigo === "ERRO_INTERNO");
  await assert.rejects(rodar(async () => Promise.reject(new TypeError("fetch failed"))), (e) => e instanceof ErroDaApi && e.status === 0);
});
test("abortar com o sinal não gera erro nem evento", async () => {
  const ac = new AbortController();
  const eventos = [];
  const conversar = criarChatReal({
    fetchImpl: async (_u, { signal }) => {
      ac.abort();
      throw Object.assign(new Error("abortado"), { name: "AbortError", signal });
    },
  });
  await conversar({ agente: "amigao", sellerId: "s", mensagem: "oi" }, { aoEvento: (e) => eventos.push(e), sinal: ac.signal });
  assert.deepEqual(eventos, []);
});
test("agente desconhecido é recusado antes de qualquer chamada", async () => {
  await assert.rejects(rodar(async () => assert.fail("não deveria chamar"), { agente: "x" }), RangeError);
});

// Testes da tarefa 14.4 (Req 39.1, 39.3, 39.7): chat da API simulada, com agenda injetada (sem espera).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ErroDaApi, MAX_MENSAGEM_CHAT, criarApiSimulada } from "../../Prototipo/api-simulada.js";
const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const esperas = [];
const novaApi = (o = {}) => criarApiSimulada({ dados: DADOS, agendaChat: async (ms) => void esperas.push(ms), ...o });
async function conversar(api, pedido, opcoes = {}) {
  const eventos = [];
  await api.conversarComAgente({ agente: "amigao", sellerId: "seller_001", mensagem: "Por que o frete pesa?", ...pedido }, { aoEvento: (e) => eventos.push(e), ...opcoes });
  return eventos;
}
test("entrega chat.delta frase a frase e chat.fim por último, com a agenda injetada (Req 39.3)", async () => {
  esperas.length = 0;
  const eventos = await conversar(novaApi(), {});
  const tipos = eventos.map((e) => e.tipo);
  assert.deepEqual(tipos, ["chat.delta", "chat.delta", "chat.fim"]);
  const fim = eventos.at(-1).dado;
  assert.equal(fim.texto_final, eventos.slice(0, -1).map((e) => e.dado.texto).join(" "));
  assert.equal(fim.substituido, false);
  assert.deepEqual(fim.cards, []);
  assert.ok(eventos.every((e) => e.dado.correlacao === fim.correlacao));
  assert.equal(esperas.length, 3);
});
test("pedido de resultado traz o Card do agente em chat.fim (Req 39.7)", async () => {
  const eventos = await conversar(novaApi(), { mensagem: "Mostre o resultado da análise" });
  const { cards } = eventos.at(-1).dado;
  assert.equal(cards.length, 1);
  assert.equal(cards[0].agente, "amigao");
  assert.equal(cards[0].seller_id, "seller_001");
});
test("cenário fallback: sem deltas, chat.fim com substituido = true e Texto_Padrao (R-14)", async () => {
  const api = novaApi();
  api.definirCenario("fallback");
  const eventos = await conversar(api, { mensagem: "Mostre o resultado" });
  assert.deepEqual(eventos.map((e) => e.tipo), ["chat.fim"]);
  assert.equal(eventos[0].dado.substituido, true);
  assert.equal(eventos[0].dado.fallback, true);
  assert.deepEqual(eventos[0].dado.cards, []);
  assert.match(eventos[0].dado.texto_final, /Não foi possível explicar com IA/);
});
test("degradação antes do stream: erro 500, agente desabilitado 409, outro agente 404", async () => {
  const api = novaApi();
  api.definirCenario("erro");
  await assert.rejects(conversar(api, {}), (e) => e instanceof ErroDaApi && e.status === 500);
  const b = novaApi();
  b.definirAgenteHabilitado("amigao", false);
  await assert.rejects(conversar(b, {}), (e) => e.status === 409 && e.codigo === "AGENTE_DESABILITADO");
  // Como no servidor, agente desabilitado (409) vem antes da validação da mensagem (400).
  await assert.rejects(conversar(b, { mensagem: "" }), (e) => e.status === 409 && e.codigo === "AGENTE_DESABILITADO");
  await assert.rejects(conversar(novaApi(), { agente: "subagente_x" }), (e) => e.status === 404);
  await assert.rejects(conversar(novaApi(), { sellerId: "nao_existe" }), (e) => e.status === 404);
});
test("mensagem vazia ou acima de 1.000 caracteres é 400 no campo mensagem", async () => {
  const api = novaApi();
  await assert.rejects(conversar(api, { mensagem: "  " }), (e) => e.status === 400 && e.detalhes[0].campo === "mensagem" && e.detalhes[0].motivo === "mensagem_vazia");
  await conversar(api, { mensagem: "a".repeat(MAX_MENSAGEM_CHAT) });
  await assert.rejects(conversar(api, { mensagem: "a".repeat(MAX_MENSAGEM_CHAT + 1) }), (e) => e.status === 400 && e.detalhes[0].motivo === "mensagem_longa_demais");
});
test("sinal abortado interrompe a entrega sem erro", async () => {
  const ac = new AbortController();
  const eventos = [];
  const api = novaApi({ agendaChat: async () => ac.abort() });
  await api.conversarComAgente({ agente: "reviews", sellerId: "seller_001", mensagem: "oi" }, { aoEvento: (e) => eventos.push(e), sinal: ac.signal });
  assert.deepEqual(eventos, []);
});
test("o agente Reviews + Alertas usa a chave `reviews` da tela e responde com as suas frases", async () => {
  const eventos = await conversar(novaApi(), { agente: "reviews" });
  assert.equal(eventos.at(-1).tipo, "chat.fim");
});

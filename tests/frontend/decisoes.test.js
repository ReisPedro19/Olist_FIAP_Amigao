// Testes da tarefa fe 4.9 (FE Req 23.6, 23.7). Foco visível e axe em navegador real: axe/telas-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { alternarDecisoes, casasRecebidas, decisoes, ligarDecisoes, textoDoValor } from "../../Prototipo/components/decisoes.js";
import { card, avisoDadoSensivel, transparenciaDoCard } from "../../Prototipo/components/card.js";
const itens = [
  { regra: "risco_rota", valor: 0.16, limiar: 0.15, resultado: "alta" },
  { regra: "sinal_pesa", valor: 19.4, limiar: 20, resultado: "nao_pesa" },
  { regra: "escalonamento", valor: "termo_critico", limiar: null, resultado: "escalar" },
];
const html = (i = itens) => paraHtml(decisoes({ cardId: "c-1", itens: i }));
const AVISO = "dado sensível: processado só em modelo local ou simulado";
const cartao = (extra) => paraHtml(card({ agente: "reviews", titulo: "Caso", confianca: "alta", dataReferencia: "2018-08-29", n: 10, ...extra }));
test("recolhida por padrão, com aria-expanded e aria-controls ligados à lista (Req 23.6)", () => {
  const h = html();
  assert.match(h, /<button[^>]*aria-expanded="false"/);
  assert.match(h, /<button[^>]*aria-controls="decisoes-c-1"/);
  assert.match(h, /<ul[^>]*id="decisoes-c-1"[^>]*hidden/);
  assert.ok(h.includes("por que esta decisão"));
});
test("valores exibidos exatamente como recebidos, sem arredondar nem converter", () => {
  const h = html();
  assert.ok(h.includes("valor medido: 0,16"));
  assert.ok(h.includes("limiar: 0,15"));
  assert.ok(h.includes("valor medido: 19,4"));
  assert.ok(h.includes("limiar: 20"));
  assert.ok(h.includes("valor medido: termo crítico"));
  assert.ok(h.includes("limiar: não se aplica"));
  assert.ok(!h.includes("%"));
  assert.equal(casasRecebidas(0.16), 2);
  assert.equal(casasRecebidas(5), 0);
  assert.equal(textoDoValor(1234.5), "1.234,5");
});
test("ordem recebida e sem lista não desenha nada", () => {
  const h = html();
  assert.ok(h.indexOf("risco da rota") < h.indexOf("peso do frete") && h.indexOf("peso do frete") < h.indexOf("escalonamento"));
  assert.equal(decisoes({ cardId: "x", itens: [] }), null);
  assert.equal(decisoes({ cardId: "x" }), null);
});
test("texto da API nunca vira marcação", () => {
  const h = html([{ regra: "<img src=x onerror=alert(1)>", valor: "<script>x</script>", limiar: null, resultado: "<b>y</b>" }]);
  assert.ok(!h.includes("<img") && !h.includes("<script") && !h.includes("<b>"));
  assert.ok(h.includes("&lt;script&gt;"));
  assert.ok(!html([{ regra: "toString", valor: "constructor", limiar: null, resultado: "alta" }]).includes("function"));
});
test("alternar e delegação de clique expandem e recolhem", () => {
  const attrs = { "aria-expanded": "false" };
  const lista = { hidden: true, setAttribute: (n) => n === "hidden" && (lista.hidden = true), removeAttribute: (n) => n === "hidden" && (lista.hidden = false) };
  const botao = { getAttribute: (n) => attrs[n], setAttribute: (n, v) => (attrs[n] = v), closest: () => ({ querySelector: () => lista }) };
  assert.equal(alternarDecisoes(botao), true);
  assert.equal(attrs["aria-expanded"], "true");
  assert.equal(lista.hidden, false);
  const ouvintes = new Map();
  const raiz = { contains: () => true, addEventListener: (t, f) => ouvintes.set(t, f), removeEventListener: (t) => ouvintes.delete(t) };
  const desligar = ligarDecisoes(raiz);
  ouvintes.get("click")({ target: { closest: () => botao } });
  assert.equal(attrs["aria-expanded"], "false");
  assert.equal(lista.hidden, true);
  desligar();
  assert.equal(ouvintes.size, 0);
});
test("aviso de dado sensível só com dado_sensivel verdadeiro (Req 23.7)", () => {
  assert.ok(cartao({ dadoSensivel: true }).includes(AVISO));
  for (const v of [false, undefined, null, "true", 1, "sim"]) assert.ok(!cartao({ dadoSensivel: v }).includes(AVISO), String(v));
  assert.ok(!cartao({}).includes(AVISO));
  assert.ok(paraHtml(avisoDadoSensivel()).includes('role="note"'));
});
test("transparenciaDoCard junta trilha e decisões, ou devolve null", () => {
  assert.equal(transparenciaDoCard({ card_id: "c", trilha: [], decisoes: [] }), null);
  const h = paraHtml(transparenciaDoCard({ card_id: "c", trilha: [], decisoes: itens }));
  assert.ok(h.includes("por que esta decisão"));
});
test("fatores do score_comb do Mercado: nota (0 a 1), peso e contribuição com 4 casas (revisão 18.9)", () => {
  const h = html([
    { regra: "score_demanda", valor: 1, limiar: 0.5, resultado: "0.5000" },
    { regra: "score_concorrencia", valor: 0, limiar: 0.2, resultado: "0.0000" },
    { regra: "risco_rota", valor: 0.16, limiar: 0.15, resultado: "alta" },
  ]);
  assert.ok(h.includes(">nota (0 a 1): 1,0000<") && h.includes("> · peso: 0,5000<") && h.includes("> · contribuição: 0,5000<"));
  assert.ok(h.includes(">nota (0 a 1): 0,0000<") && h.includes("> · peso: 0,2000<") && h.includes("> · contribuição: 0,0000<"));
  assert.ok(h.includes(">poucos concorrentes<"));
  // Outras regras seguem os rótulos e as casas recebidas.
  assert.ok(h.includes(">valor medido: 0,16<") && h.includes("> · limiar: 0,15<") && h.includes("> · resultado: alta<"));
  // Valor sem número num fator: aparece como veio, sem quebrar.
  assert.ok(html([{ regra: "score_espaco", valor: null, limiar: "x", resultado: "baixa" }]).includes("nota (0 a 1): não se aplica"));
});

// Testes da tarefa fe 4.2 (FE Req 23.1 a 23.4). Foco visível e axe em navegador real: axe/telas-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { alternarTrilha, ligarTrilhas, trilha } from "../../Prototipo/components/trilha.js";
import { trilhaDoCard } from "../../Prototipo/views/_comum.js";

const etapas = [
  { etapa: "S1", subagente: "normalizador", tipo: "regra", status: "ok", duracao_ms: 12, motivo: null },
  { etapa: "S3", subagente: "classificador", tipo: "ia", status: "pulado", duracao_ms: 0, motivo: "modo proativo sem texto do cliente" },
  { etapa: "S2", subagente: "benchmark_preco", tipo: "sql", status: "ok", duracao_ms: 120, motivo: null },
  { etapa: "S6", subagente: "explicador_amigao", tipo: "ia", status: "degradado", duracao_ms: 1200, motivo: "cadeia_fallback_esgotada" },
];
const html = (e = etapas) => paraHtml(trilha({ cardId: "c-1", etapas: e }));

/** Elemento mínimo para exercitar a delegação de clique sem DOM. */
function cenario() {
  const attrs = { "aria-expanded": "false" };
  const lista = { hidden: true, getAttribute: (n) => (n === "hidden" ? (lista.hidden ? "" : null) : null), setAttribute: (n) => n === "hidden" && (lista.hidden = true), removeAttribute: (n) => n === "hidden" && (lista.hidden = false) };
  const raizTrilha = { querySelector: () => lista };
  const botao = {
    getAttribute: (n) => attrs[n],
    setAttribute: (n, v) => (attrs[n] = v),
    closest: () => raizTrilha,
  };
  const ouvintes = new Map();
  const raiz = { contains: () => true, addEventListener: (t, f) => ouvintes.set(t, f), removeEventListener: (t) => ouvintes.delete(t) };
  const clicar = () => ouvintes.get("click")({ target: { closest: () => botao } });
  return { attrs, lista, botao, raiz, clicar, ouvintes };
}

test("recolhida por padrão, com botão 'ver como foi calculado' ligado à lista (Req 23.1)", () => {
  const h = html();
  assert.match(h, /<button[^>]*aria-expanded="false"[^>]*aria-controls="trilha-c-1"|<button[^>]*aria-controls="trilha-c-1"[^>]*aria-expanded="false"/);
  assert.ok(h.includes("ver como foi calculado"));
  assert.match(h, /<ol[^>]*id="trilha-c-1"[^>]*hidden/);
});
test("sem trilha, nada é desenhado", () => {
  assert.equal(trilha({ cardId: "x", etapas: [] }), null);
  assert.equal(trilha({ cardId: "x" }), null);
  assert.equal(trilhaDoCard({ card_id: "x" }), null);
});
test("expande e recolhe pelo botão (Req 23.1)", () => {
  const { attrs, lista, botao, raiz, clicar } = cenario();
  ligarTrilhas(raiz);
  clicar();
  assert.equal(attrs["aria-expanded"], "true");
  assert.equal(lista.hidden, false);
  clicar();
  assert.equal(attrs["aria-expanded"], "false");
  assert.equal(lista.hidden, true);
  assert.equal(alternarTrilha(botao), true);
});
test("desligar remove o ouvinte", () => {
  const { raiz, ouvintes } = cenario();
  ligarTrilhas(raiz)();
  assert.equal(ouvintes.size, 0);
});
test("lista ordenada com a ordem recebida, sem reordenar (Req 23.2, 23.4)", () => {
  const h = html();
  assert.match(h, /<ol /);
  const texto = h.replace(/<[^>]+>/g, "");
  const pos = ["S1 · normalizador", "S3 · classificador", "S2 · benchmark_preco", "S6 · explicador_amigao"].map((t) => texto.indexOf(t));
  assert.ok(pos.every((p) => p >= 0));
  assert.deepEqual([...pos].sort((a, b) => a - b), pos);
  assert.equal((h.match(/<li /g) ?? []).length, etapas.length);
});
test("cada etapa mostra subagente, tipo, status e motivo (Req 23.2)", () => {
  const h = html();
  for (const t of ["cálculo", "regra", "IA", "ok", "pulado", "degradado", "motivo: modo proativo sem texto do cliente"]) assert.ok(h.includes(t), t);
});
test("o motivo só aparece em pulado, falhou e degradado (Req FE 23.2)", () => {
  const base = { etapa: "S1", subagente: "x", tipo: "regra", duracao_ms: 1, motivo: "porque sim" };
  for (const status of ["ok", "pulado", "falhou", "degradado"]) {
    const h = html([{ ...base, status }]);
    assert.equal(h.includes("porque sim"), status !== "ok", status);
  }
});
test("separadores ' · ' ficam em span aria-hidden e o texto lido não os traz (Req FE 23.2)", () => {
  const h = html([etapas[3]]);
  assert.ok(h.includes('<span aria-hidden="true"> · </span>'));
  assert.ok(!h.replace(/<span aria-hidden="true">[^<]*<\/span>/g, "").includes("·"), "nenhum · fora dos spans ocultos");
});
test("etapa de IA degradada mostra 'texto padrão, sem IA'; as demais não (Req 23.3)", () => {
  assert.ok(html().includes("texto padrão, sem IA"));
  assert.ok(!html(etapas.slice(0, 3)).includes("texto padrão, sem IA"));
  const itens = html().split("<li ").slice(1);
  assert.deepEqual(itens.map((i) => i.includes("texto padrão, sem IA")), [false, false, false, true]);
});
test("texto da API não vira marcação", () => {
  const h = html([{ ...etapas[1], motivo: "<img src=x onerror=alert(1)>" }]);
  assert.ok(!h.includes("<img"));
  assert.ok(h.includes("&lt;img"));
});
test("teclado: o controle é um <button> nativo, focável, e o clique (Enter/Espaço) é o único gatilho (Req 23.4)", () => {
  const h = html();
  assert.match(h, /<button [^>]*type="button"/);
  assert.ok(!/tabindex="-1"/.test(h));
  assert.ok(!/<div[^>]*role="button"/.test(h));
});
test("Card montado pelas telas usa o componente (Req 23.1)", () => {
  const h = paraHtml(trilhaDoCard({ card_id: "c-9", trilha: etapas }));
  assert.ok(h.includes('data-trilha="c-9"') && h.includes("<ol "));
});

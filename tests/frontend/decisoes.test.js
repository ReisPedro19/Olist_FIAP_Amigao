// Testes das tarefas fe 4.9 e fe 4.11 (FE Req 23.6, 23.7). Foco visível e axe em navegador real: axe/telas-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { alternarDecisoes, casasRecebidas, decisoes, ligarDecisoes, textoDoValor } from "../../Prototipo/components/decisoes.js";
import { card, avisoDadoSensivel, transparenciaDoCard } from "../../Prototipo/components/card.js";
import { cardAmigao, cardCaso, cardDoRelatorio, cardMensagem, cardOportunidade } from "../../Prototipo/views/_cards.js";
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

// ---- Tarefa fe 4.11 (FE Req 23.6, 23.7): exibição exata de `decisoes` e aviso de dado sensível ----
// Os textos esperados são montados aqui a partir do valor recebido (agrupamento de milhar e vírgula feitos à
// mão, sem `formatarNumero`), para o teste não repetir a implementação. Critérios, não Properties F do design.
const RUNS = { numRuns: 200 };
const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const agrupar = (inteiro) => inteiro.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
/** "1234.5" → "1.234,5"; "-0.16" → "-0,16". Mesmas casas do texto recebido. */
const esperadoDoDecimal = (s) => {
  const neg = s.startsWith("-");
  const [i, f] = (neg ? s.slice(1) : s).split(".");
  return `${neg ? "-" : ""}${agrupar(i)}${f ? `,${f}` : ""}`;
};
/** Decimal como a API o manda: texto canônico do número (sem zero à direita, sem notação científica). */
const decimalArb = fc
  .tuple(fc.boolean(), fc.integer({ min: 0, max: 9_999_999 }), fc.option(fc.stringMatching(/^[0-9]{0,5}[1-9]$/), { nil: null }))
  .map(([neg, i, f]) => `${neg && (i > 0 || f) ? "-" : ""}${i}${f ? `.${f}` : ""}`)
  .filter((s) => String(Number(s)) === s);
const campos = (h, campo) => [...h.matchAll(new RegExp(`data-campo="${campo}">([^<]*)<`, "g"))].map((m) => m[1]);
const regrasDoHtml = (h) => [...h.matchAll(/<li class="decisoes__item" data-regra="([^"]*)"/g)].map((m) => m[1]);
const REGRAS_COMUNS = ["risco_rota", "sinal_pesa", "confianca_agente", "severidade_atraso", "score_risco", "escalonamento", "score_comb", "elegibilidade", "regra_nova_sem_traducao"];
test("decisoes: qualquer número recebido aparece com as mesmas casas, na ordem, sem arredondar nem virar percentual (Req 23.6, 100+ execuções)", () => {
  fc.assert(
    fc.property(
      fc.array(fc.record({ regra: fc.constantFrom(...REGRAS_COMUNS), valor: decimalArb, limiar: decimalArb, resultado: fc.constantFrom("alta", "media", "baixa", "nao_pesa", "escalar") }), { minLength: 1, maxLength: 6 }),
      (brutos) => {
        const itens = brutos.map((b) => ({ ...b, valor: Number(b.valor), limiar: Number(b.limiar) }));
        const h = html(itens);
        assert.deepEqual(regrasDoHtml(h), itens.map((i) => i.regra), "um item por decisão, na ordem recebida");
        assert.deepEqual(campos(h, "valor"), brutos.map((b) => `valor medido: ${esperadoDoDecimal(b.valor)}`));
        assert.deepEqual(campos(h, "limiar"), brutos.map((b) => ` · limiar: ${esperadoDoDecimal(b.limiar)}`));
        assert.ok(!h.includes("%"), "proporção não vira percentual");
      },
    ),
    RUNS,
  );
});
const quatroCasas = (k) => `${Math.floor(k / 10000)},${String(k % 10000).padStart(4, "0")}`;
test("decisoes: fatores do score do Mercado mostram nota, peso e contribuição recebidos, a 4 casas, sem recalcular a contribuição (Req 23.6, 100+ execuções)", () => {
  const dezMil = fc.integer({ min: 0, max: 10000 });
  fc.assert(
    fc.property(fc.uniqueArray(fc.constantFrom("score_demanda", "score_espaco", "score_concorrencia"), { minLength: 1, maxLength: 3 }), fc.array(fc.tuple(dezMil, dezMil, dezMil), { minLength: 3, maxLength: 3 }), (regras, ks) => {
      // A contribuição é gerada sem relação com nota × peso: o Painel tem de mostrar a recebida.
      const itens = regras.map((regra, i) => {
        const [nota, peso, contrib] = ks[i];
        return { regra, valor: nota / 10000, limiar: peso / 10000, resultado: (contrib / 10000).toFixed(4) };
      });
      const h = html(itens);
      assert.deepEqual(regrasDoHtml(h), regras);
      assert.deepEqual(campos(h, "valor"), regras.map((_, i) => `nota (0 a 1): ${quatroCasas(ks[i][0])}`));
      assert.deepEqual(campos(h, "limiar"), regras.map((_, i) => ` · peso: ${quatroCasas(ks[i][1])}`));
      assert.deepEqual(campos(h, "resultado"), regras.map((_, i) => ` · contribuição: ${quatroCasas(ks[i][2])}`));
    }),
    RUNS,
  );
});
/** Texto esperado de valor/limiar de um item recebido, montado sem o código do Painel. */
function esperadoDoItem(d) {
  const fator = ["score_demanda", "score_espaco", "score_concorrencia"].includes(d.regra);
  const num = (v) => (fator ? v.toFixed(4).replace(".", ",") : esperadoDoDecimal(String(v)));
  const texto = (v) => (v === null ? "não se aplica" : typeof v === "number" ? num(v) : { termo_critico: "termo crítico" }[v] ?? v);
  const r = fator ? { valor: "nota (0 a 1)", limiar: "peso", resultado: "contribuição" } : { valor: "valor medido", limiar: "limiar", resultado: "resultado" };
  return {
    valor: `${r.valor}: ${texto(d.valor)}`,
    limiar: ` · ${r.limiar}: ${texto(d.limiar)}`,
    resultado: fator ? ` · ${r.resultado}: ${d.resultado.replace(".", ",")}` : null,
  };
}
/** Desenha cada Card do exemplo com a função da tela dele. */
function desenharDoExemplo(c) {
  const ctx = { checks: new Map(), textoEditado: null };
  const f = { amigao: cardAmigao, review_caso: cardCaso, mercado_oportunidade: cardOportunidade, reativacao_mensagem: cardMensagem }[c.tipo];
  return paraHtml(f(c, ctx));
}
const CARDS_DO_EXEMPLO = [...DADOS.cards, ...DADOS.relatorio_semanal.conteudo.oportunidades.map((c) => ({ ...c, _relatorio: true }))];
const desenhar = (c) => (c._relatorio ? paraHtml(cardDoRelatorio(c)) : desenharDoExemplo(c));
test("telas: cada Card do exemplo mostra exatamente as decisões recebidas, inclusive os fatores do Mercado (Req 23.6)", () => {
  let comFator = 0;
  for (const c of CARDS_DO_EXEMPLO) {
    const h = desenhar(c);
    const itens = c.decisoes ?? [];
    assert.deepEqual(regrasDoHtml(h), itens.map((d) => d.regra), c.card_id);
    if (itens.length === 0) assert.ok(!h.includes("por que esta decisão"), `${c.card_id}: sem decisões, sem botão`);
    const esperados = itens.map(esperadoDoItem);
    assert.deepEqual(campos(h, "valor"), esperados.map((e) => e.valor), c.card_id);
    assert.deepEqual(campos(h, "limiar"), esperados.map((e) => e.limiar), c.card_id);
    esperados.forEach((e, i) => {
      if (e.resultado) {
        comFator++;
        assert.equal(campos(h, "resultado")[i], e.resultado, `${c.card_id}: ${itens[i].regra}`);
      }
    });
  }
  assert.ok(comFator >= 30, "os 10 Cards do Mercado (lista e relatório) têm 3 fatores cada");
  // Exemplo concreto do Card do topo: 0.4981 × 0.3 = 0.14943, e a tela mostra a contribuição recebida.
  const h = desenhar(DADOS.cards.find((c) => c.card_id === "card-mercado-0001"));
  assert.ok(h.includes(">nota (0 a 1): 0,4981<") && h.includes("> · peso: 0,3000<") && h.includes("> · contribuição: 0,1494<"));
  assert.ok(!h.includes("0,14943"));
});
test("telas: o aviso de dado sensível aparece só nos Cards com dado_sensivel verdadeiro (Req 23.7)", () => {
  const vistos = { true: 0, outro: 0 };
  for (const c of CARDS_DO_EXEMPLO) {
    const tem = desenhar(c).includes(AVISO);
    assert.equal(tem, c.dado_sensivel === true, c.card_id);
    vistos[c.dado_sensivel === true ? "true" : "outro"]++;
  }
  assert.ok(vistos.true > 0 && vistos.outro > 0, "o exemplo tem os dois casos");
});
test("telas: qualquer valor de dado_sensivel diferente de true não mostra o aviso (Req 23.7, 100+ execuções)", () => {
  const base = DADOS.cards.find((c) => c.card_id === "card-review-0001");
  fc.assert(
    fc.property(fc.oneof(fc.constant(true), fc.anything()), fc.boolean(), (valor, ausente) => {
      const c = structuredClone(base);
      if (ausente) delete c.dado_sensivel;
      else c.dado_sensivel = valor;
      const h = desenharDoExemplo(c);
      const esperado = !ausente && valor === true;
      assert.equal(h.includes(AVISO), esperado);
      assert.equal((h.match(/data-aviso="dado-sensivel"/g) ?? []).length, esperado ? 1 : 0);
    }),
    RUNS,
  );
});

// Testes da tarefa fe 5.4 (FE Req 20.6): gráfico de barras com alternativa textual em tabela.
// Propriedades com fast-check (200 execuções). O FE design não numera propriedade para o Req 20.6,
// por isso os nomes citam o requisito. Axe, larguras e teclado estão em axe/catalogo-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { graficoDeBarras, proporcoes } from "../../Prototipo/components/grafico.js";
import { GRAFICO } from "../../Prototipo/i18n/pt-BR.js";

const RUNS = { numRuns: 200 };
const ler = (c) => readFileSync(new URL(`../../Prototipo/${c}`, import.meta.url), "utf8");
const escapar = (t) => String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const base = { id: "g", titulo: "Vendas por categoria", rotuloCategoria: "Categoria", rotuloValor: "Vendas" };

// Qualquer texto, inclusive marcação, para provar que nada vira HTML.
const textoArb = fc.string({ minLength: 1, maxLength: 40 });
const valorArb = fc.oneof(fc.constant(0), fc.integer({ min: 0, max: 1_000_000 }), fc.double({ min: 0, max: 1e9, noNaN: true, noDefaultInfinity: true }));
const dadosArb = fc
  .uniqueArray(fc.record({ id: fc.stringMatching(/^[a-z][a-z0-9-]{0,11}$/), rotulo: textoArb, valor: valorArb, valorFormatado: fc.option(textoArb, { nil: undefined }) }), { selector: (d) => d.id, minLength: 1, maxLength: 12 });

const barrasDe = (h) => [...h.matchAll(/<li class="grafico__item" data-item="([^"]*)"><span class="grafico__rotulo">([^<]*)<\/span>[\s\S]*?data-proporcao="([^"]*)"[\s\S]*?<span class="grafico__valor">([^<]*)<\/span><\/li>/g)].map((m) => ({ id: m[1], rotulo: m[2], proporcao: Number(m[3]), valor: m[4] }));
const linhasDe = (h) => [...h.matchAll(/<tr role="row" data-linha="([^"]*)"><th[^>]*>([^<]*)<\/th><td[^>]*>([^<]*)<\/td><\/tr>/g)].map((m) => ({ id: m[1], rotulo: m[2], valor: m[3] }));

test("Feature: olist-frontend-identidade-visual, Req 20.6: todo gráfico traz uma linha de tabela por barra, na mesma ordem e com o mesmo texto", () => {
  fc.assert(
    fc.property(dadosArb, (dados) => {
      const h = paraHtml(graficoDeBarras({ ...base, dados }));
      const barras = barrasDe(h);
      const linhas = linhasDe(h);
      assert.equal(barras.length, dados.length);
      assert.deepEqual(linhas, barras.map(({ id, rotulo, valor }) => ({ id, rotulo, valor })));
      dados.forEach((d, i) => {
        assert.equal(barras[i].id, d.id);
        assert.equal(barras[i].rotulo, escapar(d.rotulo));
        if (d.valorFormatado !== undefined) assert.equal(barras[i].valor, escapar(d.valorFormatado));
      });
      assert.ok(h.includes('<caption class="tabela__legenda">Vendas por categoria</caption>'), "a tabela tem a mesma legenda do gráfico");
      assert.ok(h.includes('<ul class="grafico__barras" aria-hidden="true">'), "as barras ficam fora da árvore de acessibilidade");
      assert.ok(h.includes(`<summary>${GRAFICO.ver_tabela}</summary>`));
      assert.doesNotMatch(h, /<(script|img|iframe)\b/i, "texto com marcação não vira elemento");
    }),
    RUNS,
  );
});

test("Feature: olist-frontend-identidade-visual, Req 20.6: as barras ficam entre 0% e 100%, a maior em 100% e na mesma ordem dos valores", () => {
  fc.assert(
    fc.property(fc.array(valorArb, { minLength: 1, maxLength: 30 }), (valores) => {
      const p = proporcoes(valores);
      assert.equal(p.length, valores.length);
      assert.ok(p.every((x) => x >= 0 && x <= 100));
      const maior = Math.max(...valores);
      if (maior === 0) assert.ok(p.every((x) => x === 0));
      else assert.equal(p[valores.indexOf(maior)], 100);
      for (let i = 0; i < valores.length; i++) for (let j = 0; j < valores.length; j++) if (valores[i] <= valores[j]) assert.ok(p[i] <= p[j], `${valores[i]} <= ${valores[j]}`);
    }),
    RUNS,
  );
});

test("proporcoes: exemplos e entradas inválidas", () => {
  assert.deepEqual(proporcoes([50, 100, 0]), [50, 100, 0]);
  assert.deepEqual(proporcoes([1, 3]), [33.33, 100]);
  assert.deepEqual(proporcoes([0, 0]), [0, 0]);
  assert.deepEqual(proporcoes([]), []);
  for (const ruim of [[-1], [Number.NaN], [Infinity], ["10"], [null]]) assert.throws(() => proporcoes(ruim), RangeError);
  assert.throws(() => proporcoes("x"), TypeError);
});

test("graficoDeBarras: figure nomeado pelo figcaption, tabela recolhida por padrão e aberta quando pedido", () => {
  const dados = [{ id: "a", rotulo: "Cama, mesa e banho", valor: 1280, valorFormatado: "1.280" }, { id: "b", rotulo: "Beleza", valor: 640 }];
  const h = paraHtml(graficoDeBarras({ ...base, dados }));
  assert.ok(h.startsWith('<figure class="grafico" id="g" aria-labelledby="g-titulo"><figcaption class="grafico__titulo" id="g-titulo">Vendas por categoria</figcaption>'));
  assert.ok(h.includes('<details class="grafico__alternativa tela__detalhes">'), "fechada por padrão");
  assert.ok(h.includes('<th scope="col" role="columnheader">Categoria</th><th scope="col" role="columnheader" class="tabela__num">Vendas</th>'));
  assert.ok(h.includes('width="50%"') && h.includes('width="100%" height="100%" data-proporcao="100"'));
  assert.ok(h.includes('<span class="grafico__valor">640</span>'), "sem valorFormatado, usa formatarNumero");
  assert.ok(h.includes('<svg class="grafico__barra" width="100%" height="100%" focusable="false" aria-hidden="true">'));
  assert.ok(paraHtml(graficoDeBarras({ ...base, dados, tabelaAberta: true })).includes('<details class="grafico__alternativa tela__detalhes" open>'));
});

test("graficoDeBarras: sem dados mostra a mensagem e nenhuma barra; parâmetros obrigatórios", () => {
  const h = paraHtml(graficoDeBarras({ ...base, dados: [] }));
  assert.ok(h.includes(`<p class="grafico__vazio">${GRAFICO.sem_dados}</p>`));
  assert.doesNotMatch(h, /grafico__barras|<table/);
  assert.throws(() => graficoDeBarras({ ...base, id: "" }), TypeError);
  assert.throws(() => graficoDeBarras({ ...base, rotuloValor: undefined }), TypeError);
  assert.throws(() => graficoDeBarras({ ...base, dados: "x" }), TypeError);
  assert.throws(() => graficoDeBarras({ ...base, dados: [{ id: "a", rotulo: "A", valor: 1 }, { id: "a", rotulo: "B", valor: 2 }] }), RangeError);
  assert.throws(() => graficoDeBarras({ ...base, dados: [{ id: "a", rotulo: "A", valor: -1 }] }), RangeError);
});

test("grafico.js sem innerHTML e grafico.css só com Tokens_Design (FE Req 1.3)", () => {
  assert.doesNotMatch(ler("components/grafico.js"), /innerHTML|outerHTML|insertAdjacentHTML|\.style\b/);
  const css = ler("components/grafico.css").replace(/\/\*[\s\S]*?\*\//g, "");
  assert.doesNotMatch(css, /#[0-9a-f]{3,8}\b|rgb\(|hsl\(/i, "nenhuma cor literal");
  for (const [, prop, valor] of css.matchAll(/(gap|padding|margin|height|font-size|rx|border-radius|font-weight)\s*:\s*([^;]+);/g)) {
    assert.match(valor, /^(0|var\(--[a-z0-9-]+\)(\s+var\(--[a-z0-9-]+\))?|100%)$/, `${prop}: ${valor}`);
  }
  assert.match(ler("catalogo.html"), /href="components\/grafico\.css"/);
});

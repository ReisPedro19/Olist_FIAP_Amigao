// Testes da tarefa fe 2.7 (FE Req 11.1 a 11.7). Altura das linhas, lado a lado, cabeçalho fixo e
// Cards empilhados estão em axe/lista-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { ITENS_POR_PAGINA, linhaDeLista, lista, listaEDetalhe, paginacao, paginar, precisaPaginar } from "../../Prototipo/components/lista.js";
import { tabela } from "../../Prototipo/components/tabela.js";
const ler = (c) => readFileSync(new URL(`../../Prototipo/${c}`, import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const itens = (n) => Array.from({ length: n }, (_, i) => ({ id: `i${i + 1}`, titulo: `Item ${i + 1}` }));
test("paginar: 20 por página, janela correta e página limitada ao intervalo (Req 11.7)", () => {
  assert.equal(ITENS_POR_PAGINA, 20);
  const j = paginar(itens(45), 3);
  assert.deepEqual([j.pagina, j.totalPaginas, j.total, j.de, j.ate, j.itens.length], [3, 3, 45, 41, 45, 5]);
  assert.deepEqual(paginar(itens(0)), { itens: [], pagina: 1, totalPaginas: 1, total: 0, de: 0, ate: 0 });
  assert.equal(paginar(itens(45), 99).pagina, 3);
  assert.equal(paginar(itens(45), -4).pagina, 1);
  assert.equal(paginar(itens(45), Number.NaN).pagina, 1);
  assert.throws(() => paginar(itens(3), 1, 0), RangeError);
  assert.throws(() => paginar("x"), TypeError);
});
test("paginar: as páginas cobrem todos os itens, sem repetir nem perder, na ordem recebida", () => {
  fc.assert(
    fc.property(fc.integer({ min: 0, max: 130 }), fc.integer({ min: 1, max: 40 }), (n, tamanho) => {
      const todos = itens(n);
      const { totalPaginas } = paginar(todos, 1, tamanho);
      const juntos = [];
      for (let p = 1; p <= totalPaginas; p++) juntos.push(...paginar(todos, p, tamanho).itens);
      return juntos.length === n && juntos.every((x, i) => x === todos[i]);
    }),
    { numRuns: 200 },
  );
});
test("só pagina com mais de 20 itens (Req 11.7)", () => {
  assert.equal(precisaPaginar(20), false);
  assert.equal(precisaPaginar(21), true);
  assert.equal(paginacao({ total: 20 }), null);
  assert.equal(paginacao({ total: 0 }), null);
  const h = paraHtml(paginacao({ total: 87, pagina: 2, substantivo: { singular: "caso", plural: "casos" } }));
  assert.ok(h.includes("Mostrando 21 a 40 de 87 casos") && h.includes("(Página 2 de 5)"));
  assert.ok(h.includes('aria-label="Paginação"') && h.includes("ver anteriores") && h.includes("ver próximos"));
  assert.match(paraHtml(paginacao({ total: 87, pagina: 1 })), /<button[^>]*id="paginacao-anterior"[^>]*disabled/);
  assert.match(paraHtml(paginacao({ total: 87, pagina: 5 })), /<button[^>]*id="paginacao-proxima"[^>]*disabled/);
  assert.ok(paraHtml(paginacao({ total: 25 })).includes("de 25 itens"));
});
test("linha: link ou botão, selecionada com aria-current e classe de realce (Req 11.1, 11.2)", () => {
  const h = paraHtml(linhaDeLista({ id: "c1", titulo: "Entrega atrasada", resumo: "Aguarda resposta", meta: "29/08/2018", href: "#/reviews/c1", selecionado: true }));
  assert.ok(h.includes('<a class="lista__linha lista__linha--selecionada"') && h.includes('aria-current="true"') && h.includes('href="#/reviews/c1"'));
  const b = paraHtml(linhaDeLista({ id: "c1", titulo: "x" }));
  assert.ok(b.includes('<button class="lista__linha" data-item="c1" type="button">') && !b.includes("aria-current"));
  assert.throws(() => linhaDeLista({ titulo: "x" }), TypeError);
});
test("lista: nomeada, uma linha selecionada e links gerados pelo `href` (Req 11.1)", () => {
  const h = paraHtml(lista({ id: "l", rotulo: "Casos abertos", itens: itens(3), selecionadoId: "i2", href: (i) => `#/c/${i.id}` }));
  assert.ok(h.startsWith('<ul class="lista" id="l" aria-label="Casos abertos">'));
  assert.equal((h.match(/aria-current="true"/g) ?? []).length, 1);
  assert.equal((h.match(/<li class="lista__item">/g) ?? []).length, 3);
  assert.ok(h.includes('href="#/c/i3"'));
  assert.throws(() => lista({ itens: [] }), TypeError);
});
test("lista e detalhe: vista, botão de voltar com o rótulo do glossário (Req 11.3, 11.4)", () => {
  const h = paraHtml(listaEDetalhe({ id: "ld", lista: { tag: "ul", attrs: {}, filhos: [] }, detalhe: { tag: "div", attrs: {}, filhos: [] }, vista: "detalhe" }));
  assert.ok(h.includes('data-vista="detalhe"') && h.includes("voltar para a lista") && h.includes("sprite.svg#arrow-left"));
  assert.ok(paraHtml(listaEDetalhe({ lista: { tag: "ul", attrs: {}, filhos: [] } })).includes('data-vista="lista"'));
  assert.throws(() => listaEDetalhe({ vista: "outra" }), RangeError);
});
test("tabela semântica: caption, th scope, primeira coluna como cabeçalho de linha, números à direita (Req 11.5)", () => {
  const h = paraHtml(
    tabela({
      id: "t",
      legenda: "Oportunidades",
      colunas: [{ id: "a", rotulo: "Produto" }, { id: "b", rotulo: "Preço", numerica: true }],
      linhas: [{ id: "l1", celulas: { a: "Cama", b: "R$ 10,00" } }, { id: "l2", celulas: { a: "Mesa", b: 0 } }],
    }),
  );
  assert.ok(h.includes("<caption") && h.includes('scope="col"') && h.includes('<th scope="row" role="rowheader" data-rotulo="Produto">Cama</th>'));
  assert.ok(h.includes('<th scope="col" role="columnheader" class="tabela__num">Preço</th>'));
  assert.ok(h.includes('<td role="cell" data-rotulo="Preço" class="tabela__num">R$ 10,00</td>') && h.includes(">0</td>"), "zero aparece");
  assert.ok(h.includes('tabindex="0"') && h.includes('role="region"') && h.includes("tabela com rolagem"));
  assert.ok(h.includes('role="table"') && h.includes('role="row"') && h.includes('role="rowgroup"'), "papéis explícitos para o modo Card");
  assert.throws(() => tabela({ id: "t", legenda: "x", colunas: [] }), TypeError);
  assert.throws(() => tabela({ id: "t", legenda: "x", colunas: [{ id: "a", rotulo: "A" }, { id: "a", rotulo: "B" }] }), RangeError);
});
test("tabela: cada célula do corpo tem rótulo para o modo Card, em qualquer conteúdo (Req 11.6)", () => {
  fc.assert(
    fc.property(fc.array(fc.string({ minLength: 1, maxLength: 8 }), { minLength: 1, maxLength: 6 }), (valores) => {
      const colunas = valores.map((_, i) => ({ id: `c${i}`, rotulo: `Col ${i}` }));
      const h = paraHtml(tabela({ id: "t", legenda: "L", colunas, linhas: [{ id: "x", celulas: Object.fromEntries(valores.map((v, i) => [`c${i}`, v])) }] }));
      const corpo = h.slice(h.indexOf("<tbody"));
      return (corpo.match(/data-rotulo=/g) ?? []).length === valores.length && !h.includes("<script");
    }),
    { numRuns: 100 },
  );
});
test("texto da API não vira marcação nem o código usa innerHTML", () => {
  const ruim = '<img src=x onerror="alert(1)">';
  const h = paraHtml(lista({ rotulo: ruim, itens: [{ id: "a", titulo: ruim, resumo: ruim, meta: ruim }], href: () => ruim })) + paraHtml(tabela({ id: "t", legenda: ruim, colunas: [{ id: "a", rotulo: ruim }], linhas: [{ id: "l", celulas: { a: ruim } }] }));
  assert.ok(!h.includes("<img"));
  for (const f of ["components/lista.js", "components/tabela.js"]) assert.doesNotMatch(ler(f), /innerHTML|outerHTML|insertAdjacentHTML/, f);
});
test("lista.css e tabela.css: só Tokens_Design, linha de 56 px e quebras de 1024 e 767 px (Req 11.1, 11.3, 11.6)", () => {
  const l = ler("components/lista.css");
  const t = ler("components/tabela.css");
  for (const css of [l, t]) {
    assert.doesNotMatch(css, /#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(/i, "cor literal");
    assert.doesNotMatch(css, /\b\d+(\.\d+)?m?s\b/, "duração literal");
  }
  assert.match(l, /\.lista__linha \{[^}]*min-height: 56px/);
  assert.match(l, /@media \(min-width: 1024px\)/);
  assert.match(t, /@media \(max-width: 767px\)/);
  assert.match(t, /thead th \{[^}]*position: sticky;[^}]*top: 0/);
  assert.match(t, /\.tabela__num \{[^}]*text-align: right/);
});

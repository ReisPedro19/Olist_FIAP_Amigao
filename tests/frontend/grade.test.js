// Testes estáticos da tarefa fe 2.3 (FE Req 17.1 a 17.7). Colunas, centralização, ação fixa e
// rolagem horizontal são conferidas em navegador por axe/grade-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { PONTOS_QUEBRA } from "../../Prototipo/components/layout.js";
const css = readFileSync(new URL("../../Prototipo/theme/layout.css", import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
test("os pontos de quebra são 360, 768, 1024 e 1440 px (Req 17.1)", () => {
  assert.deepEqual(Object.values(PONTOS_QUEBRA), [360, 768, 1024, 1440]);
});
test("as consultas de mídia usam só os pontos de quebra do Painel (Req 17.1)", () => {
  const larguras = new Set([...css.matchAll(/\((?:min|max)-width:\s*(\d+)px\)/g)].map((m) => Number(m[1])));
  const validos = new Set([768, 1024, 1440, 767]); // 767 = "abaixo de 768 px"
  for (const l of larguras) assert.ok(validos.has(l), `largura ${l} px fora dos pontos de quebra`);
  assert.ok(larguras.has(768) && larguras.has(1024) && larguras.has(1440));
});
test("largura máxima de 1280 px, centralizada (Req 17.2)", () => {
  assert.match(css, /--largura-conteudo:\s*1280px/);
  assert.match(css, /max-width:\s*var\(--largura-conteudo\)/);
  assert.match(css, /margin-inline:\s*auto/);
});
test("grade de Cards: 1 coluna, 2 a partir de 768 px e 3 a partir de 1440 px (Req 17.3)", () => {
  const base = /\.grade-cards\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/.exec(css);
  assert.ok(base, "1 coluna por padrão");
  assert.match(css, /@media \(min-width: 768px\)\s*\{\s*\.grade-cards\s*\{[^}]*repeat\(2,/);
  assert.match(css, /@media \(min-width: 1440px\)\s*\{\s*\.grade-cards\s*\{[^}]*repeat\(3,/);
});
test("Amigão: empilhado por padrão e lado a lado a partir de 1024 px (Req 17.4)", () => {
  assert.match(css, /\.grade-amigao\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/);
  assert.match(css, /@media \(min-width: 1024px\)\s*\{\s*\.grade-amigao\s*\{[^}]*repeat\(2,/);
  assert.doesNotMatch(css, /\border\s*:/, "a ordem do DOM (formulário primeiro) não é trocada por CSS");
});
test("sem rolagem horizontal: filhos da grade encolhem e quebram texto longo (Req 17.5)", () => {
  assert.match(css, /\.grade-cards > \*[\s\S]*?min-width:\s*0[\s\S]*?overflow-wrap:\s*anywhere/);
  assert.doesNotMatch(css, /overflow-x:\s*(scroll|auto)/);
});
test("ação fixa na base abaixo de 768 px, com espaço reservado, e sem altura em vh (Req 17.6, 17.7)", () => {
  assert.match(css, /@media \(max-width: 767px\)\s*\{\s*\.acao-fixa\s*\{[^}]*position:\s*fixed/);
  assert.match(css, /main:has\(\.acao-fixa\)[^}]*padding-bottom/);
  assert.doesNotMatch(css, /\b\d+vh\b/);
  assert.match(css, /orientation:\s*landscape/);
});
test("theme/layout.css só usa Tokens_Design: sem cor nem duração literal (FE Req 1.3)", () => {
  assert.doesNotMatch(css, /#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(/i, "cor literal");
  assert.doesNotMatch(css, /\b\d+(\.\d+)?m?s\b/, "duração literal");
});

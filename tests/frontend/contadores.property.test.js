// Teste de propriedade dos contadores da tela (tarefa 17.3; Req 41.6, 43.3, 43.4).
// Runner: `node --test` com fast-check, 100 execuções por propriedade.
//
// A contagem de frases é conferida contra `tests/frontend/contadores.referencia.json`, gerada com
// `contar_frases` do back-end (`olist/llm/guardrails.py`). Assim o `npm test` não roda Python.
// `tests/contrato/test_contadores_referencia.py` confirma que a fixture continua igual ao back-end.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { contarCaracteres, contarFrases, estadoDoContador } from "../../Prototipo/components/formulario.js";

const TABELA = JSON.parse(readFileSync(new URL("./contadores.referencia.json", import.meta.url), "utf8"));

// Divergência conhecida (registrada na entrega da 17.3, dono dev-frontend): `\s` do JS e `\s` do Python (str) não
// cobrem os mesmos espaços. Só o JS trata U+FEFF como espaço; só o Python trata U+0085 e U+001C como espaço.
// Em `formulario.js:70` e `guardrails.py:190`. Os textos abaixo ficam fora da igualdade e o teste exige que ainda
// divirjam: quando alguém alinhar os dois lados, ele falha e a lista deve ser esvaziada.
const DIVERGENCIAS_CONHECIDAS = new Set(["Um.\ufeffDois", "Um.\x85Dois", "Um.\x1cDois"]);
const REFERENCIA = TABELA.filter(({ texto }) => !DIVERGENCIAS_CONHECIDAS.has(texto));

const LIMITE_CARACTERES = 300;
const LIMITE_FRASES = 4;

// Fragmentos com abreviação, reticências, número com ponto, sigla sem espaço, emoji e acento.
const fragmento = fc.constantFrom("Olá", "Dr. Silva chegou", "Aguardo… e confirmo", "Custa R$ 1.234,50 hoje", "v1.2.3", "www.olist.com", "ok", "😀 ótimo", "Ele disse?!", "Fim...");
const separador = fc.constantFrom(" ", ". ", "! ", "? ", "… ", "...", "\n", ".\n", ". \n\n", ".", "  ", "\t", ", ");
const textoComPontuacao = fc
  .array(fc.tuple(fragmento, separador), { maxLength: 12 })
  .map((partes) => partes.map(([f, s]) => f + s).join(""));
const textoLivre = fc.oneof(fc.string({ unit: "grapheme", maxLength: 400 }), fc.string({ unit: "binary", maxLength: 400 }), textoComPontuacao);

// Feature: olist-ai-agents-marketplace, Property 57: Contadores de frases e caracteres
test("Feature: olist-ai-agents-marketplace, Property 57: contarCaracteres devolve o número de caracteres Unicode do texto", () => {
  fc.assert(
    fc.property(textoLivre, (texto) => {
      // Um emoji fora do plano básico vale 1 caractere, não 2 unidades UTF-16.
      assert.equal(contarCaracteres(texto), Array.from(texto).length);
      // Mesmo número que os pontos de código contados um a um (len() do Python).
      assert.equal(contarCaracteres(texto), [...texto].reduce((n) => n + 1, 0));
    }),
    { numRuns: 100 },
  );
  assert.equal(contarCaracteres("😀"), 1);
  assert.equal(contarCaracteres("ação"), 4);
  assert.equal(contarCaracteres(""), 0);
  assert.equal(contarCaracteres(null), 0);
});

// Feature: olist-ai-agents-marketplace, Property 57: Contadores de frases e caracteres
test("Feature: olist-ai-agents-marketplace, Property 57: o excesso de caracteres vale exatamente quando passa de 300", () => {
  fc.assert(
    fc.property(fc.integer({ min: 0, max: 600 }), fc.constantFrom("a", "ã", "😀", "ç"), (n, c) => {
      const e = estadoDoContador({ texto: c.repeat(n), limite: LIMITE_CARACTERES, tipo: "caracteres" });
      assert.equal(e.usado, n);
      assert.equal(e.excedido, n > LIMITE_CARACTERES);
      assert.equal(e.atingido, n >= LIMITE_CARACTERES);
    }),
    { numRuns: 100 },
  );
  for (const [n, excedido] of [[299, false], [300, false], [301, true]]) {
    assert.equal(estadoDoContador({ texto: "x".repeat(n), limite: LIMITE_CARACTERES }).excedido, excedido, `${n} caracteres`);
  }
});

// Feature: olist-ai-agents-marketplace, Property 57: Contadores de frases e caracteres
test("Feature: olist-ai-agents-marketplace, Property 57: contarFrases devolve o mesmo número do back-end (contar_frases)", () => {
  assert.ok(REFERENCIA.length >= 1000, "a fixture de referência deve ter ao menos 1000 casos");
  fc.assert(
    fc.property(fc.constantFrom(...REFERENCIA), ({ texto, frases }) => {
      assert.equal(contarFrases(texto), frases, JSON.stringify(texto));
    }),
    { numRuns: 100 },
  );
});

// Complementa o teste acima: a tabela inteira, não só uma amostra de 100, bate com o back-end.
test("divergência conhecida: espaços exóticos em `\\s` separam frases de forma diferente no JS e no Python", () => {
  const divergentes = TABELA.filter(({ texto, frases }) => contarFrases(texto) !== frases).map(({ texto }) => texto);
  assert.deepEqual(new Set(divergentes), DIVERGENCIAS_CONHECIDAS);
});

test("Feature: olist-ai-agents-marketplace, Property 57: toda a tabela de referência do back-end bate com contarFrases", () => {
  const divergentes = REFERENCIA.filter(({ texto, frases }) => contarFrases(texto) !== frases).map(({ texto, frases }) => ({ texto, python: frases, js: contarFrases(texto) }));
  assert.deepEqual(divergentes, []);
});

// Feature: olist-ai-agents-marketplace, Property 57: Contadores de frases e caracteres
test("Feature: olist-ai-agents-marketplace, Property 57: o excesso de frases vale exatamente quando passa de 4", () => {
  fc.assert(
    fc.property(fc.array(fc.constantFrom("Olá.", "Tudo bem?", "Sim!", "Claro…", "Dr. Silva chegou."), { maxLength: 8 }), (frases) => {
      const texto = frases.join(" ");
      const e = estadoDoContador({ texto, limite: LIMITE_FRASES, tipo: "frases" });
      assert.equal(e.usado, contarFrases(texto));
      assert.equal(e.excedido, e.usado > LIMITE_FRASES);
      assert.equal(e.atingido, e.usado >= LIMITE_FRASES);
    }),
    { numRuns: 100 },
  );
});

// Feature: olist-ai-agents-marketplace, Property 57: Contadores de frases e caracteres
test("Feature: olist-ai-agents-marketplace, Property 57: n frases separadas por espaço e quebra de linha contam n", () => {
  fc.assert(
    fc.property(fc.array(fc.stringMatching(/^[A-Za-zÀ-ú]{1,12}$/), { minLength: 1, maxLength: 10 }), fc.constantFrom(". ", "! ", "? ", "… ", ".\n", "\n"), (palavras, sep) => {
      const texto = palavras.join(sep);
      assert.equal(contarFrases(texto), palavras.length);
    }),
    { numRuns: 100 },
  );
});

test("exemplos de borda: abreviação, reticências, quebra de linha e ponto sem espaço", () => {
  assert.equal(contarFrases(""), 0);
  assert.equal(contarFrases("   \n  "), 0);
  assert.equal(contarFrases("Olá. Tudo bem? Sim! Claro… Certo."), 5);
  assert.equal(contarFrases("Dr.Silva chegou.Ele sentou."), 1); // ponto sem espaço não separa
  assert.equal(contarFrases("Preço de R$ 1.234,50 e frete de 12.5."), 1); // ponto dentro de número
  assert.equal(contarFrases("Aguardando...Resposta"), 1);
  assert.equal(contarFrases("Linha um\nLinha dois\n\nLinha três"), 3);
});

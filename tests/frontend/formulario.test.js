// Testes da tarefa fe 2.6 (FE Req 10.1 a 10.9). Foco, lista com busca, resumo de erros e região
// dinâmica estão em axe/formulario-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { formatarNumero } from "../../Prototipo/lib/formatacao.js";
import { ERROS_CAMPO } from "../../Prototipo/i18n/pt-BR.js";
import {
  UNIDADES,
  campo,
  contarCaracteres,
  contarFrases,
  erroDoCampo,
  estadoDoContador,
  filtrarOpcoes,
  lerCampoNumerico,
  mensagemDoMotivo,
  normalizar,
  opcaoExata,
  resumoDeErros,
} from "../../Prototipo/components/formulario.js";
const html = (o) => paraHtml(campo(o));
const ufs = [
  { valor: "SP", rotulo: "São Paulo" },
  { valor: "RS", rotulo: "Rio Grande do Sul" },
  { valor: "RN", rotulo: "Rio Grande do Norte" },
  { valor: "RJ", rotulo: "Rio de Janeiro" },
  { valor: "PR", rotulo: "Paraná" },
];
test("rótulo visível ligado ao campo, sem placeholder como rótulo (Req 10.1)", () => {
  const h = html({ id: "preco", rotulo: "Preço", tipo: "numero" });
  assert.ok(h.includes('<label class="campo__rotulo" for="preco">Preço</label>'));
  assert.ok(!h.includes("placeholder"));
  assert.ok(h.indexOf("<label") < h.indexOf("<input"));
  assert.throws(() => campo({ id: "x" }), TypeError);
});
test('obrigatório em texto "(obrigatório)" e aria-required (Req 10.3)', () => {
  const h = html({ id: "a", rotulo: "Peso", obrigatorio: true });
  assert.ok(h.includes("(obrigatório)") && h.includes('aria-required="true"'));
  assert.ok(!html({ id: "a", rotulo: "Peso" }).includes("(obrigatório)"));
});
test('unidades: "R$" no preço, "g" no peso e "cm" nas dimensões, ligadas por aria-describedby (Req 10.4)', () => {
  assert.deepEqual({ ...UNIDADES }, { preco: "R$", peso: "g", dimensao: "cm" });
  for (const u of Object.values(UNIDADES)) {
    const h = html({ id: "n", rotulo: "N", tipo: "numero", unidade: u });
    assert.ok(h.includes(`<span class="${u === "R$" ? "campo__unidade campo__unidade--antes" : "campo__unidade"}" id="n-unidade">${u}</span>`), u);
    assert.ok(h.includes('aria-describedby="n-unidade"'));
  }
  const h = html({ id: "n", rotulo: "N", tipo: "numero", unidade: "R$" });
  assert.ok(h.indexOf("n-unidade") < h.indexOf("<input"), "R$ vem antes");
  assert.throws(() => campo({ id: "n", rotulo: "N", unidade: "g" }), TypeError);
});
test("campo numérico usa teclado decimal e texto, para aceitar vírgula (Req 10.8)", () => {
  const h = html({ id: "n", rotulo: "N", tipo: "numero" });
  assert.ok(h.includes('inputmode="decimal"') && h.includes('type="text"'));
  assert.ok(!h.includes('type="number"'));
});
test("lerCampoNumerico aceita vírgula decimal e milhar com ponto (Req 10.8)", () => {
  assert.deepEqual(lerCampoNumerico("12,5"), { valor: 12.5 });
  assert.deepEqual(lerCampoNumerico("1.234,56"), { valor: 1234.56 });
  assert.deepEqual(lerCampoNumerico(" 850 "), { valor: 850 });
  assert.deepEqual(lerCampoNumerico("", { obrigatorio: true }), { erro: "obrigatorio" });
  assert.deepEqual(lerCampoNumerico(""), { valor: null });
  assert.deepEqual(lerCampoNumerico("abc"), { erro: "numero_invalido" });
  assert.deepEqual(lerCampoNumerico("12.5"), { erro: "numero_invalido" }, "ponto decimal não é aceito em pt-BR");
  fc.assert(
    fc.property(fc.integer({ min: 0, max: 10_000_000 }), fc.integer({ min: 0, max: 99 }), (i, c) => {
      const v = (i * 100 + c) / 100; // divisão única: igual a Number("i.cc"), sem erro de soma
      const texto = formatarNumero(v, 2);
      return lerCampoNumerico(texto).valor === v;
    }),
    { numRuns: 200 },
  );
});
test("busca por texto na lista: sem acento, sem caixa e começa-por primeiro (Req 10.5)", () => {
  assert.equal(normalizar("  São Paulo "), "sao paulo");
  assert.deepEqual(filtrarOpcoes(ufs, "").map((o) => o.valor), ["SP", "RS", "RN", "RJ", "PR"]);
  assert.deepEqual(filtrarOpcoes(ufs, "SAO").map((o) => o.valor), ["SP"]);
  assert.deepEqual(filtrarOpcoes(ufs, "rio gr").map((o) => o.valor), ["RS", "RN"]);
  assert.deepEqual(filtrarOpcoes(ufs, "do").map((o) => o.valor), ["RS", "RN"]); // só "contém"
  assert.deepEqual(filtrarOpcoes(ufs, "rj").map((o) => o.valor), ["RJ"]); // pelo valor
  assert.deepEqual(filtrarOpcoes(ufs, "zzz"), []);
  assert.equal(opcaoExata(ufs, "paraná")?.valor, "PR");
  assert.equal(opcaoExata(ufs, "para"), undefined);
  fc.assert(
    fc.property(fc.string({ maxLength: 8 }), (q) => {
      const r = filtrarOpcoes(ufs, q);
      return r.every((o) => ufs.includes(o)) && new Set(r).size === r.length && (normalizar(q) !== "" || r.length === ufs.length);
    }),
    { numRuns: 200 },
  );
});
test("seleção renderiza combobox com lista, opção atual e dica de busca (Req 10.5)", () => {
  const h = html({ id: "uf", rotulo: "UF do vendedor", tipo: "selecao", opcoes: ufs, valor: "RS" });
  assert.ok(h.includes('role="combobox"') && h.includes('aria-autocomplete="list"') && h.includes('aria-controls="uf-lista"'));
  assert.ok(h.includes('role="listbox"') && (h.match(/role="option"/g) ?? []).length === 5);
  assert.ok(h.includes('value="Rio Grande do Sul"') && h.includes('data-valor="RS"'));
  assert.ok(h.includes("Digite para buscar na lista."));
  assert.throws(() => campo({ id: "uf", rotulo: "UF", tipo: "selecao" }), TypeError);
});
test("erro abaixo do campo com ícone, texto e aria-describedby (Req 10.6)", () => {
  const h = html({ id: "preco", rotulo: "Preço", tipo: "numero", unidade: "R$", erro: ERROS_CAMPO.preco_nao_positivo });
  assert.ok(h.includes('<p class="campo__erro" id="preco-erro">'));
  assert.ok(h.includes("Informe um preço maior que zero."));
  assert.ok(h.includes('aria-invalid="true"') && h.includes('aria-describedby="preco-unidade preco-erro"'));
  assert.ok(h.indexOf("preco-erro") > h.indexOf("<input"), "erro depois do campo");
  assert.ok(paraHtml(erroDoCampo({ id: "a", mensagem: "x" })).includes("#circle-x"));
  assert.ok(!html({ id: "a", rotulo: "A" }).includes("aria-invalid"));
});
test("motivos de erro viram os textos do glossário; motivo desconhecido tem texto genérico", () => {
  for (const m of Object.keys(ERROS_CAMPO)) assert.equal(mensagemDoMotivo(m), ERROS_CAMPO[m]);
  assert.match(mensagemDoMotivo("motivo_novo"), /incorretos/);
});
test("resumo de erros com um link por campo e a contagem (Req 10.7)", () => {
  const erros = [
    { id: "preco", rotulo: "Preço", mensagem: "Preencha este campo." },
    { id: "peso", rotulo: "Peso", mensagem: "Informe um número, como 12,5." },
  ];
  const h = paraHtml(resumoDeErros({ erros }));
  assert.ok(h.includes('role="alert"') && h.includes("Corrija 2 campos para continuar."));
  assert.ok(h.includes('<a href="#preco" data-campo="preco">Preço: Preencha este campo.</a>'));
  assert.equal((h.match(/<li>/g) ?? []).length, 2);
});
test("contadores de caracteres e de frases (Req 10.9)", () => {
  assert.equal(contarCaracteres("ação"), 4);
  assert.equal(contarCaracteres("😀a"), 2, "conta caracteres, não unidades UTF-16");
  assert.equal(contarFrases(""), 0);
  assert.equal(contarFrases("Uma frase."), 1);
  assert.equal(contarFrases("Uma. Duas? Três!"), 3);
  assert.equal(contarFrases("Sem ponto final"), 1);
  assert.equal(contarFrases("Reticências... e fim"), 2);
  assert.equal(contarFrases("Valor 1.5 mantém"), 1, "ponto sem espaço não separa frase");
  const e = estadoDoContador({ texto: "abc", limite: 3 });
  assert.deepEqual([e.usado, e.atingido, e.excedido, e.rotulo], [3, true, false, "3 de 3 caracteres"]);
  assert.deepEqual([estadoDoContador({ texto: "abcd", limite: 3 }).excedido, estadoDoContador({ texto: "ab", limite: 3 }).atingido], [true, false]);
  assert.equal(estadoDoContador({ texto: "A. B.", limite: 3, tipo: "frases" }).rotulo, "2 de 3 frases");
  assert.throws(() => estadoDoContador({ limite: 0 }), RangeError);
  assert.throws(() => estadoDoContador({ limite: 3, tipo: "palavras" }), RangeError);
  fc.assert(
    fc.property(fc.string(), fc.integer({ min: 1, max: 50 }), (t, l) => {
      const s = estadoDoContador({ texto: t, limite: l });
      return s.usado === contarCaracteres(t) && s.atingido === s.usado >= l && s.excedido === s.usado > l;
    }),
    { numRuns: 200 },
  );
});
test("contador ao lado do campo e região dinâmica separada, sem falar a cada tecla (Req 10.9)", () => {
  const h = html({ id: "d", rotulo: "Descrição", tipo: "area", valor: "Uma. Duas.", contador: { limite: 3, tipo: "frases" } });
  assert.ok(h.includes('<p class="campo__contador" id="d-contador" data-limite="3" data-contador="frases">2 de 3 frases</p>'));
  assert.ok(h.includes('id="d-aviso" role="status" aria-live="polite"'));
  assert.ok(h.includes("<textarea") && h.includes("aria-describedby=\"d-contador\""));
  assert.ok(!/id="d-contador"[^>]*aria-live/.test(h), "o contador visível não é a região dinâmica");
});
test("texto da API não vira marcação e o código não usa innerHTML", () => {
  const ruim = '<img src=x onerror="alert(1)">';
  const h = html({ id: "a", rotulo: ruim, valor: ruim, dica: ruim, erro: ruim });
  assert.ok(!h.includes("<img"));
  const fonte = readFileSync(new URL("../../Prototipo/components/formulario.js", import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  assert.doesNotMatch(fonte, /innerHTML|outerHTML|insertAdjacentHTML/);
});
test("formulario.css: só Tokens_Design, campo de 44 px, raio de 8 px e borda de campo (Req 10.2)", () => {
  const css = readFileSync(new URL("../../Prototipo/components/formulario.css", import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  assert.doesNotMatch(css, /#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(/i);
  assert.doesNotMatch(css, /\b\d+(\.\d+)?m?s\b/);
  assert.deepEqual([...new Set([...css.matchAll(/:\s*\d+(\.\d+)?px/g)].map((m) => m[0]))], [": 1px"]);
  const controle = /\.campo__controle \{[^}]*\}/.exec(css)[0];
  assert.match(controle, /min-height: var\(--alvo-minimo\)/);
  assert.match(controle, /border: 1px solid var\(--cor-borda-campo\)/);
  assert.match(controle, /border-radius: var\(--raio-sm\)/);
});

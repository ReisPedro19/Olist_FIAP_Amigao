// Testes da tarefa fe 2.6 (FE Req 10.1 a 10.9). Foco, lista com busca, resumo de erros e região
// dinâmica estão em axe/formulario-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { formatarNumero } from "../../Prototipo/lib/formatacao.js";
import { CHECKS_VALIDACAO, ERROS_CAMPO } from "../../Prototipo/i18n/pt-BR.js";
import {
  UNIDADES,
  campo,
  contarCaracteres,
  contarFrases,
  erroDeTexto,
  erroDoCampo,
  ligarFormulario,
  limparErroDoCampo,
  mostrarErroDeTexto,
  lerCampoPreco,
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
  // Aviso da região dinâmica: no limite, "atingido"; acima, "passou" (WCAG 4.1.3; Req 43.4).
  assert.equal(e.aviso, "Limite de caracteres atingido.");
  assert.equal(estadoDoContador({ texto: "abcd", limite: 3 }).aviso, "Você passou do limite de caracteres. Reduza o texto.");
  assert.equal(estadoDoContador({ texto: "A. B. C. D.", limite: 3, tipo: "frases" }).aviso, "Você passou do limite de frases. Reduza o texto.");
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

// ---- 14.6 (A-03): erro no próprio campo com aria-invalid e aria-describedby (Req 40.3, 37.7) ----
const atributo = (h, nome) => new RegExp(`${nome}="([^"]*)"`).exec(h.slice(h.indexOf("<input") >= 0 ? h.indexOf("<input") : h.indexOf("<textarea")))?.[1];
const idsLigados = (h) => (atributo(h, "aria-describedby") ?? "").split(" ").filter(Boolean);
test("com erro: aria-invalid e aria-describedby ligam o campo à mensagem; sem erro, os dois somem (A-03)", () => {
  for (const tipo of ["numero", "texto", "area", "selecao"]) {
    const base = { id: "c", rotulo: "C", tipo, opcoes: ufs, dica: "Apoio." };
    const sem = html(base);
    assert.ok(!sem.includes("aria-invalid"), `${tipo}: sem erro, sem aria-invalid`);
    assert.ok(!idsLigados(sem).includes("c-erro") && !sem.includes('id="c-erro"'), `${tipo}: sem erro, sem mensagem`);
    const com = html({ ...base, erro: "Mensagem do erro." });
    assert.equal(atributo(com, "aria-invalid"), "true", tipo);
    assert.ok(idsLigados(com).includes("c-erro"), `${tipo}: describedby inclui o id do erro`);
  }
});
test("o id ligado existe uma vez só e contém a mensagem; o id é estável por campo (A-03)", () => {
  const h = html({ id: "amigao-preco", rotulo: "Preço", tipo: "numero", unidade: "R$", dica: "Dica.", erro: ERROS_CAMPO.preco_formato });
  for (const id of idsLigados(h)) assert.equal((h.match(new RegExp(`id="${id}"`, "g")) ?? []).length, 1, `${id} existe uma vez`);
  assert.match(h, /id="amigao-preco-erro"[^>]*>.*Digite um valor com vírgula, como 92,50\./);
  assert.equal(html({ id: "amigao-preco", rotulo: "P", tipo: "numero", erro: "x" }).match(/id="[^"]*-erro"/)[0], 'id="amigao-preco-erro"');
  // Dois campos com erro têm ids diferentes.
  assert.notEqual(paraHtml(erroDoCampo({ id: "a", mensagem: "x" })).match(/id="[^"]+"/)[0], paraHtml(erroDoCampo({ id: "b", mensagem: "x" })).match(/id="[^"]+"/)[0]);
});
test("a mensagem não é só cor: tem ícone e texto (A-03)", () => {
  const h = paraHtml(erroDoCampo({ id: "a", mensagem: "Preencha este campo." }));
  assert.ok(h.includes("<svg") && h.includes("Preencha este campo."));
  assert.ok(paraHtml(erroDeTexto({ id: "t", motivos: ["limite_frases"] })).includes("<svg"));
});
test("preço: só o formato é conferido (vírgula, até duas casas); o valor fica com o servidor", () => {
  assert.equal(ERROS_CAMPO.preco_formato, "Digite um valor com vírgula, como 92,50.");
  for (const t of ["92.50", "92,505", "abc", "R$ 92,5x"]) assert.deepEqual(lerCampoPreco(t), { erro: "preco_formato" }, t);
  for (const [t, v] of [["92,50", 92.5], ["92,5", 92.5], ["92", 92], ["1.234,56", 1234.56], ["R$ 92,50", 92.5]]) assert.deepEqual(lerCampoPreco(t), { valor: v }, t);
  assert.deepEqual(lerCampoPreco("0"), { valor: 0 }, "zero passa: quem recusa é o servidor (preco_nao_positivo)");
  assert.deepEqual(lerCampoPreco("-3"), { valor: -3 });
  assert.deepEqual(lerCampoPreco("", { obrigatorio: true }), { erro: "obrigatorio" });
  const campoPreco = html({ id: "p", rotulo: "P", tipo: "numero", formato: "preco" });
  assert.ok(campoPreco.includes('data-formato="preco"'));
  assert.ok(!html({ id: "p", rotulo: "P", tipo: "numero" }).includes("data-formato"));
});
test("texto recusado (VALIDACAO_TEXTO): mesmo mecanismo, um item por check e texto do glossário (A-03)", () => {
  const h = paraHtml(erroDeTexto({ id: "texto-editado", motivos: ["vazamento_pii", "limite_frases", "limite_frases", "codigo_novo"] }));
  assert.ok(h.includes('id="texto-editado-erro"') && h.includes("O texto não passou na revisão automática:"));
  assert.ok(h.includes(CHECKS_VALIDACAO.vazamento_pii) && h.includes(CHECKS_VALIDACAO.limite_frases));
  assert.equal((h.match(/<li>/g) ?? []).length, 3, "check repetido conta uma vez; código novo usa a mensagem geral");
  assert.ok(h.includes("Ajuste os pontos indicados"));
  assert.equal((paraHtml(erroDeTexto({ id: "t" })).match(/<li>/g) ?? []).length, 1, "sem motivos: mensagem geral");
  assert.equal(typeof mostrarErroDeTexto, "function");
  assert.equal(typeof limparErroDoCampo, "function");
});
/** Elementos falsos mínimos (não há jsdom): só o que `ligarFormulario` e `limparErroDoCampo` tocam. */
function formularioFalso({ valor = "", erro = true, formato, obrigatorio = true } = {}) {
  const atrs = new Map();
  if (erro) {
    atrs.set("aria-invalid", "true");
    atrs.set("aria-describedby", "preco-dica preco-erro");
  }
  if (obrigatorio) atrs.set("aria-required", "true");
  const classes = new Set(erro ? ["campo", "campo--invalido"] : ["campo"]);
  const mensagem = { removida: false, remove() { this.removida = true; } };
  const wrapper = { dataset: { tipo: "numero" }, classList: { add: (c) => classes.add(c), remove: (c) => classes.delete(c), contains: (c) => classes.has(c) }, querySelector: (q) => (q === ".campo__erro" ? mensagem : null) };
  const controle = {
    id: "preco", name: "preco", value: valor, dataset: formato ? { formato } : {},
    getAttribute: (n) => atrs.get(n) ?? null,
    setAttribute: (n, v) => atrs.set(n, String(v)),
    removeAttribute: (n) => atrs.delete(n),
    closest: () => wrapper,
    matches: (q) => q === ".campo__controle",
  };
  const ouvintes = {};
  const form = {
    setAttribute() {},
    addEventListener: (t, fn) => (ouvintes[t] = fn),
    removeEventListener: (t) => delete ouvintes[t],
    querySelector: () => null,
    querySelectorAll(q) {
      if (q === ".campo__controle") return [controle];
      if (q === '.campo__controle[aria-invalid="true"]') return atrs.get("aria-invalid") === "true" ? [controle] : [];
      if (q === ".campo--invalido .campo__controle") return classes.has("campo--invalido") ? [controle] : [];
      return [];
    },
  };
  return { form, controle, wrapper, mensagem, classes, atrs, ouvintes };
}
test("o erro some depois da correção: input no campo tira aria-invalid, aria-describedby do erro e a mensagem (A-03, Req 14.6)", () => {
  const f = formularioFalso();
  ligarFormulario({}, f.form);
  f.ouvintes.input({ target: f.controle });
  assert.equal(f.atrs.has("aria-invalid"), false);
  assert.equal(f.atrs.get("aria-describedby"), "preco-dica", "a dica fica; só o id do erro sai");
  assert.equal(f.mensagem.removida, true);
  assert.equal(f.classes.has("campo--invalido"), false);
  // Sem outro id em aria-describedby, o atributo some por inteiro.
  const g = formularioFalso();
  g.atrs.set("aria-describedby", "preco-erro");
  ligarFormulario({}, g.form);
  g.ouvintes.input({ target: g.controle });
  assert.equal(g.atrs.has("aria-describedby"), false);
  // Campo sem erro: input não mexe em nada.
  const h = formularioFalso({ erro: false });
  ligarFormulario({}, h.form);
  h.ouvintes.input({ target: h.controle });
  assert.equal(h.mensagem.removida, false);
});
test("preço digitado como 1.234,5 passa na conferência do envio e é lido como 1234,5 (Req 14.6)", () => {
  assert.deepEqual(lerCampoPreco("1.234,5"), { valor: 1234.5 });
  const f = formularioFalso({ valor: "1.234,5", erro: false, formato: "preco" });
  let enviados = null;
  ligarFormulario({}, f.form, { aoEnviar: (v) => (enviados = v) });
  f.ouvintes.submit({ preventDefault() {} });
  assert.deepEqual(enviados, { preco: "1.234,5" }, "sem erro de formato, o envio segue");
  assert.deepEqual(lerCampoPreco(enviados.preco), { valor: 1234.5 });
});
// Fora deste arquivo: a ligação do formato do preço ao campo da tela do Amigão e o foco/região dinâmica
// estão em axe/formulario-navegador.mjs e axe/telas-navegador.mjs (navegador real).

// Testes de exemplo da tarefa fe 2.12 (FE Req 7.1, 7.2, 7.4 a 7.9). Estados que dependem
// de navegador (hover, foco, largura, bloqueio de clique) estão em axe/botao-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { ACOES, CONTROLES } from "../../Prototipo/i18n/pt-BR.js";
import { VARIANTES, botao, problemasDoRotulo } from "../../Prototipo/components/botao.js";

const html = (o) => paraHtml(botao(o));

test("as quatro variantes geram a classe própria e type=button (Req 7.1, 7.2)", () => {
  assert.deepEqual([...VARIANTES], ["primario", "secundario", "terciario", "destrutivo"]);
  for (const variante of VARIANTES) {
    const h = html({ rotulo: "aprovar resposta", variante });
    assert.match(h, new RegExp(`^<button class="botao botao--${variante}" type="button">`));
    assert.ok(h.includes('<span class="botao__rotulo">aprovar resposta</span>'));
  }
  assert.throws(() => botao({ rotulo: "aprovar resposta", variante: "perigo" }), RangeError);
});

test("todo rótulo de ação do glossário passa na regra do Req 7.4", () => {
  for (const [nome, a] of Object.entries(ACOES)) {
    assert.deepEqual(problemasDoRotulo(a.rotulo), [], `${nome}: ${a.rotulo}`);
    for (const r of Object.values(a.contexto ?? {})) assert.deepEqual(problemasDoRotulo(r), [], r);
    if (a.rotuloAcessivel) assert.deepEqual(problemasDoRotulo(a.rotuloAcessivel), [], a.rotuloAcessivel);
  }
});

test("rótulo fora do padrão é recusado (Req 7.4)", () => {
  assert.ok(problemasDoRotulo("Aprovar resposta").length > 0); // maiúscula
  assert.ok(problemasDoRotulo("aprovar a resposta do cliente agora").length > 0); // 6 palavras
  assert.ok(problemasDoRotulo("resposta").length > 0); // não é verbo
  assert.ok(problemasDoRotulo("   ").length > 0);
  assert.deepEqual(problemasDoRotulo("conhecer Reviews + Alertas"), []);
  assert.deepEqual(problemasDoRotulo("útil"), []); // exceção do Req 8.8
  assert.throws(() => botao({ rotulo: "Salvar" }), RangeError);
});

test("propriedade: mais de 4 palavras sempre é recusado e até 4 palavras de verbo é aceito", () => {
  const palavra = fc.stringMatching(/^[a-z]{2,8}$/);
  fc.assert(
    fc.property(fc.array(palavra, { minLength: 5, maxLength: 9 }), (ps) => problemasDoRotulo(["ver", ...ps].join(" ")).length > 0),
    { numRuns: 100 },
  );
  fc.assert(
    fc.property(fc.array(palavra, { minLength: 0, maxLength: 3 }), (ps) => problemasDoRotulo(["aprovar", ...ps].join(" ")).length === 0),
    { numRuns: 100 },
  );
});

test("botão desabilitado usa o atributo disabled (fora da ordem de foco, Req 7.5)", () => {
  const h = html({ rotulo: "editar texto", desabilitado: true });
  assert.match(h, /^<button [^>]*type="button" disabled>/);
  assert.doesNotMatch(h, /aria-busy/);
});

test("carregando: aria-busy, aria-disabled, indicador visível e rótulo mantido no fluxo (Req 7.6)", () => {
  const h = html({ rotulo: "aplicar preço sugerido", carregando: true });
  assert.match(h, /class="botao botao--primario botao--carregando"/);
  assert.match(h, /aria-busy="true" aria-disabled="true"/);
  assert.match(h, /<span class="botao__carregando"><svg [^>]*><use href="icons\/sprite\.svg#loader-circle">/);
  assert.ok(h.includes('<span class="botao__rotulo">aplicar preço sugerido</span>'));
  assert.ok(h.includes("Carregando…</span>"));
  assert.doesNotMatch(h, /\sdisabled[\s>]/); // mantém o foco
  // Fora de carregando o indicador existe, mas escondido.
  assert.match(html({ rotulo: "aplicar preço sugerido" }), /class="botao__carregando" hidden/);
});

test("botão só com ícone exige rótulo acessível que contém o texto visível (Req 7.7, 8.8)", () => {
  const h = html({ rotuloAcessivel: "enviar mensagem", icone: "send" });
  assert.match(h, /class="botao botao--primario botao--so-icone"/);
  assert.ok(h.includes('aria-label="enviar mensagem"'));
  assert.ok(h.includes('aria-hidden="true"'));
  assert.throws(() => botao({ icone: "send" }), TypeError);
  assert.throws(() => botao({ rotulo: "útil", rotuloAcessivel: "marcar como bom" }), RangeError);
  const util = html({ rotulo: "útil", rotuloAcessivel: "marcar como útil", variante: "terciario", icone: "thumbs-up" });
  assert.ok(util.includes('aria-label="marcar como útil"') && util.includes(">útil</span>"));
});

test("link externo: ícone, texto acessível, target e rel (Req 7.9)", () => {
  const h = html({ rotulo: "conhecer o Amigão", variante: "terciario", href: "https://www.olist.com", externo: true });
  assert.match(h, /^<a class="botao botao--terciario" href="https:\/\/www\.olist\.com" target="_blank" rel="noopener noreferrer">/);
  assert.ok(h.includes("#external-link"));
  assert.ok(h.includes(`<span class="so-leitor-de-tela">${CONTROLES.abrir_em_outra_aba}</span>`));
  const interno = html({ rotulo: "ver detalhes", href: "#conteudo" });
  assert.doesNotMatch(interno, /target|external-link/);
  assert.throws(() => botao({ rotulo: "ver detalhes", href: "#x", carregando: true }), TypeError);
  assert.throws(() => botao({ rotulo: "ver detalhes", externo: true }), TypeError);
});

test("rótulo e href vindos de dados são escapados (sem innerHTML)", () => {
  const h = html({ rotulo: "ver detalhes", href: 'x" onclick="alert(1)' });
  assert.ok(h.includes('href="x&quot; onclick=&quot;alert(1)"'));
});

test("botao.css só usa Tokens_Design: sem cor, medida de espaço ou duração literal (Req 7.7, 7.8)", () => {
  const css = readFileSync(new URL("../../Prototipo/components/botao.css", import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  assert.doesNotMatch(css, /#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(/i, "cor literal");
  assert.doesNotMatch(css, /\b\d+(\.\d+)?m?s\b/, "duração literal");
  assert.match(css, /min-width:\s*var\(--alvo-minimo\)/);
  assert.match(css, /min-height:\s*var\(--alvo-minimo\)/);
  assert.doesNotMatch(css, /outline\s*:\s*none|outline\s*:\s*0/, "o foco não pode ser removido");
  const px = [...css.matchAll(/:\s*[^;{]*?\b(\d+)px/g)].map((m) => m[0]);
  assert.deepEqual(px, [": 1px"]); // única medida literal: a borda de 1 px
});

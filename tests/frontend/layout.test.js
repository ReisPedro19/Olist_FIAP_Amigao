// Testes da tarefa fe 2.1 (FE Req 4, 5, 20). O comportamento que depende de navegador
// (menu sobreposto, foco, axe, rolagem) está em axe/layout-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { tituloDaAba } from "../../Prototipo/i18n/pt-BR.js";
import { proximoIndiceDeFoco } from "../../Prototipo/a11y.js";
import { ID_DAS_TELAS, PONTOS_QUEBRA, barraAviso, barraLateral, estruturaDaPagina, modoDaBarra, nomeDaTela } from "../../Prototipo/components/layout.js";
const ler = (caminho) => readFileSync(new URL(`../../Prototipo/${caminho}`, import.meta.url), "utf8");
test("modo da barra por largura: sobreposta < 768, recolhida 768-1023, completa >= 1024 (Req 5.7, 5.8)", () => {
  assert.equal(modoDaBarra(360), "sobreposta");
  assert.equal(modoDaBarra(767), "sobreposta");
  assert.equal(modoDaBarra(768), "recolhida");
  assert.equal(modoDaBarra(1023), "recolhida");
  assert.equal(modoDaBarra(1024), "completa");
  assert.equal(modoDaBarra(1920), "completa");
  fc.assert(
    fc.property(fc.integer({ min: 320, max: 3840 }), (w) => {
      const m = modoDaBarra(w);
      return w < PONTOS_QUEBRA.tablet ? m === "sobreposta" : w < PONTOS_QUEBRA.desktop ? m === "recolhida" : m === "completa";
    }),
    { numRuns: 200 },
  );
});
test("título da aba: '<tela> | Olist Intelligent Marketplace' para toda tela (Req 20.3)", () => {
  for (const id of ID_DAS_TELAS) {
    assert.equal(tituloDaAba(nomeDaTela(id)), `${nomeDaTela(id)} | Olist Intelligent Marketplace`);
  }
  assert.equal(nomeDaTela("amigao"), "Amigão");
  assert.equal(nomeDaTela("mercado"), "Olist Plus · Mercado");
  assert.equal(nomeDaTela("reativacao"), "Olist Plus · Reativação");
});
test("proximoIndiceDeFoco é circular em Tab e Shift+Tab (Req 5.9)", () => {
  assert.equal(proximoIndiceDeFoco(3, 2, 1), 0);
  assert.equal(proximoIndiceDeFoco(3, 0, -1), 2);
  assert.equal(proximoIndiceDeFoco(3, -1, 1), 0);
  assert.equal(proximoIndiceDeFoco(3, -1, -1), 2);
  assert.equal(proximoIndiceDeFoco(0, 0, 1), -1);
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 40 }), fc.integer({ min: 0, max: 39 }), fc.constantFrom(1, -1), (total, atual, passo) => {
      fc.pre(atual < total);
      const r = proximoIndiceDeFoco(total, atual, passo);
      return r >= 0 && r < total && proximoIndiceDeFoco(total, r, -passo) === atual;
    }),
    { numRuns: 200 },
  );
});
test("estrutura: link para pular é o primeiro foco, há regiões semânticas e o cabeçalho não tem h1 (Req 5.10, 20.1, 20.2)", () => {
  const html = estruturaDaPagina({ tela: "amigao", conteudo: [{ tag: "h1", attrs: {}, filhos: ["Amigão"] }] }).map(paraHtml).join("");
  assert.ok(html.startsWith('<a class="pular-conteudo" href="#principal">pular para o conteúdo</a>'));
  for (const marca of ["<header", "<nav", "<main", "<footer"]) assert.ok(html.includes(marca), marca);
  assert.equal((html.match(/<h1/g) ?? []).length, 1);
  assert.ok(!html.slice(html.indexOf("<header"), html.indexOf("</header>")).includes("<h1"));
  assert.ok(html.includes('<main id="principal" tabindex="-1">'));
});
test("barra lateral: aria-current só na tela ativa; Configurações só para admin; Mercado e Reativação sob Olist Plus (Req 5.3, 5.5, 5.6)", () => {
  for (const ativa of ID_DAS_TELAS) {
    const html = paraHtml(barraLateral({ ativa, admin: true }));
    assert.equal((html.match(/aria-current="page"/g) ?? []).length, 1, ativa);
    assert.match(html, new RegExp(`data-tela="${ativa}"[^>]*aria-current="page"`));
  }
  assert.ok(!paraHtml(barraLateral({ admin: false })).includes('data-tela="config"'));
  const html = paraHtml(barraLateral({ admin: true }));
  const grupo = html.slice(html.indexOf("nav-grupo"));
  assert.ok(grupo.includes('data-tela="mercado"') && grupo.includes('data-tela="reativacao"'));
  assert.ok(html.indexOf('data-tela="reviews"') < html.indexOf("nav-grupo"));
  assert.ok(html.includes('aria-label="Navegação principal"'));
});
test("contador de pendências tem texto para leitor de tela e some quando é zero (Req 5.4)", () => {
  const html = paraHtml(barraLateral({ contadores: { reviews: 3, amigao: 0 } }));
  assert.ok(html.includes('<span aria-hidden="true">3</span><span class="so-leitor-de-tela">3 pendências</span>'));
  assert.equal((html.match(/nav-item__contador/g) ?? []).length, 1);
});
test("Barra_Aviso: só o aviso informativo fecha e variantes inválidas são recusadas (Req 4.3 a 4.6)", () => {
  assert.ok(!paraHtml(barraAviso({ id: "x", variante: "promocional", texto: "a" })).includes("barra-aviso__fechar"));
  assert.ok(paraHtml(barraAviso({ id: "x", variante: "escura", texto: "a", fechavel: true })).includes("barra-aviso__fechar"));
  assert.throws(() => barraAviso({ id: "x", variante: "verde", texto: "a" }), RangeError);
});
test("texto da API não vira marcação na estrutura (sem innerHTML)", () => {
  const ruim = '<img src=x onerror="alert(1)">';
  const html = estruturaDaPagina({ vendedores: [{ id: "a", nome: ruim }], contexto: { perfilLlm: ruim } }).map(paraHtml).join("");
  assert.ok(!html.includes("<img"));
  for (const arq of ["components/layout.js", "a11y.js"]) assert.ok(!/innerHTML|outerHTML|insertAdjacentHTML/.test(ler(arq).replace(/\/\*[\s\S]*?\*\//g, "")), arq);
});
test("layout.css só usa Tokens_Design: sem cor, duração nem espaço literal (FE Req 1.3)", () => {
  const css = ler("components/layout.css").replace(/\/\*[\s\S]*?\*\//g, "");
  assert.doesNotMatch(css, /#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(/i, "cor literal");
  assert.doesNotMatch(css, /\b\d+(\.\d+)?m?s\b/, "duração literal");
  const px = new Set([...css.matchAll(/:\s*\d+(\.\d+)?px/g)].map((m) => m[0]));
  assert.deepEqual([...px], [": 1px"]); // só bordas e o recorte de 1 px do texto só para leitor de tela
});

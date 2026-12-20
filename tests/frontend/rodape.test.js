// Testes da tarefa fe 2.2 (FE Req 16.1 a 16.4, 15.1, 15.2, 15.7).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { AVISOS } from "../../Prototipo/i18n/pt-BR.js";
import { rodape } from "../../Prototipo/components/rodape.js";
import { estruturaDaPagina } from "../../Prototipo/components/layout.js";
const ler = (c) => readFileSync(new URL(`../../Prototipo/${c}`, import.meta.url), "utf8");
test("três links de privacidade, na ordem do Req 16.1", () => {
  const h = paraHtml(rodape({ dataReferencia: "2018-08-29" }));
  const textos = [...h.matchAll(/<a [^>]*>([^<]*)<\/a>/g)].map((m) => m[1]);
  assert.deepEqual(textos, ["política de privacidade", "encarregado de dados pessoais", "termos de uso"]);
  assert.ok(h.startsWith("<footer"));
});
test("versões do Painel e do contrato e Data_Referencia em dd/mm/aaaa (Req 16.2)", () => {
  const h = paraHtml(rodape({ versaoPainel: "1.2.3", versaoContrato: "1.4.0", dataReferencia: "2018-08-29" }));
  assert.ok(h.includes("Painel 1.2.3") && h.includes("Contrato de dados 1.4.0"));
  assert.ok(h.includes('<time datetime="2018-08-29">29/08/2018</time>'));
  assert.ok(!paraHtml(rodape({})).includes("<time"), "sem Data_Referencia, sem campo vazio");
});
test("aviso de protótipo com o texto exato do Req 16.3, e só no protótipo", () => {
  assert.equal(AVISOS.prototipo, "Protótipo acadêmico com dados de exemplo derivados da base pública da Olist (2016–2018)");
  assert.ok(paraHtml(rodape({ prototipo: true })).includes(AVISOS.prototipo));
  assert.ok(!paraHtml(rodape({ prototipo: false })).includes(AVISOS.prototipo));
});
test("marca em texto e nenhum produto do Site_Referencia (Req 15.2, 15.7)", () => {
  const h = paraHtml(rodape({ dataReferencia: "2018-08-29" }));
  assert.ok(h.includes("Olist Intelligent Marketplace") && !h.includes("<img"));
  assert.doesNotMatch(h, /\b(Lis|ERP|PDV|Envios)\b/);
});
test("variantes claro e escuro; outra variante é recusada (Req 16.4)", () => {
  assert.ok(paraHtml(rodape({ variante: "escuro" })).includes("superficie-escura"));
  assert.ok(!paraHtml(rodape({})).includes("superficie-escura"));
  assert.throws(() => rodape({ variante: "azul" }), RangeError);
});
test("versão vinda de fora é escapada, nunca vira marcação", () => {
  fc.assert(
    fc.property(fc.string(), (v) => !paraHtml(rodape({ versaoPainel: `<b>${v}</b>` })).includes("<b>")),
    { numRuns: 100 },
  );
});
test("a estrutura da página usa o rodapé institucional por padrão (Req 16.1)", () => {
  const h = estruturaDaPagina({ contexto: { dataReferencia: "2018-08-29" } }).map(paraHtml).join("");
  assert.ok(h.includes('class="rodape rodape--claro"') && h.includes("política de privacidade"));
});
test("rodape.css usa só Tokens_Design e texto de 14 px (Req 16.4)", () => {
  const css = ler("components/rodape.css").replace(/\/\*[\s\S]*?\*\//g, "");
  assert.doesNotMatch(css, /#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(/i);
  assert.doesNotMatch(css, /\b\d+(\.\d+)?m?s\b/);
  assert.match(css, /font-size: var\(--texto-apoio\)/);
  assert.match(css, /color: var\(--cor-texto-secundario\)/);
});

// Testes da tarefa fe 4.4 (FE Req 24.3): selo "a partir de oportunidade" e campos reaproveitados.
// Feature: olist-frontend-identidade-visual, Property F16: o cadastro guiado mostra só o que o rascunho traz, sem HTML injetado.
import { test } from "node:test";
import assert from "node:assert/strict";
import fc from "fast-check";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { camposReaproveitados, origemCadastroGuiado, seloOportunidadeMercado } from "../../Prototipo/components/selo.js";
import { SELOS } from "../../Prototipo/i18n/pt-BR.js";

const rascunho = {
  id: "rc-1",
  origem: { tipo: "mercado_oportunidade", oportunidade_id: "op-77" },
  categoria: "cama_mesa_banho",
  nome_exibicao: "Cama, mesa e banho",
  uf_vendedor: "SP",
  uf_destino_oportunidade: "RJ",
  referencia_faixa: { p25: 59.9, p75: 1119.9, data_referencia: "2018-08-29" },
  preco: null, peso_g: null, altura_cm: null, largura_cm: null, comprimento_cm: null,
};

test("selo: cor, ícone decorativo e texto em pt-BR (Req 24.3)", () => {
  const h = paraHtml(seloOportunidadeMercado());
  assert.match(h, /class="selo selo--info"/);
  assert.ok(h.includes('aria-hidden="true"'));
  assert.ok(h.endsWith(`${SELOS.a_partir_de_oportunidade}</span>`));
  assert.equal(SELOS.a_partir_de_oportunidade, "a partir de oportunidade do Olist Plus · Mercado");
});

test("campos reaproveitados: nome de exibição, UFs e faixa formatada", () => {
  const h = paraHtml(camposReaproveitados(rascunho));
  assert.ok(h.includes("Cama, mesa e banho"));
  assert.ok(h.includes("SP") && h.includes("RJ"));
  assert.match(h, /de R\$\s59,90 a R\$\s1\.119,90, em 29\/08\/2018/);
  assert.ok(!h.includes("cama_mesa_banho"), "código técnico não aparece");
  assert.ok(!h.includes("op-77") && !h.includes("rc-1"), "identificadores não aparecem");
});

test("sem nome_exibicao, usa a categoria que a API trouxe", () => {
  const { nome_exibicao, ...sem } = rascunho;
  assert.ok(paraHtml(camposReaproveitados(sem)).includes("cama_mesa_banho"));
});

test("origemCadastroGuiado junta selo e lista", () => {
  const h = paraHtml(origemCadastroGuiado(rascunho));
  assert.ok(h.includes("selo--info") && h.includes("<dl"));
});

test("Property F16: valores da API entram como texto, nunca como HTML (100 execuções)", () => {
  fc.assert(
    fc.property(fc.string({ minLength: 1 }), fc.constantFrom("SP", "RJ", "MG"), (nome, uf) => {
      const h = paraHtml(camposReaproveitados({ ...rascunho, nome_exibicao: `<b>${nome}</b>`, uf_vendedor: uf }));
      return !h.includes("<b>") && h.includes("&lt;b&gt;") && h.includes(uf);
    }),
    { numRuns: 100 },
  );
});

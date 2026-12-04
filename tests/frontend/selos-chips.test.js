// Testes de exemplo da tarefa fe 2.5 (FE Req 9.1 a 9.6). Sem navegador: os componentes
// devolvem nós descritos por lib/elemento.js, que viram HTML com paraHtml().
import { test } from "node:test";
import assert from "node:assert/strict";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import {
  seloConfianca,
  seloFallback,
  seloIA,
  seloModoSimulado,
  seloSeveridade,
  seloTextoPadrao,
} from "../../Prototipo/components/selo.js";
import { alternarPressionado, chipFiltro, chipSugestao } from "../../Prototipo/components/chip.js";

const html = (no) => paraHtml(no);

test("confiança: texto, ícone e cor para os três níveis (Req 9.1)", () => {
  const esperado = {
    alta: ["selo--sucesso", "circle-check", "confiança alta"],
    media: ["selo--atencao", "triangle-alert", "confiança média"],
    baixa: ["selo--erro", "circle-x", "confiança baixa"],
  };
  for (const [nivel, [classe, icone, texto]] of Object.entries(esperado)) {
    const h = html(seloConfianca(nivel));
    assert.match(h, new RegExp(`class="selo ${classe}"`));
    assert.ok(h.includes(`#${icone}`), `${nivel}: ícone`);
    assert.ok(h.endsWith(`${texto}</span>`), `${nivel}: texto visível`);
    assert.ok(h.includes('aria-hidden="true"'), "ícone decorativo");
  }
});

test("severidade: baixa, media e alta com ícone, texto e Cores_Status (Req 9.2)", () => {
  const esperado = {
    baixa: ["selo--info", "info", "severidade baixa"],
    media: ["selo--atencao", "triangle-alert", "severidade média"],
    alta: ["selo--erro", "circle-x", "severidade alta"],
  };
  for (const [nivel, [classe, icone, texto]] of Object.entries(esperado)) {
    const h = html(seloSeveridade(nivel));
    assert.match(h, new RegExp(`class="selo ${classe}"`));
    assert.ok(h.includes(`#${icone}`));
    assert.ok(h.endsWith(`${texto}</span>`));
  }
});

test('severidade "leve" não existe mais e nível desconhecido é erro de contrato (Req 9.2)', () => {
  for (const ruim of ["leve", "média", "ALTA", "", undefined, null, "__proto__", "toString"]) {
    assert.throws(() => seloSeveridade(ruim), RangeError, String(ruim));
    assert.throws(() => seloConfianca(ruim), RangeError, String(ruim));
  }
});

test("Selo_IA: ícone próprio, texto exato e cor fora das Cores_Status (Req 9.3)", () => {
  const h = html(seloIA());
  assert.match(h, /class="selo selo--ia"/);
  assert.ok(h.includes("#sparkles"));
  assert.ok(h.endsWith("IA rascunho: requer aprovação humana</span>"));
  assert.doesNotMatch(h, /selo--(sucesso|atencao|erro|info)/);
});

test("selos informativos do Card (Req 9.4)", () => {
  assert.ok(html(seloModoSimulado()).endsWith("Modo simulado</span>"));
  assert.ok(html(seloTextoPadrao()).endsWith("texto padrão, sem IA</span>"));
  assert.ok(html(seloFallback("perfil_local")).endsWith("modelo de reserva: perfil_local</span>"));
});

test("o nome do perfil de fallback é escapado, nunca vira marcação", () => {
  const h = html(seloFallback('<img src=x onerror="alert(1)">'));
  assert.doesNotMatch(h, /<img/);
  assert.ok(h.includes("&lt;img"));
});

test("chip de filtro: aria-pressed, ícone de marcação e tipo button (Req 9.6)", () => {
  const off = html(chipFiltro({ rotulo: "alta" }));
  const on = html(chipFiltro({ rotulo: "alta", selecionado: true }));
  assert.match(off, /^<button type="button" class="chip chip--filtro" aria-pressed="false">/);
  assert.match(on, /aria-pressed="true"/);
  for (const h of [off, on]) assert.ok(h.includes("#check"), "ícone de marcação no DOM");
  assert.ok(on.includes("<span>alta</span>"));
});

test("chip de sugestão é botão sem aria-pressed (Req 9.5)", () => {
  const h = html(chipSugestao({ rotulo: "qual preço devo cobrar?" }));
  assert.equal(h, '<button type="button" class="chip">qual preço devo cobrar?</button>');
});

test("alternarPressionado inverte e trata valor inesperado como não selecionado", () => {
  assert.equal(alternarPressionado("true"), "false");
  assert.equal(alternarPressionado("false"), "true");
  assert.equal(alternarPressionado(null), "true");
});

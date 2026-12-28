// Estados de tela anunciados por região dinâmica (Req 38.4, 38.5, 38.6, 38.8). O vazio e suas variantes usam
// `role="status"` (educado), o erro usa `role="alert"`. A marcação visual (classe e parágrafo) não muda.
import { test } from "node:test";
import assert from "node:assert/strict";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { ERROS } from "../../Prototipo/i18n/pt-BR.js";
import { estadoAgenteDesabilitado, estadoCarregando, estadoErro, estadoVazio } from "../../Prototipo/views/_comum.js";

const contar = (texto, re) => (texto.match(re) ?? []).length;

test("Req 38.8: o estado vazio e as variantes têm um único role=status, com a mesma classe e o mesmo texto", () => {
  for (const tipo of ["vazio", "sem-resultado", "nao-assinante", "acesso-negado", "detalhe-vazio"]) {
    const h = paraHtml(estadoVazio("Nada por aqui.", tipo));
    assert.equal(h, `<div class="tela__estado" data-estado-tela="${tipo}" role="status"><p>Nada por aqui.</p></div>`);
    assert.equal(contar(h, /role="status"/g), 1);
  }
  const h = paraHtml(estadoAgenteDesabilitado());
  assert.ok(h.includes('data-estado-tela="desabilitado" role="status"'));
  assert.ok(h.includes(ERROS.AGENTE_DESABILITADO.replaceAll("&", "&amp;")));
});

test("Req 38.4, 38.6, 38.8: o carregando continua com role=status e o erro com role=alert", () => {
  assert.equal(contar(paraHtml(estadoCarregando("amigao")), /role="status"/g), 1);
  const erro = paraHtml(estadoErro({ codigo: "ERRO_INTERNO", correlacao: "c-1" }));
  assert.ok(erro.includes('data-estado-tela="erro" role="alert"'));
  assert.equal(contar(erro, /role="status"/g), 0);
});

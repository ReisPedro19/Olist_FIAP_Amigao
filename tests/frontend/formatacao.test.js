// Testes de exemplo da tarefa fe 2.11 (FE Req 3.8).
// Runner: `node --test` (ADR-002 deixa o runner para qa-testes e devops).
// A tarefa fe 2.13 (#164, qa-testes) acrescenta os testes de propriedade com
// fast-check em tests/frontend/formatacao.property.test.js, neste mesmo runner.
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  SEM_VALOR,
  formatarData,
  formatarDiaMes,
  formatarDataRelativa,
  formatarMoeda,
  formatarNumero,
  formatarPercentual,
  formatarQuantidade,
  interpretarData,
  interpretarNumero,
  pluralizar,
} from "../../Prototipo/lib/formatacao.js";

test("moeda no formato R$ 1.234,56", () => {
  assert.equal(formatarMoeda(1234.56), "R$ 1.234,56");
  assert.equal(formatarMoeda(0), "R$ 0,00");
  assert.equal(formatarMoeda(7), "R$ 7,00");
  assert.equal(formatarMoeda(1234567.8), "R$ 1.234.567,80");
  assert.equal(formatarMoeda(999.99), "R$ 999,99");
  assert.equal(formatarMoeda(-1234.5), "-R$ 1.234,50");
});

test("moeda não gera zero negativo", () => {
  assert.equal(formatarMoeda(-0.001), "R$ 0,00");
  assert.equal(formatarMoeda(-0), "R$ 0,00");
});

test("número com vírgula decimal e ponto de milhar", () => {
  assert.equal(formatarNumero(1234), "1.234");
  assert.equal(formatarNumero(1234.5, 2), "1.234,50");
  assert.equal(formatarNumero(999), "999");
  assert.equal(formatarNumero(1000000), "1.000.000");
  assert.equal(formatarNumero(-1234.567, 1), "-1.234,6");
});

test("percentual no formato 12,5%", () => {
  assert.equal(formatarPercentual(12.5), "12,5%");
  assert.equal(formatarPercentual(0), "0,0%");
  assert.equal(formatarPercentual(100, 0), "100%");
  assert.equal(formatarPercentual(-3.25, 2), "-3,25%");
});

test("valor ausente ou inválido vira travessão", () => {
  for (const v of [null, undefined, NaN, Infinity, "12", {}]) {
    assert.equal(formatarMoeda(v), SEM_VALOR);
    assert.equal(formatarNumero(v), SEM_VALOR);
    assert.equal(formatarPercentual(v), SEM_VALOR);
  }
});

test("casas decimais inválidas lançam RangeError", () => {
  assert.throws(() => formatarNumero(1, -1), RangeError);
  assert.throws(() => formatarPercentual(1, 1.5), RangeError);
});

test("interpreta números com vírgula decimal", () => {
  assert.equal(interpretarNumero("1.234,56"), 1234.56);
  assert.equal(interpretarNumero("1234,56"), 1234.56);
  assert.equal(interpretarNumero("12,5"), 12.5);
  assert.equal(interpretarNumero("-7"), -7);
  assert.equal(interpretarNumero("R$ 1.234,56"), 1234.56);
  assert.equal(interpretarNumero("-R$ 1,00"), -1);
  assert.equal(interpretarNumero("12,5%"), 12.5);
  assert.equal(interpretarNumero("R$\u00a01.234,56"), 1234.56);
});

test("rejeita texto que não é número pt-BR", () => {
  for (const t of ["", "abc", "1.2.3", "1,2,3", "12.34", "1.23,4", ",5", "5,", "--1", "1e3", null, 12]) {
    assert.equal(interpretarNumero(t), null, String(t));
  }
});

test("round-trip de moeda, número e percentual", () => {
  for (const v of [0, 0.01, 1234.56, 999999.99, -42.1]) {
    assert.equal(interpretarNumero(formatarMoeda(v)), v);
    assert.equal(interpretarNumero(formatarNumero(v, 2)), v);
    assert.equal(interpretarNumero(formatarPercentual(v, 2)), v);
  }
});

test("data no formato dd/mm/aaaa, sem depender do fuso", () => {
  assert.equal(formatarData("2018-08-29"), "29/08/2018");
  assert.equal(formatarData("2018-08-29T23:59:59-03:00"), "29/08/2018");
  assert.equal(formatarData("2018-08-29 00:00:01"), "29/08/2018");
  assert.equal(formatarData("2016-02-29"), "29/02/2016");
});

test("data inválida vira travessão", () => {
  for (const t of ["2018-02-30", "2017-02-29", "2018-13-01", "29/08/2018", "", null, undefined, 20180829]) {
    assert.equal(formatarData(t), SEM_VALOR, String(t));
  }
});

test("interpreta dd/mm/aaaa e volta para ISO", () => {
  assert.equal(interpretarData("29/08/2018"), "2018-08-29");
  assert.equal(interpretarData("31/04/2018"), null);
  assert.equal(interpretarData("2018-08-29"), null);
  assert.equal(formatarData(interpretarData("01/01/2017")), "01/01/2017");
});

test("pluralização", () => {
  assert.equal(pluralizar(1, "pedido"), "pedido");
  assert.equal(pluralizar(-1, "pedido"), "pedido");
  assert.equal(pluralizar(0, "pedido"), "pedidos");
  assert.equal(pluralizar(2, "pedido"), "pedidos");
  assert.equal(pluralizar(2, "item", "itens"), "itens");
  assert.equal(pluralizar(1, "item", "itens"), "item");
});

test("quantidade com substantivo", () => {
  assert.equal(formatarQuantidade(1, "pedido"), "1 pedido");
  assert.equal(formatarQuantidade(0, "pedido"), "0 pedidos");
  assert.equal(formatarQuantidade(1234, "pedido"), "1.234 pedidos");
  assert.equal(formatarQuantidade(3, "item", "itens"), "3 itens");
  assert.equal(formatarQuantidade(null, "pedido"), SEM_VALOR);
});

test("data relativa usa a Data_Referencia, não a data atual", () => {
  const ref = "2018-08-29";
  assert.equal(formatarDataRelativa("2018-08-29", ref), "hoje");
  assert.equal(formatarDataRelativa("2018-08-28", ref), "ontem");
  assert.equal(formatarDataRelativa("2018-08-30", ref), "amanhã");
  assert.equal(formatarDataRelativa("2018-08-26", ref), "há 3 dias");
  assert.equal(formatarDataRelativa("2018-09-01", ref), "em 3 dias");
});

test("data relativa cruza mês, ano bissexto e não depende do relógio", () => {
  assert.equal(formatarDataRelativa("2016-02-28", "2016-03-01"), "há 2 dias");
  assert.equal(formatarDataRelativa("2017-02-28", "2017-03-01"), "ontem");
  assert.equal(formatarDataRelativa("2017-12-31", "2018-01-01"), "ontem");
  assert.equal(formatarDataRelativa("2018-08-29", undefined), SEM_VALOR);
  assert.equal(formatarDataRelativa("lixo", "2018-08-29"), SEM_VALOR);
});

test("BUG-FMT-1: valores a partir de 1e21 não saem em notação científica", () => {
  assert.equal(formatarMoeda(1e21), "R$ 1.000.000.000.000.000.000.000,00");
  assert.equal(formatarMoeda(-1e21), "-R$ 1.000.000.000.000.000.000.000,00");
  assert.equal(formatarNumero(1e21, 0), "1.000.000.000.000.000.000.000");
  assert.equal(formatarNumero(2e22, 1), "20.000.000.000.000.000.000.000,0");
  assert.equal(formatarPercentual(1e21, 1), "1.000.000.000.000.000.000.000,0%");
  // Logo abaixo do limite continua pelo caminho normal.
  assert.equal(formatarNumero(9.99e20, 0), "999.000.000.000.000.000.000");
  for (const v of [1e21, 1e22, 1.5e100, Number.MAX_VALUE, -Number.MAX_VALUE]) {
    const texto = formatarMoeda(v);
    assert.match(texto, /^-?R\$ \d{1,3}(\.\d{3})*,\d{2}$/, texto);
    assert.equal(interpretarNumero(texto), v, `round-trip de ${v}`);
  }
});

test("formatarDiaMes: 'dd/mm' a partir da data ISO, com as regras de formatarData (tarefa 18.14)", () => {
  assert.equal(formatarDiaMes("2018-10-05"), "05/10");
  assert.equal(formatarDiaMes("2018-10-11T06:00:00+00:00"), "11/10");
  assert.equal(formatarDiaMes("2018-02-30"), SEM_VALOR);
  assert.equal(formatarDiaMes(null), SEM_VALOR);
});

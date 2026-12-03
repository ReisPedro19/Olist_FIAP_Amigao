// Testes de propriedade das funções de formatação pt-BR (tarefa fe 2.13; FE Req 3.8, 10.8).
// Runner: `node --test` com fast-check. Cada propriedade roda com no mínimo 100 execuções.
//
// Numeração: o design de front-end define as Properties F1 a F8 e nenhuma cobre a
// formatação. Premissa de qa-testes: as propriedades abaixo usam F9 a F15, em sequência,
// e o product-owner deve registrá-las no design ("Correctness Properties") e na matriz de
// rastreabilidade. Se o design adotar outros números, só os comentários mudam.
//
// Nenhum teste lê a data atual: as propriedades de data relativa e de formato rodam com
// `semRelogio`, que faz `new Date()` e `Date.now()` lançarem erro.
import { test } from "node:test";
import assert from "node:assert/strict";
import fc from "fast-check";
import {
  SEM_VALOR,
  formatarData,
  formatarDataRelativa,
  formatarMoeda,
  formatarNumero,
  formatarPercentual,
  formatarQuantidade,
  interpretarData,
  interpretarNumero,
  pluralizar,
} from "../../Prototipo/lib/formatacao.js";

const EXECUCOES = 200; // mínimo exigido pelo acordo do time: 100

const ESTRUTURA_MOEDA = /^-?R\$ (0|[1-9]\d{0,2}(\.\d{3})*|[1-9]\d*),\d{2}$/;
const PROIBIDO_NA_TELA = /NaN|undefined|null|Infinity|Invalid|\[object/;

// ---------------------------------------------------------------- geradores

/** Centavos inteiros seguros: valor = centavos / 100 tem exatamente duas casas. */
const centavos = fc.integer({ min: -99_999_999_999, max: 99_999_999_999 });
/** Inteiro escalado por 10^casas, para round-trip exato com `casas` casas decimais. */
const numeroComCasas = fc
  .integer({ min: 0, max: 6 })
  .chain((casas) =>
    fc.integer({ min: -999_999_999_999, max: 999_999_999_999 }).map((n) => ({ casas, n })),
  );
const diasNoMes = (ano, mes) =>
  new Date(Date.UTC(2001, mes, 0)).getUTCDate() + (mes === 2 && ehBissexto(ano) ? 1 : 0);
function ehBissexto(ano) {
  return (ano % 4 === 0 && ano % 100 !== 0) || ano % 400 === 0;
}
/** Data civil válida do calendário gregoriano, anos 1 a 9999, todos os meses e bissextos. */
const dataCivil = fc
  .record({ ano: fc.integer({ min: 1, max: 9999 }), mes: fc.integer({ min: 1, max: 12 }) })
  .chain(({ ano, mes }) =>
    fc.integer({ min: 1, max: diasNoMes(ano, mes) }).map((dia) => ({ ano, mes, dia })),
  );
const pad = (n, t) => String(n).padStart(t, "0");
const paraIso = ({ ano, mes, dia }) => `${pad(ano, 4)}-${pad(mes, 2)}-${pad(dia, 2)}`;
/** Datas em torno das viradas de ano e do fevereiro bissexto, onde a aritmética costuma errar. */
const dataCritica = fc.constantFrom(
  { ano: 2016, mes: 2, dia: 29 },
  { ano: 2017, mes: 12, dia: 31 },
  { ano: 2018, mes: 1, dia: 1 },
  { ano: 2018, mes: 3, dia: 1 },
  { ano: 1900, mes: 2, dia: 28 },
  { ano: 2000, mes: 2, dia: 29 },
  { ano: 2018, mes: 10, dia: 17 },
);
const dataQualquer = fc.oneof(dataCivil, dataCritica);
const sufixoHora = fc.constantFrom(
  "",
  "T00:00:00",
  "T23:59:59",
  "T23:59:59-03:00",
  "T00:00:01+14:00",
  "T12:30:00Z",
  " 08:15:00",
);

/** Executa `fn` com o relógio do sistema proibido: provar que a função não lê a data atual. */
function semRelogio(fn) {
  const DateOriginal = globalThis.Date;
  class DateSemRelogio extends DateOriginal {
    constructor(...args) {
      if (args.length === 0) throw new Error("leu a data atual: new Date()");
      super(...args);
    }
    static now() {
      throw new Error("leu a data atual: Date.now()");
    }
  }
  globalThis.Date = DateSemRelogio;
  try {
    return fn();
  } finally {
    globalThis.Date = DateOriginal;
  }
}

const rodar = (propriedade) =>
  fc.assert(propriedade, { numRuns: EXECUCOES, endOnFailure: false });

// ------------------------------------------------------------------ moeda

test("Feature: olist-frontend-identidade-visual, Property F9: moeda sempre no formato R$ 1.234,56", () => {
  rodar(
    fc.property(centavos, (c) => {
      const texto = semRelogio(() => formatarMoeda(c / 100));
      assert.match(texto, ESTRUTURA_MOEDA);
      // Mesma parte decimal e mesmo sinal que o valor em centavos.
      assert.equal(texto.startsWith("-"), c < 0);
      assert.equal(texto.slice(-2), pad(Math.abs(c) % 100, 2));
    }),
  );
});

test("Feature: olist-frontend-identidade-visual, Property F10: round-trip de moeda e de número com vírgula (Req 3.8, 10.8)", () => {
  rodar(
    fc.property(centavos, (c) => {
      const v = c / 100;
      assert.equal(interpretarNumero(formatarMoeda(v)), v);
      assert.equal(interpretarNumero(formatarNumero(v, 2)), v);
    }),
  );
  rodar(
    fc.property(numeroComCasas, ({ casas, n }) => {
      const v = n / 10 ** casas;
      assert.equal(interpretarNumero(formatarNumero(v, casas)), v, `casas=${casas}`);
    }),
  );
  idempotenciaMoeda();
});

function idempotenciaMoeda() {
  rodar(
    fc.property(centavos, (c) => {
      const texto = formatarMoeda(c / 100);
      assert.equal(formatarMoeda(interpretarNumero(texto)), texto);
    }),
  );
}

// -------------------------------------------------------------- percentual

test("Feature: olist-frontend-identidade-visual, Property F11: percentual no formato 12,5% e round-trip", () => {
  rodar(
    fc.property(numeroComCasas, ({ casas, n }) => {
      const v = n / 10 ** casas;
      const texto = formatarPercentual(v, casas);
      assert.match(texto, /^-?(0|[1-9]\d{0,2}(\.\d{3})*|[1-9]\d*)(,\d+)?%$/);
      assert.ok(texto.endsWith("%"));
      assert.equal(texto.includes(",") ? texto.split(",")[1].length - 1 : 0, casas);
      assert.equal(interpretarNumero(texto), v);
    }),
  );
  // O valor já vem em pontos percentuais: 12,5 nunca vira "1.250,0%".
  rodar(
    fc.property(fc.integer({ min: 0, max: 1000 }), (n) => {
      assert.equal(formatarPercentual(n / 10, 1), `${String(Math.trunc(n / 10))},${n % 10}%`);
    }),
  );
});

// -------------------------------------------------------------------- data

test("Feature: olist-frontend-identidade-visual, Property F12: data no formato dd/mm/aaaa e round-trip", () => {
  rodar(
    fc.property(dataQualquer, sufixoHora, (d, sufixo) => {
      const iso = paraIso(d);
      const br = semRelogio(() => formatarData(iso + sufixo));
      assert.equal(br, `${pad(d.dia, 2)}/${pad(d.mes, 2)}/${pad(d.ano, 4)}`);
      assert.match(br, /^\d{2}\/\d{2}\/\d{4}$/);
      assert.equal(interpretarData(br), iso);
      assert.equal(formatarData(interpretarData(br)), br);
    }),
  );
  fusoDoNavegador();
  dataImpossivel();
});

function fusoDoNavegador() {
  const tzOriginal = process.env.TZ;
  try {
    rodar(
      fc.property(dataQualquer, sufixoHora, (d, sufixo) => {
        const entrada = paraIso(d) + sufixo;
        const resultados = ["UTC", "America/Sao_Paulo", "Pacific/Kiritimati", "Pacific/Pago_Pago"].map(
          (tz) => {
            process.env.TZ = tz;
            return [formatarData(entrada), formatarDataRelativa(entrada, "2018-08-29")];
          },
        );
        for (const r of resultados) assert.deepEqual(r, resultados[0], entrada);
      }),
    );
  } finally {
    if (tzOriginal === undefined) delete process.env.TZ;
    else process.env.TZ = tzOriginal;
  }
}

function dataImpossivel() {
  const impossivel = fc
    .record({
      ano: fc.integer({ min: 1, max: 9999 }),
      mes: fc.integer({ min: 1, max: 12 }),
    })
    .chain(({ ano, mes }) =>
      fc.integer({ min: diasNoMes(ano, mes) + 1, max: 99 }).map((dia) => ({ ano, mes, dia })),
    );
  rodar(
    fc.property(impossivel, (d) => {
      assert.equal(formatarData(paraIso(d)), SEM_VALOR);
      assert.equal(interpretarData(`${pad(d.dia, 2)}/${pad(d.mes, 2)}/${pad(d.ano, 4)}`), null);
    }),
  );
}

// ----------------------------------------- nunca NaN, undefined nem data atual

const qualquerEntrada = fc.oneof(
  fc.anything(),
  fc.double({ noNaN: false }),
  fc.constantFrom(NaN, Infinity, -Infinity, null, undefined, -0, 1e21, -1e21, 1e300, 5e-324),
  fc.string(),
  fc.bigInt(),
);

test("Feature: olist-frontend-identidade-visual, Property F13: saída nunca contém NaN, undefined ou 'Invalid Date'", () => {
  rodar(
    fc.property(qualquerEntrada, qualquerEntrada, (a, b) => {
      const saidas = semRelogio(() => [
        formatarMoeda(a),
        formatarNumero(a),
        formatarNumero(a, 3),
        formatarPercentual(a),
        formatarPercentual(a, 0),
        formatarData(a),
        formatarDataRelativa(a, b),
        formatarQuantidade(a, "pedido"),
        pluralizar(a, "pedido"),
      ]);
      for (const s of saidas) {
        assert.equal(typeof s, "string");
        assert.doesNotMatch(s, PROIBIDO_NA_TELA);
      }
    }),
  );
  valorNaoNumerico();
  interpretarSemNaN();
});

function valorNaoNumerico() {
  const naoNumero = fc.oneof(
    fc.string(),
    fc.boolean(),
    fc.constantFrom(NaN, Infinity, -Infinity, null, undefined),
    fc.array(fc.integer()),
  );
  rodar(
    fc.property(naoNumero, (v) => {
      assert.equal(formatarMoeda(v), SEM_VALOR);
      assert.equal(formatarNumero(v), SEM_VALOR);
      assert.equal(formatarPercentual(v), SEM_VALOR);
      assert.equal(formatarQuantidade(v, "pedido"), SEM_VALOR);
    }),
  );
}

function interpretarSemNaN() {
  rodar(
    fc.property(qualquerEntrada, (t) => {
      const n = interpretarNumero(t);
      assert.ok(n === null || Number.isFinite(n), String(t));
      const d = interpretarData(t);
      assert.ok(d === null || /^\d{4}-\d{2}-\d{2}$/.test(d), String(t));
    }),
  );
  rodar(
    fc.property(fc.string({ unit: fc.constantFrom(..."0123456789.,-R$% \u00a0abe") }), (t) => {
      const n = interpretarNumero(t);
      assert.ok(n === null || Number.isFinite(n), JSON.stringify(t));
    }),
  );
}

test("Feature: olist-frontend-identidade-visual, Property F14: data relativa só depende da Data_Referencia, nunca da data atual", () => {
  const dias = (d) => Math.round(Date.UTC(d.ano, d.mes - 1, d.dia) / 86_400_000);
  rodar(
    fc.property(
      fc.record({ ano: fc.integer({ min: 1950, max: 2100 }), mes: fc.integer({ min: 1, max: 12 }) }).chain(
        ({ ano, mes }) =>
          fc.integer({ min: 1, max: diasNoMes(ano, mes) }).map((dia) => ({ ano, mes, dia })),
      ),
      fc.integer({ min: -4000, max: 4000 }),
      (ref, delta) => {
        const alvoDias = dias(ref) + delta;
        const alvo = new Date(alvoDias * 86_400_000);
        const iso = alvo.toISOString().slice(0, 10);
        const texto = semRelogio(() => formatarDataRelativa(iso, paraIso(ref)));
        const n = Math.abs(delta);
        const esperado =
          delta === 0
            ? "hoje"
            : delta === -1
              ? "ontem"
              : delta === 1
                ? "amanhã"
                : delta < 0
                  ? `há ${formatarNumero(n)} dias`
                  : `em ${formatarNumero(n)} dias`;
        assert.equal(texto, esperado);
      },
    ),
  );
  // Referência ausente ou inválida: travessão, sem recorrer ao dia de hoje.
  rodar(
    fc.property(dataQualquer, fc.oneof(fc.constant(undefined), fc.constant(null), fc.string()), (d, ref) => {
      fc.pre(!/^\d{4}-\d{2}-\d{2}/.test(ref ?? ""));
      assert.equal(semRelogio(() => formatarDataRelativa(paraIso(d), ref)), SEM_VALOR);
    }),
  );
});

// -------------------------------------------------------------- quantidade

test("Feature: olist-frontend-identidade-visual, Property F15: singular só para 1 e -1, plural nos demais", () => {
  rodar(
    fc.property(fc.integer({ min: -1_000_000, max: 1_000_000 }), (q) => {
      const texto = formatarQuantidade(q, "pedido");
      assert.equal(texto, `${formatarNumero(q)} ${Math.abs(q) === 1 ? "pedido" : "pedidos"}`);
      assert.equal(pluralizar(q, "item", "itens"), Math.abs(q) === 1 ? "item" : "itens");
    }),
  );
});

// ------------------------------------------------- defeito encontrado (a corrigir)
// BUG-FMT-1, dono: dev-frontend. NÃO corrigido por qa-testes. Marcado como `todo`: o
// runner o executa e o relata, mas a falha não derruba `npm test`. Quando o dev-frontend
// corrigir, remover a opção `todo` para o teste passar a valer como regressão.
// Contraexemplo mínimo: formatarMoeda(1e21) devolve "R$ 1e+21". `toFixed` usa notação
// científica a partir de 1e21; a saída não segue "R$ 1.234,56", não tem vírgula decimal e
// interpretarNumero() devolve null para ela (round-trip quebra). Vale também para
// formatarNumero e formatarPercentual. Valores reais em BRL ficam muito abaixo disso, então
// a gravidade é baixa; o esperado é limitar o valor ou formatar sem `toFixed`.
test(
  "Feature: olist-frontend-identidade-visual, Property F9: moeda de qualquer valor finito segue R$ 1.234,56 (BUG-FMT-1)",
  { todo: "BUG-FMT-1: formatarMoeda(1e21) devolve 'R$ 1e+21'; reportado ao dev-frontend" },
  () => {
    rodar(
      fc.property(
        fc.double({ min: 1e21, max: Number.MAX_VALUE, noNaN: true }),
        fc.boolean(),
        (v, negativo) => {
          assert.match(formatarMoeda(negativo ? -v : v), ESTRUTURA_MOEDA);
        },
      ),
    );
  },
);

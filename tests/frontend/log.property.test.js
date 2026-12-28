// Propriedades da tarefa principal 22.3 (tela Log/Auditoria), com fast-check e no mínimo 100 execuções cada.
//
// Feature: olist-ai-agents-marketplace, Property 44: Segredos nunca vazam (lado da simulação e do Painel: o seller nunca recebe `cliente_pseudo` nem entrada do Grupo_Controle em `GET /v1/log`).
// Feature: olist-ai-agents-marketplace, Property 54: Métricas por agente (lado do Painel: cada taxa recebida aparece formatada, sem recálculo, e sem base vira o motivo).
// Feature: olist-frontend-identidade-visual, Property F13: Nenhuma saída com valor técnico (taxa, indicador, valor de parâmetro e mês).
// Feature: olist-frontend-identidade-visual, Property F14: Data relativa só pela Data_Referencia (meses do filtro contados a partir dela, sem ler a data atual).
// Feature: olist-frontend-identidade-visual, Property F15: Singular só para 1 (resumo dos registros).
// Propriedades sem número: paginação por cursor do log (Req 22.14) e abas WAI-ARIA (FE Req 20.1 a 20.4).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { criarApiSimulada, EVENTOS_SO_ADMINISTRADOR } from "../../Prototipo/api-simulada.js";
import { abas, abaPorTecla } from "../../Prototipo/components/abas.js";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { formatarPercentual } from "../../Prototipo/lib/formatacao.js";
import { TEXTOS } from "../../Prototipo/views/_textos.js";
import { consultaDoLog, mesesAte, painelMetricas, resumoDosEventos, rotuloDoMes, textoDaTaxa, textoDoIndicador, textoDoValorParametro, TODOS_OS_MESES, UNIDADE_DO_INDICADOR } from "../../Prototipo/views/log.js";

const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const RUNS = { numRuns: 150 };
const ADM = { papel: "administrador" };
const TECNICO = /NaN|undefined|null|Infinity|Invalid|\[object/;
const novaApi = () => criarApiSimulada({ dados: structuredClone(DADOS) });
const AGENTES = ["amigao", "reviews_alertas", "mercado", "reativacao"];

/** Ações de feedback (não mudam o Card) em Cards aleatórios, para o log crescer de forma variada. */
async function comAcoes(api, sequencia) {
  for (const [i, indice] of sequencia.entries()) {
    const c = DADOS.cards[indice % DADOS.cards.length];
    const card = await api.obterCard(c.card_id);
    await api.enviarAcao({ id_acao: `p-${i}`, tipo: i % 2 ? "feedback_util" : "feedback_nao_util", card_id: card.card_id, versao_card: card.versao_card, payload: {}, ator: { usuario_id: `seller:${card.seller_id}`, papel: "seller" } });
  }
}
/** Percorre todas as páginas seguindo `proximo_cursor`. */
async function todasAsPaginas(api, consulta) {
  const itens = [];
  const totais = new Set();
  let cursor;
  for (let n = 0; n < 200; n++) {
    const r = await api.consultarLog({ ...consulta, ...(cursor ? { cursor } : {}) });
    itens.push(...r.itens);
    totais.add(r.total);
    if (!r.proximo_cursor) return { itens, totais };
    assert.ok(r.itens.length === consulta.limite, "página intermediária cheia");
    cursor = r.proximo_cursor;
  }
  return assert.fail("cursor sem fim");
}

test("Req 22.14 (propriedade sem número): seguir o cursor devolve cada entrada uma vez, na ordem fixa, com o total constante", async () => {
  await fc.assert(
    fc.asyncProperty(fc.array(fc.nat(), { maxLength: 12 }), fc.integer({ min: 1, max: 30 }), fc.boolean(), async (sequencia, limite, admin) => {
      const api = novaApi();
      await comAcoes(api, sequencia);
      const consulta = admin ? { ...ADM, limite } : { sellerId: DADOS.personas[0].seller_id, limite };
      const { itens, totais } = await todasAsPaginas(api, consulta);
      const inteira = await api.consultarLog({ ...consulta, limite: 100 });
      assert.equal(totais.size, 1);
      assert.equal(itens.length, [...totais][0]);
      assert.equal(new Set(itens.map((e) => e.id)).size, itens.length, "sem repetição");
      assert.deepEqual(itens.map((e) => e.id), inteira.itens.map((e) => e.id).slice(0, itens.length), "mesma ordem da página única");
      const chave = (e) => [e.ts, Number(e.id.slice(4))];
      for (let i = 1; i < itens.length; i++) {
        const [a, b] = [chave(itens[i - 1]), chave(itens[i])];
        assert.ok(a[0] > b[0] || (a[0] === b[0] && a[1] > b[1]), "ts e id decrescentes");
      }
    }),
    { numRuns: 100 },
  );
});

test("Feature: olist-ai-agents-marketplace, Property 44 (simulação): o seller nunca recebe cliente_pseudo nem o Grupo_Controle", async () => {
  await fc.assert(
    fc.asyncProperty(fc.array(fc.nat(), { maxLength: 10 }), fc.constantFrom(...DADOS.personas.map((p) => p.seller_id)), fc.option(fc.constantFrom(...AGENTES), { nil: undefined }), async (sequencia, sellerId, agente) => {
      const api = novaApi();
      await comAcoes(api, sequencia);
      const r = await api.consultarLog({ sellerId, agente, limite: 100 });
      const texto = JSON.stringify(r.itens);
      return !/cp1_/i.test(texto) && !r.itens.some((e) => EVENTOS_SO_ADMINISTRADOR.includes(e.tipo_evento)) && r.itens.every((e) => !("prompt" in e) && !("resposta" in e));
    }),
    { numRuns: 100 },
  );
});

test("Feature: olist-ai-agents-marketplace, Property 54 (Painel): cada taxa recebida aparece formatada e a sem base vira o motivo", () => {
  const taxa = fc.oneof(fc.record({ valor: fc.double({ min: 0, max: 1, noNaN: true }), motivo: fc.constant(null) }), fc.record({ valor: fc.constant(null), motivo: fc.constantFrom("sem_base", "sem_fonte", "amostra_baixa") }));
  const agente = (a) =>
    fc.record({
      agente: fc.constant(a),
      confianca: fc.record({ alta: fc.nat(500), media: fc.nat(500), baixa: fc.nat(500), dados_insuficientes: taxa }),
      precisao: taxa,
      adocao: taxa,
      escalonamento: a === "reviews_alertas" ? taxa : fc.constant(null),
      reativacao: fc.constant(null),
      llm: fc.constant([]),
    });
  fc.assert(
    fc.property(fc.subarray(AGENTES, { minLength: 1 }).chain((as) => fc.tuple(...as.map(agente))), (agentes) => {
      const h = paraHtml({ tag: "div", attrs: {}, filhos: painelMetricas({ metricas: { periodo: "2018-10", agentes } }).filter(Boolean) });
      const esperado = (t) => (t.valor === null ? TEXTOS.log.taxa[t.motivo] : formatarPercentual(t.valor * 100));
      const linhas = h.split('<tr role="row" data-linha="').slice(1);
      return agentes.every((a) => {
        const linha = linhas.find((l) => l.startsWith(`${a.agente}"`));
        return linha && [a.precisao, a.adocao, a.confianca.dados_insuficientes].every((t) => linha.includes(`>${esperado(t)}<`));
      }) && (h.match(/class="grafico__item"/g) ?? []).length === agentes.length * 3;
    }),
    RUNS,
  );
});

test("Feature: olist-frontend-identidade-visual, Property F13: taxa, indicador, valor de parâmetro e mês nunca mostram valor técnico", () => {
  fc.assert(
    fc.property(fc.anything(), fc.anything(), fc.constantFrom(...Object.keys(UNIDADE_DO_INDICADOR), "outro"), (a, b, indicador) => {
      const saidas = [textoDaTaxa(a), textoDaTaxa({ valor: a, motivo: b }), textoDoIndicador(indicador, a), textoDoValorParametro(a), textoDoValorParametro([a, b].filter((v) => typeof v === "number" || typeof v === "string")), rotuloDoMes(typeof a === "string" ? a : "2018-10")];
      return saidas.every((s) => typeof s === "string" && (!TECNICO.test(s) || [a, b].some((v) => typeof v === "string" && s.includes(v))));
    }),
    { numRuns: 300 },
  );
  fc.assert(
    fc.property(fc.oneof(fc.double(), fc.constant(NaN), fc.constant(Infinity), fc.constant(null), fc.constant(undefined)), (v) => !TECNICO.test(textoDoIndicador("recompra", v)) && !TECNICO.test(textoDaTaxa({ valor: v, motivo: null })) && !TECNICO.test(textoDoValorParametro(v))),
    RUNS,
  );
});

test("Feature: olist-frontend-identidade-visual, Property F14: os meses do filtro contam para trás a partir da Data_Referencia, sem ler a data atual", () => {
  const agora = Date.now;
  Date.now = () => assert.fail("leu Date.now");
  try {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 9999 }), fc.integer({ min: 1, max: 12 }), fc.integer({ min: 1, max: 28 }), fc.integer({ min: 1, max: 30 }), (ano, mes, dia, quantos) => {
        const ref = `${String(ano).padStart(4, "0")}-${String(mes).padStart(2, "0")}-${String(dia).padStart(2, "0")}`;
        const meses = mesesAte(ref, quantos);
        if (meses[0] !== ref.slice(0, 7)) return false;
        if (meses.length !== Math.min(quantos, (ano - 1) * 12 + mes)) return false;
        for (let i = 1; i < meses.length; i++) {
          const [a1, m1] = meses[i - 1].split("-").map(Number);
          const [a2, m2] = meses[i].split("-").map(Number);
          if (a1 * 12 + m1 - (a2 * 12 + m2) !== 1) return false;
        }
        return meses.every((m) => /^\d{4}-(0[1-9]|1[0-2])$/.test(m));
      }),
      RUNS,
    );
  } finally {
    Date.now = agora;
  }
});

test("Feature: olist-frontend-identidade-visual, Property F15: o resumo usa 'registro' só para 1", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 5000 }), fc.integer({ min: 0, max: 5000 }), (mostrados, extra) => {
      const total = mostrados + extra;
      const r = resumoDosEventos({ mostrados, total });
      return total === 1 ? r.endsWith(" 1 registro") : r.endsWith(" registros");
    }),
    RUNS,
  );
  assert.equal(resumoDosEventos({ mostrados: 0, total: 0 }), "");
});

test("consultaDoLog (propriedade sem número): o seller sempre vai com o próprio seller_id e o Administrador nunca manda seller_id", () => {
  const texto = fc.oneof(fc.constant(""), fc.constant("   "), fc.string({ maxLength: 20 }));
  fc.assert(
    fc.property(fc.boolean(), fc.stringMatching(/^[a-z0-9_]{1,32}$/), fc.record({ agente: fc.option(fc.constantFrom(...AGENTES), { nil: null }), periodo: fc.oneof(texto, fc.constant(TODOS_OS_MESES), fc.constant("2018-10")), tipo: texto, correlacao: texto }), (admin, sellerId, sel) => {
      const c = consultaDoLog({ admin, sellerId, sel });
      const semVazio = Object.values(c).every((v) => !(typeof v === "string" && v.trim() === ""));
      const papel = admin ? c.papel === "administrador" && !("sellerId" in c) : c.papel === "seller" && c.sellerId === sellerId;
      return semVazio && papel && c.periodo !== TODOS_OS_MESES && Number.isInteger(c.limite);
    }),
    RUNS,
  );
});

test("abas (propriedade sem número): uma só aba ativa, tabindex móvel, painéis ligados e teclado com volta", () => {
  fc.assert(
    fc.property(fc.uniqueArray(fc.stringMatching(/^[a-z]{1,8}$/), { minLength: 1, maxLength: 7 }), fc.nat(), fc.constantFrom("ArrowRight", "ArrowLeft", "Home", "End"), (chaves, i, tecla) => {
      const ativa = chaves[i % chaves.length];
      const h = paraHtml(abas({ id: "a", rotulo: "Seções", itens: chaves.map((chave) => ({ chave, rotulo: chave })), selecionada: ativa }));
      const ok =
        (h.match(/aria-selected="true"/g) ?? []).length === 1 &&
        (h.match(/role="tab"[^>]*tabindex="0"/g) ?? []).length === 1 &&
        h.includes(`id="a-aba-${ativa}" aria-selected="true" aria-controls="a-painel-${ativa}" tabindex="0"`) &&
        (h.match(/role="tabpanel"[^>]*hidden/g) ?? []).length === chaves.length - 1 &&
        chaves.every((c) => h.includes(`id="a-painel-${c}" aria-labelledby="a-aba-${c}"`));
      const n = chaves.length;
      const prox = abaPorTecla(tecla, i % n, n);
      const esperado = { ArrowRight: (i % n + 1) % n, ArrowLeft: (i % n - 1 + n) % n, Home: 0, End: n - 1 }[tecla];
      return ok && prox === esperado;
    }),
    RUNS,
  );
});

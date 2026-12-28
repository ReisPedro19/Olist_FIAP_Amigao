// Testes de propriedade da tela e da API simulada da Reativação (tarefa 20.5; Req 43.1 a 43.11, 19.10;
// FE Req 25.1, 25.6; R-13, R-16). Cada propriedade roda com no mínimo 100 iterações (DoD do time).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { ACOES_CONHECIDAS } from "../../Prototipo/components/acoes.js";
import { contarCaracteres } from "../../Prototipo/components/formulario.js";
import { MOTIVOS_EXCLUSAO, criarApiSimulada, revisarMensagemReativacao } from "../../Prototipo/api-simulada.js";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { cardMensagem, excedeLimite } from "../../Prototipo/views/_cards.js";
import { linhaDoCliente } from "../../Prototipo/views/reativacao.js";

const RUNS = { numRuns: 150 };
const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const SELLER = "seller_001";
const CARD = DADOS.cards.find((c) => c.card_id === "card-reativacao-0001");
const ATOR = { usuario_id: `seller:${SELLER}`, papel: "seller" };
const html = (nos) => paraHtml({ tag: "div", attrs: {}, filhos: [nos].flat().filter(Boolean) });
const pseudo = (n) => `cp1_${n.toString(16).padStart(32, "0")}`;
/** Datas de poucas opções e scores com empate, para exercitar todos os desempates da D-A3. */
const dataArb = fc.constantFrom("2018-08-01", "2018-08-15", "2018-09-01", "2018-10-30");
const scoreArb = fc.constantFrom(0, 0.004, 0.1, 0.1, 0.25);
const linhaArb = fc.record({
  n: fc.integer({ min: 1, max: 5000 }),
  elegivel: fc.boolean(),
  janela_abre_em: dataArb,
  score_propensao: scoreArb,
  motivo: fc.constantFrom(...MOTIVOS_EXCLUSAO),
  agendamento: fc.constantFrom(null, "janela_fechada", "ja_enviado_no_mes"),
});
const filaArb = fc.uniqueArray(linhaArb, { selector: (l) => l.n, maxLength: 60 });
const comoLinha = (l) => ({
  cliente_pseudo: pseudo(l.n),
  seller_id: SELLER,
  cluster_rfm: "recente_alto_valor",
  categoria_principal: "relogios_presentes",
  score_propensao: l.score_propensao,
  janela: { inicio_dias: 4, fim_dias: 120 },
  janela_abre_em: l.janela_abre_em,
  elegivel: l.elegivel,
  contato: { opt_in: l.elegivel, bloqueio: l.elegivel ? null : l.motivo },
  motivo_agendamento: l.elegivel ? l.agendamento : undefined,
  card_id: null,
});
/** Lê a lista inteira seguindo `proximo_cursor`, como a tela faz com "ver mais". */
async function todasAsPaginas(api, status, limite) {
  const itens = [];
  const totais = new Set();
  let cursor = null;
  for (let n = 0; n < 1000; n++) {
    const p = await api.listarFilaReativacao({ sellerId: SELLER, status, limite, cursor });
    assert.ok(p.itens.length <= limite);
    itens.push(...p.itens);
    totais.add(p.total);
    cursor = p.proximo_cursor;
    if (cursor === null) return { itens, totais };
    assert.ok(p.itens.length === limite, "página do meio vem cheia");
  }
  throw new Error("o cursor não terminou");
}
const ordemD_A3 = (a, b) => (a.abertura_janela < b.abertura_janela ? -1 : a.abertura_janela > b.abertura_janela ? 1 : b.score_propensao - a.score_propensao || (a.cliente_pseudo < b.cliente_pseudo ? -1 : 1));

test("Apoio à Property 67 (api.js simulado; a Property 67 do servidor está em tests/propriedades/test_ordenacao.py): a fila da Reativação segue a abertura da janela e o score decrescente, sem o Grupo_Controle, e o cursor percorre tudo uma vez", async () => {
  await fc.assert(
    fc.asyncProperty(filaArb, fc.integer({ min: 1, max: 25 }), fc.integer({ min: 0, max: 9 }), async (linhas, limite, controle) => {
      const dados = { ...structuredClone(DADOS), reativacao_fila: linhas.map(comoLinha), reativacao_controle: { [SELLER]: controle } };
      const api = criarApiSimulada({ dados });
      const eleg = await todasAsPaginas(api, "elegivel", limite);
      const excl = await todasAsPaginas(api, "excluido", limite);
      const esperadoEleg = linhas.filter((l) => l.elegivel).length;
      assert.deepEqual([...eleg.totais], [esperadoEleg], "total estável entre as páginas");
      assert.deepEqual([...excl.totais], [linhas.length - esperadoEleg]);
      assert.equal(eleg.itens.length, esperadoEleg, "cada elegível uma vez");
      assert.equal(new Set(eleg.itens.map((i) => i.cliente_pseudo)).size, esperadoEleg, "sem repetir entre páginas");
      assert.deepEqual(eleg.itens, [...eleg.itens].sort(ordemD_A3), "ordem D-A3");
      assert.deepEqual(excl.itens.map((i) => i.cliente_pseudo), excl.itens.map((i) => i.cliente_pseudo).sort(), "excluídos por pseudônimo");
      assert.ok(excl.itens.every((i) => MOTIVOS_EXCLUSAO.includes(i.motivo_exclusao) && i.card_id === null && i.abertura_janela === null));
      const resumo = await api.obterResumoReativacao({ sellerId: SELLER });
      assert.deepEqual([resumo.elegiveis, resumo.excluidos, resumo.controle], [esperadoEleg, linhas.length - esperadoEleg, controle]);
      assert.ok(!JSON.stringify(resumo).includes("cp1_"), "o controle e os clientes nunca são listados no resumo (R-16)");
      // Determinística: a mesma entrada dá a mesma lista.
      assert.deepEqual((await todasAsPaginas(criarApiSimulada({ dados }), "elegivel", limite)).itens, eleg.itens);
    }),
    RUNS,
  );
});

const acoesArb = fc.uniqueArray(fc.constantFrom(...ACOES_CONHECIDAS), { maxLength: ACOES_CONHECIDAS.length });
const acoesRenderizadas = (h) => [...h.matchAll(/<button[^>]*\sdata-acao="([a-z_]+)"/g)].map((m) => m[1]);
test("Feature: olist-frontend-identidade-visual, Property F8: o Card da mensagem de reativação mostra exatamente `acoes_permitidas`, também com o aprovar bloqueado", () => {
  fc.assert(
    fc.property(acoesArb, fc.constantFrom("sugerida", "aprovada", "rejeitada", "contato_confirmado"), fc.option(fc.string({ maxLength: 400 }), { nil: null }), (acoes, estado, texto) => {
      const c = { ...structuredClone(CARD), estado, acoes_permitidas: acoes, corpo: { ...structuredClone(CARD.corpo), status: estado } };
      const h = html(cardMensagem(c, { checks: new Map(), textoEditado: texto }));
      const renderizadas = acoesRenderizadas(h);
      assert.deepEqual([...renderizadas].sort(), [...acoes].sort());
    }),
    RUNS,
  );
});

test("Feature: olist-ai-agents-marketplace, Property 57: o contador de caracteres conta code points e o aprovar fica bloqueado exatamente acima de 300 (Req 43.3, 43.4)", () => {
  const textoArb = fc.oneof(fc.string({ maxLength: 320 }), fc.string({ unit: "grapheme", minLength: 290, maxLength: 310 }), fc.integer({ min: 295, max: 305 }).map((n) => "é".repeat(n)), fc.integer({ min: 145, max: 155 }).map((n) => "😀".repeat(n)));
  fc.assert(
    fc.property(textoArb, (texto) => {
      const excede = [...texto].length > 300;
      assert.equal(contarCaracteres(texto), [...texto].length);
      assert.equal(excedeLimite(texto, 300), excede);
      const h = html(cardMensagem(CARD, { checks: new Map(), textoEditado: texto }));
      const botao = h.match(/<button[^>]*data-acao="aprovar"[^>]*>/)[0];
      assert.equal(/\sdisabled/.test(botao), excede, "aprovar bloqueado se e só se passa de 300");
      assert.ok(h.includes(`${contarCaracteres(texto).toLocaleString("pt-BR")} de 300 caracteres`), "contador n de 300");
    }),
    RUNS,
  );
});

/** Frases do S6 de referência: cada uma passa ou reprova por um motivo conhecido. */
const FRASES = ["Fique à vontade para usar quando quiser.", "Olá, tudo bem?", "Você pode usar um cupom de 10% de desconto.", "Use o cupom de 60% de desconto.", "Fale comigo em ana@exemplo.com.", "Acesse www.loja.com.br.", "Garantimos a entrega.", "Aproveite hoje.", "Informe o seu CPF.", "OLÁ.", "Oi!!", "Use <falta_cupom>.", "Compre 2 unidades.", "Obrigado pela preferência."];
test("Feature: olist-frontend-identidade-visual, Property F5: texto editado reprovado no S6 nunca vira a mensagem atual, e o aprovado vira", async () => {
  await fc.assert(
    fc.asyncProperty(fc.array(fc.constantFrom(...FRASES), { minLength: 1, maxLength: 6 }), fc.constantFrom("editar", "aprovar"), async (frases, acao) => {
      const texto = frases.join(" ");
      const api = criarApiSimulada({ dados: structuredClone(DADOS) });
      const antes = await api.obterCard(CARD.card_id);
      const checks = revisarMensagemReativacao(texto, antes.corpo.oferta);
      const envio = api.enviarAcao({ id_acao: `p-${Math.random()}`, tipo: acao, card_id: CARD.card_id, versao_card: antes.versao_card, payload: { texto_editado: texto, preco: null }, ator: ATOR });
      if (checks.length > 0) {
        await assert.rejects(envio, (e) => e.status === 422 && e.codigo === "VALIDACAO_TEXTO" && JSON.stringify(e.detalhes.map((d) => d.motivo)) === JSON.stringify(checks));
        const depois = await api.obterCard(CARD.card_id);
        assert.deepEqual([depois.versao_card, depois.corpo.mensagem.texto], [antes.versao_card, antes.corpo.mensagem.texto]);
      } else {
        const r = await envio;
        assert.equal(r.card.corpo.mensagem.texto, texto);
        assert.equal(r.card.corpo.mensagem.caracteres, [...texto].length);
      }
    }),
    RUNS,
  );
});

test("Feature: olist-frontend-identidade-visual, Property F6: a linha da fila identifica o cliente só pelo final do `cliente_pseudo` e nunca vira marcação", () => {
  fc.assert(
    fc.property(fc.integer({ min: 0, max: 2 ** 31 }), fc.string(), fc.string(), fc.boolean(), (n, motivo, categoria, excluido) => {
      const item = excluido ? { cliente_pseudo: pseudo(n), motivo_exclusao: motivo || "sem_opt_in", origem_exclusao: "reviews_alertas" } : { cliente_pseudo: pseudo(n), abertura_janela: "2018-08-28", cluster_rfm: motivo, categoria_principal: "x", score_propensao: 0.1, motivo_exclusao: null };
      const l = linhaDoCliente(item, { nomes: new Map([["x", categoria]]) });
      const h = html([l.titulo, l.resumo, l.meta, ...(l.selos ?? [])].filter(Boolean));
      assert.ok(!h.includes(pseudo(n)), "o pseudônimo inteiro não aparece");
      assert.ok(l.titulo.endsWith(pseudo(n).slice(-4)));
      assert.ok(!/<(?!\/?(?:div|span|svg|use)\b)/.test(h), "texto da API não vira tag");
    }),
    RUNS,
  );
});

// Teste de propriedade do componente `acoes` (FE Req 25.1, 25.3; tarefa fe 2.14; Property F8).
// Cada propriedade roda com no mínimo 100 iterações (DoD do time).
import { test } from "node:test";
import assert from "node:assert/strict";
import fc from "fast-check";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { criarEstado } from "../../Prototipo/state.js";
import { card as cardNo } from "../../Prototipo/components/card.js";
import { modalDeConfirmacao } from "../../Prototipo/components/modal.js";
import { opcoesDaConfirmacao } from "../../Prototipo/components/modal.js";
import { ACOES_CONHECIDAS, ACOES_DE_FEEDBACK, acoesDoCard, criarControladorDeAcoes } from "../../Prototipo/components/acoes.js";
const RUNS = { numRuns: 200 };
const TIPOS = ["amigao", "review_caso", "mercado_oportunidade", "reativacao_mensagem"];
const ESTADOS = ["analisado", "invalido", "decidido", "aberto", "em_tratamento", "escalado", "resolvido", "nova", "interesse", "seguida", "ignorada", "sugerida", "aprovada", "rejeitada", "contato_confirmado", "indisponivel"];
const SO_FEEDBACK = [...ACOES_DE_FEEDBACK];
/** Lista de ações sem repetição, na ordem gerada. Inclui `registrar_pedido_opt_out` e as de feedback em qualquer posição. */
const listaDeAcoes = fc.uniqueArray(fc.constantFrom(...ACOES_CONHECIDAS), { maxLength: ACOES_CONHECIDAS.length });
const cardArb = fc.record({
  card_id: fc.stringMatching(/^[a-z0-9-]{3,12}$/),
  versao_card: fc.integer({ min: 1, max: 99 }),
  tipo: fc.constantFrom(...TIPOS),
  estado: fc.constantFrom(...ESTADOS),
  acoes_permitidas: listaDeAcoes,
});
/** Ações que aparecem na marcação, na ordem do documento. */
const acoesRenderizadas = (nos) => [...paraHtml({ tag: "div", attrs: {}, filhos: nos.filter(Boolean) }).matchAll(/<button[^>]*\sdata-acao="([a-z_]+)"/g)].map((m) => m[1]);
test("Feature: olist-frontend-identidade-visual, Property F8: o componente `acoes` renderiza exatamente `acoes_permitidas`", () => {
  fc.assert(
    fc.property(cardArb, (c) => {
      const renderizadas = acoesRenderizadas(acoesDoCard(c));
      // Mesmo conjunto e mesma quantidade (sem repetir nem perder). O componente agrupa as ações do Card
      // antes dos controles de feedback e mantém a ordem recebida dentro de cada grupo.
      assert.equal(renderizadas.length, c.acoes_permitidas.length);
      assert.deepEqual([...renderizadas].sort(), [...c.acoes_permitidas].sort());
      const doCard = c.acoes_permitidas.filter((a) => !ACOES_DE_FEEDBACK.includes(a));
      const feedback = c.acoes_permitidas.filter((a) => ACOES_DE_FEEDBACK.includes(a));
      assert.deepEqual(renderizadas, [...doCard, ...feedback]);
      assert.ok(renderizadas.every((a) => c.acoes_permitidas.includes(a)), "nenhuma ação a mais");
      assert.ok(c.acoes_permitidas.every((a) => renderizadas.includes(a)), "nenhuma ação a menos");
    }),
    RUNS,
  );
});
test("Feature: olist-frontend-identidade-visual, Property F8: `registrar_pedido_opt_out` aparece se e só se está permitida, e o diálogo de confirmação não entra na conta", () => {
  fc.assert(
    fc.property(cardArb, (c) => {
      const antes = acoesRenderizadas(acoesDoCard(c));
      const comOptOut = c.acoes_permitidas.includes("registrar_pedido_opt_out");
      assert.equal(antes.includes("registrar_pedido_opt_out"), comOptOut);
      // O diálogo (botões "cancelar" e "parar de contatar") é montado só depois do clique e fica fora do Card.
      const dialogo = paraHtml(modalDeConfirmacao({ id: "m", ...opcoesDaConfirmacao("registrar_pedido_opt_out") }));
      assert.match(dialogo, /role="dialog"/);
      assert.equal(acoesRenderizadas([modalDeConfirmacao({ id: "m", ...opcoesDaConfirmacao("registrar_pedido_opt_out") })]).length, 0, "o diálogo não tem botões com data-acao");
      assert.deepEqual(acoesRenderizadas(acoesDoCard(c)), antes, "renderizar o diálogo não muda a lista do Card");
      // No Card completo, a contagem de ações continua igual à lista, sem contar os botões do diálogo.
      const completo = paraHtml(cardNo({ agente: "reviews", id: c.card_id, titulo: "Caso", confianca: "alta", acoes: acoesDoCard(c), feedback: false }));
      assert.equal((completo.match(/\sdata-acao="/g) ?? []).length, c.acoes_permitidas.length);
    }),
    RUNS,
  );
});
test("Feature: olist-frontend-identidade-visual, Property F8: em estado terminal só o feedback aparece (Req 25.3)", () => {
  fc.assert(
    fc.property(fc.constantFrom(...TIPOS), fc.constantFrom(...ESTADOS), fc.shuffledSubarray(SO_FEEDBACK, { minLength: 0, maxLength: 2 }), (tipo, estado, feedback) => {
      const c = { card_id: "x", versao_card: 1, tipo, estado, acoes_permitidas: feedback };
      const r = acoesRenderizadas(acoesDoCard(c));
      assert.deepEqual(r, feedback);
      assert.ok(r.every((a) => ACOES_DE_FEEDBACK.includes(a)));
    }),
    RUNS,
  );
});
test("Feature: olist-frontend-identidade-visual, Property F8: o estado aparece em texto e a ordem das ações não muda o conjunto", () => {
  fc.assert(
    fc.property(cardArb, fc.integer(), (c, semente) => {
      const html = paraHtml({ tag: "div", attrs: {}, filhos: acoesDoCard(c).filter(Boolean) });
      assert.match(html, /<p class="acoes__estado texto-meta" data-estado="[a-z_]+">Estado: [^<]+<\/p>/);
      const embaralhada = fc.sample(fc.shuffledSubarray(c.acoes_permitidas, { minLength: c.acoes_permitidas.length, maxLength: c.acoes_permitidas.length }), { seed: semente, numRuns: 1 })[0];
      const r = acoesRenderizadas(acoesDoCard({ ...c, acoes_permitidas: embaralhada }));
      assert.deepEqual([...r].sort(), [...c.acoes_permitidas].sort());
    }),
    RUNS,
  );
});
test("Feature: olist-frontend-identidade-visual, Property F8: ação fora de `acoes_permitidas` nunca chega à API", async () => {
  await fc.assert(
    fc.asyncProperty(cardArb, fc.constantFrom(...ACOES_CONHECIDAS), async (c, acao) => {
      fc.pre(!c.acoes_permitidas.includes(acao));
      const estado = criarEstado();
      estado.aplicarCard(c);
      let chamadas = 0;
      const controlador = criarControladorDeAcoes({
        api: { enviarAcao: async () => (chamadas++, { card: c }), obterCard: async () => c },
        estado,
        confirmar: async () => true,
        notificar: () => {},
        ator: () => ({ usuario_id: "seller:s", papel: "seller" }),
      });
      const r = await controlador.executar({ card: c, acao });
      assert.equal(r.resultado, "nao_permitida");
      assert.equal(chamadas, 0);
    }),
    RUNS,
  );
});
test("Feature: olist-frontend-identidade-visual, Property F8: ação desconhecida ou repetida em `acoes_permitidas` é recusada, nunca ignorada", () => {
  fc.assert(
    fc.property(cardArb, fc.constantFrom("apagar_tudo", "opt_out", "aprovar_tudo"), (c, intrusa) => {
      assert.throws(() => acoesDoCard({ ...c, acoes_permitidas: [...c.acoes_permitidas, intrusa] }), RangeError);
      fc.pre(c.acoes_permitidas.length > 0);
      assert.throws(() => acoesDoCard({ ...c, acoes_permitidas: [...c.acoes_permitidas, c.acoes_permitidas[0]] }), RangeError);
    }),
    RUNS,
  );
});

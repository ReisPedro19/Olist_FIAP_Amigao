// Testes da tarefa FE 3.2 (FE Req 6.2, 6.6, 6.7, 6.8): os dados da tela Início são calculados no lado
// "servidor" da API simulada (indicadores, ordem das prioridades, prévias); o Painel só exibe.
// A montagem da tela em navegador está em axe/inicio-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { criarApiSimulada, nivelDePrioridade } from "../../Prototipo/api-simulada.js";
import { criarEstado } from "../../Prototipo/state.js";
const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const novaApi = (opcoes = {}) => criarApiSimulada({ dados: DADOS, ...opcoes });
const SELLER = "seller_001";
test("até 3 prioridades na ordem de níveis: escalado, severidade alta, mensagem a aprovar, oportunidade nova (Req 6.6)", async () => {
  const inicio = await novaApi().obterInicio({ sellerId: SELLER });
  assert.ok(inicio.prioridades.length <= 3);
  assert.deepEqual(
    inicio.prioridades.map((p) => p.agente),
    ["reviews_alertas", "reativacao", "mercado"],
  );
  assert.ok(inicio.prioridades.every((p) => typeof p.card_id === "string" && p.titulo.length > 0));
});
test("Property: a ordem das prioridades nunca desce de nível, mesmo com as ações mudando os Cards (Req 6.6)", async () => {
  await fc.assert(
    fc.asyncProperty(fc.subarray(DADOS.cards.map((c) => c.card_id)), async (removidos) => {
      const dados = { ...DADOS, cards: DADOS.cards.filter((c) => !removidos.includes(c.card_id)) };
      const inicio = await criarApiSimulada({ dados }).obterInicio({ sellerId: SELLER });
      const porId = new Map(dados.cards.map((c) => [c.card_id, c]));
      const niveis = inicio.prioridades.map((p) => nivelDePrioridade(porId.get(p.card_id)));
      assert.ok(inicio.prioridades.length <= 3);
      assert.ok(niveis.every((n) => n !== null));
      assert.deepEqual(niveis, [...niveis].sort((a, b) => a - b));
      // Quem ficou de fora não tem nível mais urgente que quem entrou.
      const fora = dados.cards.filter((c) => c.seller_id === SELLER && !inicio.prioridades.some((p) => p.card_id === c.card_id) && nivelDePrioridade(c) !== null);
      if (inicio.prioridades.length === 3) for (const c of fora) assert.ok(nivelDePrioridade(c) >= niveis[2]);
    }),
    { numRuns: 100 },
  );
});
test("caso resolvido deixa de ser prioridade; o primeiro destaque é o caso escalado (Req 6.6)", async () => {
  const api = novaApi();
  const antes = await api.obterInicio({ sellerId: SELLER });
  assert.equal(antes.prioridades[0].card_id, "card-review-0002");
  assert.equal(nivelDePrioridade({ tipo: "review_caso", estado: "resolvido", corpo: { classificacao: { severidade: "alta" } } }), null);
});
test("até 4 indicadores com número, rótulo e origem com Data_Referencia (Req 6.2, 6.3)", async () => {
  const inicio = await novaApi().obterInicio({ sellerId: SELLER });
  assert.ok(inicio.indicadores.length >= 1 && inicio.indicadores.length <= 4);
  for (const i of inicio.indicadores) {
    assert.ok(Number.isInteger(i.valor) && i.valor >= 0);
    assert.ok(i.rotulo.length > 0);
    assert.equal(i.origem.data_referencia, DADOS.meta.data_referencia);
  }
  const por = Object.fromEntries(inicio.indicadores.map((i) => [i.id, i.valor]));
  assert.equal(por.casos_em_aberto, 2);
  assert.equal(por.oportunidades_novas, 5);
  assert.equal(por.mensagens_para_aprovar, 1);
});
test("sem Cards (cenário vazio) não há prioridades e os indicadores valem 0 (Req 6.8)", async () => {
  const inicio = await novaApi({ cenario: "vazio" }).obterInicio({ sellerId: SELLER });
  assert.deepEqual(inicio.prioridades, []);
  assert.ok(inicio.indicadores.every((i) => i.valor === 0));
  assert.ok(inicio.agentes.every((a) => a.previa === null));
});
test("agente desabilitado não gera prioridade, indicador nem prévia (Req 6.4)", async () => {
  const api = novaApi();
  api.definirAgenteHabilitado("reviews_alertas", false);
  const inicio = await api.obterInicio({ sellerId: SELLER });
  assert.ok(inicio.prioridades.every((p) => p.agente !== "reviews_alertas"));
  assert.ok(!inicio.indicadores.some((i) => i.id === "casos_em_aberto"));
  const a = inicio.agentes.find((x) => x.agente === "reviews_alertas");
  assert.equal(a.habilitado, false);
  assert.equal(a.previa, null);
});
test("quem não assina o Olist Plus não recebe indicadores nem prioridades de Mercado e Reativação", async () => {
  const naoAssinante = DADOS.personas.find((p) => !p.assinante_olist_plus).seller_id;
  const inicio = await novaApi().obterInicio({ sellerId: naoAssinante });
  assert.ok(!inicio.indicadores.some((i) => ["oportunidades_novas", "mensagens_para_aprovar"].includes(i.id)));
  assert.ok(inicio.prioridades.every((p) => p.agente === "reviews_alertas"));
});
test("o foco do link do Destaque_Agente vale uma vez e some ao trocar a Persona_Seller (Req 6.7, 37.4)", () => {
  const e = criarEstado({ sellerId: "a" });
  e.definirFoco("card-1");
  assert.equal(e.consumirFoco(), "card-1");
  assert.equal(e.consumirFoco(), null);
  e.definirFoco("card-2");
  e.trocarPersona("b");
  assert.equal(e.consumirFoco(), null);
  e.definirFoco("");
  assert.equal(e.consumirFoco(), null);
});

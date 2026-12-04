// Testes de state.js (FE Req 25.7, 37.4 da spec principal; tarefa fe 2.9).
import { test } from "node:test";
import assert from "node:assert/strict";
import fc from "fast-check";
import { RESULTADO, criarEstado } from "../../Prototipo/state.js";
const card = (id, versao, extra = {}) => ({ card_id: id, versao_card: versao, estado: "aberto", ...extra });
test("card novo entra e card com versão maior substitui (Req 25.7)", () => {
  const e = criarEstado();
  assert.equal(e.aplicarCard(card("a", 1)), RESULTADO.NOVO);
  assert.equal(e.aplicarCard(card("a", 2, { estado: "escalado" })), RESULTADO.SUBSTITUIDO);
  assert.equal(e.card("a").estado, "escalado");
});
test("versão igual ou menor é descartada (Req 25.7)", () => {
  const e = criarEstado();
  e.aplicarCard(card("a", 5, { estado: "novo" }));
  assert.equal(e.aplicarCard(card("a", 5, { estado: "outro" })), RESULTADO.DESCARTADO);
  assert.equal(e.aplicarCard(card("a", 4, { estado: "velho" })), RESULTADO.DESCARTADO);
  assert.equal(e.card("a").estado, "novo");
});
test("propriedade: depois de qualquer sequência de eventos, o Card guardado tem a maior versão vista e é o primeiro a atingi-la", () => {
  const evento = fc.record({ id: fc.constantFrom("a", "b", "c"), versao: fc.integer({ min: 1, max: 12 }), marca: fc.integer() });
  fc.assert(
    fc.property(fc.array(evento, { maxLength: 60 }), (eventos) => {
      const e = criarEstado();
      const esperado = new Map();
      for (const ev of eventos) {
        e.aplicarCard(card(ev.id, ev.versao, { marca: ev.marca }));
        const atual = esperado.get(ev.id);
        if (!atual || ev.versao > atual.versao) esperado.set(ev.id, { versao: ev.versao, marca: ev.marca });
      }
      return [...esperado].every(([id, v]) => e.card(id).versao_card === v.versao && e.card(id).marca === v.marca) && e.cards().length === esperado.size;
    }),
    { numRuns: 200 },
  );
});
test("avisa os ouvintes só quando o Card muda", () => {
  const e = criarEstado();
  const vistos = [];
  const cancelar = e.assinar((ev) => vistos.push([ev.tipo, ev.resultado]));
  e.aplicarCard(card("a", 1));
  e.aplicarCard(card("a", 1));
  e.aplicarCard(card("a", 2));
  cancelar();
  e.aplicarCard(card("a", 3));
  assert.deepEqual(vistos, [["card", "novo"], ["card", "substituido"]]);
});
test("Card inválido é recusado", () => {
  const e = criarEstado();
  assert.throws(() => e.aplicarCard(null), TypeError);
  assert.throws(() => e.aplicarCard({ versao_card: 1 }), TypeError);
  assert.throws(() => e.aplicarCard({ card_id: "a" }), RangeError);
  assert.throws(() => e.aplicarCard({ card_id: "a", versao_card: 0 }), RangeError);
  assert.throws(() => e.aplicarCard({ card_id: "a", versao_card: 1.5 }), RangeError);
});
test("trocar a Persona_Seller limpa Cards e textos e avisa para recarregar (Req 37.4)", () => {
  const e = criarEstado({ sellerId: "s1" });
  e.aplicarCard(card("a", 1));
  e.guardarTextoEditado("a", "rascunho");
  const vistos = [];
  e.assinar((ev) => vistos.push(ev));
  assert.equal(e.trocarPersona("s1"), false, "mesma persona: nada acontece");
  assert.equal(vistos.length, 0);
  assert.equal(e.trocarPersona("s2"), true);
  assert.equal(e.sellerId, "s2");
  assert.deepEqual([e.cards().length, e.textoEditado("a"), e.card("a")], [0, null, undefined]);
  assert.deepEqual(vistos, [{ tipo: "persona", sellerId: "s2" }]);
  assert.equal(e.aplicarCard(card("a", 1)), RESULTADO.NOVO, "versão 1 volta a valer depois da troca");
});
test("texto editado é guardado por Card e limpo sob demanda", () => {
  const e = criarEstado();
  assert.equal(e.textoEditado("a"), null);
  e.guardarTextoEditado("a", "oi");
  e.guardarTextoEditado("a", 42);
  assert.equal(e.textoEditado("a"), "oi");
  e.limparTextoEditado("a");
  assert.equal(e.textoEditado("a"), null);
});

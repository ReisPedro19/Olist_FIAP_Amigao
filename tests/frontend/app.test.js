// Testes da tarefa 6.2 (Req 37.1 a 37.4, 37.9, 37.10, 45.1, 45.4): roteamento por hash e casca das telas.
// O comportamento em navegador (foco, título da aba, troca de persona, menu) está em axe/app-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { CARREGADORES, ehHashDeRota, hashDaTela, telaDoHash } from "../../Prototipo/app.js";
import { ID_DAS_TELAS } from "../../Prototipo/components/layout.js";
import { TITULOS } from "../../Prototipo/i18n/pt-BR.js";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { criarEstado } from "../../Prototipo/state.js";
test("toda tela tem rota, carregador e módulo com casca e data-view (Req 37.2, 45.4)", async () => {
  assert.deepEqual(Object.keys(CARREGADORES).sort(), [...ID_DAS_TELAS].sort());
  for (const id of ID_DAS_TELAS) {
    const modulo = await CARREGADORES[id]();
    assert.equal(modulo.id, id);
    const html = paraHtml(modulo.renderizar({ sellerId: "a" }));
    assert.match(html, new RegExp(`data-view="${id}"`));
    assert.equal(html.match(/<h1[ >]/g).length, 1, "um h1 por tela");
    assert.ok(html.includes(TITULOS[id]));
  }
});
test("hash de ida e volta e hash inválido vira null (Req 37.2)", () => {
  for (const id of ID_DAS_TELAS) assert.equal(telaDoHash(hashDaTela(id)), id);
  assert.equal(telaDoHash(""), "inicio");
  assert.equal(telaDoHash("#/"), "inicio");
  assert.equal(telaDoHash("#/desconhecida"), null);
  assert.equal(telaDoHash("#/amigao/extra"), null);
  assert.equal(telaDoHash(undefined), "inicio");
  fc.assert(
    fc.property(fc.string(), (h) => {
      const t = telaDoHash(h);
      return t === null || ID_DAS_TELAS.includes(t);
    }),
    { numRuns: 200 },
  );
});
test("Configurações só abre para o Administrador (Req 37.10)", () => {
  assert.equal(telaDoHash("#/config", { admin: true }), "config");
  assert.equal(telaDoHash("#/config", { admin: false }), null);
  for (const id of ID_DAS_TELAS.filter((i) => i !== "config")) assert.equal(telaDoHash(hashDaTela(id), { admin: false }), id);
});
test("o hash do link 'pular para o conteúdo' não é rota (Req 5.10)", () => {
  assert.equal(ehHashDeRota("#principal"), false);
  assert.equal(ehHashDeRota("#/amigao"), true);
  assert.equal(ehHashDeRota(""), true);
});
test("trocar a persona limpa o estado e avisa para recarregar (Req 37.4)", () => {
  const e = criarEstado({ sellerId: "a" });
  const eventos = [];
  e.assinar((ev) => eventos.push(ev));
  e.aplicarCard({ card_id: "c1", versao_card: 1 });
  assert.equal(e.trocarPersona("b"), true);
  assert.deepEqual(e.cards(), []);
  assert.deepEqual(eventos.at(-1), { tipo: "persona", sellerId: "b" });
});
test("index.html carrega app.js como módulo (Req 45.1)", () => {
  const html = readFileSync(new URL("../../Prototipo/index.html", import.meta.url), "utf8");
  assert.match(html, /<script type="module" src="app\.js"><\/script>/);
  assert.match(html, /<html lang="pt-BR">/);
  assert.ok(!/styles\.css/.test(html));
});

// Tarefa 6.4 (Req 45.5, 38.4): toda tela começa em "carregando" e carrega os dados em `aoMontar`.
test("toda tela começa no estado carregando e expõe aoMontar (Req 45.5, 38.4)", async () => {
  for (const id of ID_DAS_TELAS) {
    const modulo = await CARREGADORES[id]();
    assert.equal(typeof modulo.aoMontar, "function", id);
    assert.match(paraHtml(modulo.renderizar({ sellerId: "seller_001" })), /data-estado-tela="carregando"/, id);
  }
});

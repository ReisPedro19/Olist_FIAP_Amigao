// Testes da tarefa 14.5 (Req 40.1, 40.2, 40.3, 40.7, 39.1, 39.7): o caminho completo do que o seller digita
// até o Card, e o chat do Amigão sobre a análise recém-gerada. Os casos de cada peça isolada estão em
// amigao-tela.test.js, chat.test.js e chat-painel.test.js; a montagem no navegador, em axe/telas-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { criarApiSimulada } from "../../Prototipo/api-simulada.js";
import { AVISOS_CAMPO, CONFIANCA, ERROS_CAMPO } from "../../Prototipo/i18n/pt-BR.js";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { cardAmigao, formularioAmigao, montarFormulario } from "../../Prototipo/views/amigao.js";
const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const novaApi = (o = {}) => criarApiSimulada({ dados: DADOS, agendaChat: async () => {}, ...o });
const DIGITADO = { categoria: "cama_mesa_banho", preco: "120,00", peso_g: "1.200", altura_cm: "10", largura_cm: "30", comprimento_cm: "40", uf_vendedor: "SP" };
const enviar = (api, digitado = DIGITADO, id = "0b6c4c3e-1d2a-4f8b-9c3d-5e6f7a8b9c0d") => api.gerarAnaliseAmigao(montarFormulario(digitado, { sellerId: "seller_001", idFormulario: id }));
const brl = (v) => `R$ ${Number(v).toFixed(2).replace(".", ",").replace(/\B(?=(\d{3})+,)/g, ".")}`;
const dataBr = (iso) => iso.split("-").reverse().join("/");
test("do formulário ao Card: o que o seller digitou volta como Card com Preco_Alvo, faixa, posição, frete, risco, confiança e base (Req 40.1, 40.2)", async () => {
  const { itens } = await novaApi().listarCategorias();
  const form = paraHtml(formularioAmigao({ categorias: itens }));
  for (const nome of Object.keys(DIGITADO)) assert.ok(form.includes(`name="${nome}"`), `campo ${nome}`);
  const card = await enviar(novaApi());
  assert.equal(card.corpo.estado, "analisado");
  assert.equal(card.corpo.cadastro.preco_brl, "120.00");
  assert.equal(card.corpo.cadastro.uf_vendedor, "SP");
  const h = paraHtml(cardAmigao(card));
  const { preco_alvo, faixa, frete, base_preco_alvo: base } = card.corpo;
  assert.ok(h.includes(`>${brl(preco_alvo)}<`), "Preco_Alvo em destaque");
  assert.ok(h.includes(`${brl(faixa.p25)} a ${brl(faixa.p75)}`), "p25 e p75");
  assert.ok(h.includes(`${brl(faixa.p50)}</dd>`), "p50");
  assert.ok(/dentro da faixa|abaixo da faixa|acima da faixa/.test(h), "posição do preço");
  assert.ok(h.includes(brl(frete.frete_medio)) && h.includes(String(frete.frete_sobre_preco_pct).replace(".", ",") + "%"), "frete");
  assert.ok(h.includes("Risco de atraso na entrega"), "risco logístico");
  assert.ok(h.includes(`${base.n} vendas comparáveis até ${dataBr(base.data_referencia)}`), "base: n e Data_Referencia");
  assert.ok(h.includes(CONFIANCA[card.corpo.confianca.confianca_agente]), "confiança");
});
test("a Data_Referencia mostrada é a do corpo do Card, nunca a data de hoje (Req 40.2)", async () => {
  const card = await enviar(novaApi());
  card.corpo.base_preco_alvo = { n: 12, data_referencia: "2017-03-05" };
  const h = paraHtml(cardAmigao(card));
  assert.ok(h.includes("12 vendas comparáveis até 05/03/2017"));
  assert.ok(!h.includes(new Date().toLocaleDateString("pt-BR")));
});
test("todo motivo de erro do Normalizador (S1) tem mensagem em pt-BR no campo certo (Req 40.3)", async () => {
  const casos = [
    [{ preco: "0,00" }, "preco", "preco_nao_positivo"],
    [{ uf_vendedor: "XX" }, "uf_vendedor", "uf_invalida"],
    [{ categoria: "nao_existe" }, "categoria", "categoria_nao_mapeada"],
  ];
  const form = paraHtml(formularioAmigao({ categorias: [] }));
  for (const [mudanca, campo, motivo] of casos) {
    const card = await enviar(novaApi(), { ...DIGITADO, ...mudanca });
    assert.equal(card.corpo.estado, "invalido");
    assert.deepEqual(card.corpo.erros, [{ campo, motivo }]);
    assert.ok(form.includes(`name="${campo}"`), "o campo existe no formulário");
    assert.match(ERROS_CAMPO[motivo], /^[A-ZÁÉÍÓÚ].*\.$/, "frase completa em pt-BR");
  }
  assert.deepEqual(Object.keys(AVISOS_CAMPO).sort(), ["cubagem_indefinida", "dimensao_ausente"], "os avisos de S1 têm texto");
});
test("preço digitado fora do formato não vira pedido: nada vai à API (Req 40.1, 10.7)", () => {
  for (const preco of ["abc", "", "12,5,3", "R$"]) assert.equal(montarFormulario({ ...DIGITADO, preco }, { sellerId: "s", idFormulario: "x" }), null, preco);
});
test("frete que pesa: o Card do envio mostra o destaque, e o preço acima do limiar o retira (Req 40.7)", async () => {
  const pesa = await enviar(novaApi(), { ...DIGITADO, preco: "60,00" });
  const folgado = await enviar(novaApi(), { ...DIGITADO, preco: "200,00" });
  assert.equal(pesa.corpo.frete.sinal_pesa, true);
  assert.equal(folgado.corpo.frete.sinal_pesa, false);
  assert.ok(paraHtml(cardAmigao(pesa)).includes('data-destaque="sinal-pesa"'));
  assert.ok(!paraHtml(cardAmigao(folgado)).includes('data-destaque="sinal-pesa"'));
});
test("chat do Amigão: pedir o resultado devolve o Card da análise que acabou de ser gerada (Req 39.1, 39.7)", async () => {
  const api = novaApi();
  const nova = await enviar(api, { ...DIGITADO, preco: "95,00" }, "11111111-2222-4333-8444-555555555555");
  const eventos = [];
  await api.conversarComAgente({ agente: "amigao", sellerId: "seller_001", mensagem: "Mostre o resultado" }, { aoEvento: (e) => eventos.push(e) });
  const fim = eventos.at(-1);
  assert.equal(fim.tipo, "chat.fim");
  assert.ok(eventos.slice(0, -1).every((e) => e.tipo === "chat.delta" && e.dado.texto));
  assert.deepEqual(fim.dado.cards.map((c) => c.card_id), [nova.card_id]);
  assert.ok(paraHtml(cardAmigao(fim.dado.cards[0])).includes("card__dado-chave"), "o Card do chat é o mesmo componente da tela");
});
test("chat do Amigão sem pedir resultado não traz Card; o agente desabilitado não conversa (Req 39.1, 39.7)", async () => {
  const api = novaApi();
  const eventos = [];
  await api.conversarComAgente({ agente: "amigao", sellerId: "seller_001", mensagem: "Por que o frete pesa?" }, { aoEvento: (e) => eventos.push(e) });
  assert.deepEqual(eventos.at(-1).dado.cards, []);
  api.definirAgenteHabilitado("amigao", false);
  await assert.rejects(api.conversarComAgente({ agente: "amigao", sellerId: "seller_001", mensagem: "oi" }, { aoEvento() {} }), { codigo: "AGENTE_DESABILITADO" });
});

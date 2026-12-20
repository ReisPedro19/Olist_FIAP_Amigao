// Testes da tarefa 14.1 (Req 40.1, 40.2, 40.3, 40.7, 40.8, 1.1, 33.6, 33.8, 38.1 a 38.3): formulário, Card com
// Preco_Alvo e base, erros junto ao campo, destaque de `sinal_pesa`, fallback e Texto_Padrao.
// A montagem no navegador está em axe/telas-navegador.mjs. Os testes amplos da tela são da 14.5.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { criarApiSimulada } from "../../Prototipo/api-simulada.js";
import { CONFIANCA, ERROS_CAMPO } from "../../Prototipo/i18n/pt-BR.js";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { UFS, cardAmigao, formularioAmigao, montarFormulario } from "../../Prototipo/views/amigao.js";
const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const novaApi = (o = {}) => criarApiSimulada({ dados: DADOS, ...o });
const html = (c) => paraHtml(cardAmigao(c));
const cardDe = (id) => structuredClone(DADOS.cards.find((c) => c.card_id === id));
const formulario = (o = {}) => ({
  id_formulario: "0b6c4c3e-1d2a-4f8b-9c3d-5e6f7a8b9c0d",
  seller_id: "seller_001",
  categoria: "cama_mesa_banho",
  preco: 120,
  peso_g: 1200,
  altura_cm: 10,
  largura_cm: 30,
  comprimento_cm: 40,
  uf_vendedor: "SP",
  rascunho_cadastro_id: null,
  ...o,
});
const CAMPOS = ["categoria", "preco", "peso_g", "altura_cm", "largura_cm", "comprimento_cm", "uf_vendedor"];
test("formulário traz categoria, preço, peso, dimensões e UF, cada um com rótulo e unidade (Req 40.1)", () => {
  const h = paraHtml(formularioAmigao({ categorias: [{ valor: "cama_mesa_banho", rotulo: "Cama, mesa e banho" }] }));
  for (const nome of CAMPOS) assert.ok(h.includes(`name="${nome}"`), nome);
  for (const rotulo of ["Categoria", "Preço pretendido", "Peso", "Altura", "Largura", "Comprimento", "UF do vendedor"]) assert.ok(h.includes(`>${rotulo}`), rotulo);
  assert.ok(h.includes(">R$<") && h.includes(">g<") && h.includes(">cm<"));
  assert.ok(h.includes("Cama, mesa e banho"));
  assert.equal(h.match(/campo__obrigatorio/g).length, 7);
  assert.ok(h.includes("analisar produto"));
});
test("o formulário não perde o que o seller digitou ao ser redesenhado", () => {
  const h = paraHtml(formularioAmigao({ categorias: [{ valor: "beleza_saude", rotulo: "Beleza e saúde" }], valores: { preco: "92,50", categoria: "beleza_saude", uf_vendedor: "MG" } }));
  assert.ok(h.includes('value="92,50"'));
  assert.ok(h.includes('data-valor="beleza_saude"') && h.includes('data-valor="MG"'));
});
test("montarFormulario converte a vírgula e monta o FormularioCadastro do OpenAPI (Req 40.1, 10.8)", () => {
  const f = montarFormulario({ categoria: "cama_mesa_banho", preco: "92,50", peso_g: "1.200", altura_cm: "10", largura_cm: "30", comprimento_cm: "40", uf_vendedor: "SP" }, { sellerId: "seller_001", idFormulario: "x" });
  assert.deepEqual(f, { id_formulario: "x", seller_id: "seller_001", categoria: "cama_mesa_banho", preco: 92.5, peso_g: 1200, altura_cm: 10, largura_cm: 30, comprimento_cm: 40, uf_vendedor: "SP", rascunho_cadastro_id: null });
  assert.equal(montarFormulario({ preco: "abc" }, { sellerId: "s", idFormulario: "x" }), null);
});
test("Card válido com cada nível de confiança: Preco_Alvo, faixa, base e confiança (Req 40.2, 38.1)", () => {
  fc.assert(
    fc.property(fc.constantFrom("baixa", "media", "alta"), (nivel) => {
      const c = cardDe("card-amigao-0001");
      c.confianca = nivel;
      c.corpo.confianca.confianca_agente = nivel;
      const h = html(c);
      assert.ok(h.includes(">R$ 110,65<"), "Preco_Alvo");
      assert.ok(h.includes("R$ 55,00 a R$ 169,90"), "faixa");
      assert.ok(h.includes("R$ 110,65</dd>"), "p50");
      assert.ok(h.includes("dentro da faixa"), "posição do preço");
      assert.ok(h.includes("R$ 16,62") && h.includes("13,4%"), "frete");
      assert.ok(h.includes("Risco de atraso na entrega"), "risco");
      assert.ok(h.includes("651 vendas comparáveis até 17/10/2018"), "base do Preco_Alvo (n e Data_Referencia)");
      assert.ok(h.includes(CONFIANCA[nivel]), "confiança no rodapé do Card");
      assert.ok(h.includes(`<dd>${nivel === "media" ? "média" : nivel}</dd>`), "confiança na lista de números");
    }),
    { numRuns: 30 },
  );
});
test("Card com dados insuficientes: sem Preco_Alvo, com o motivo, a base e o aviso (Req 40.10, 38.5)", () => {
  const h = html(cardDe("card-amigao-0002"));
  assert.ok(!h.includes("card__dado-chave"));
  assert.ok(h.includes("Não há vendas comparáveis suficientes para sugerir um preço."));
  assert.ok(h.includes("28 vendas comparáveis até 17/10/2018"));
  assert.ok(h.includes("dados insuficientes"));
  assert.ok(!h.includes("Faixa de preço"), "sem faixa quando faltam dados");
  assert.ok(!h.includes('data-acao="aplicar_preco_sugerido"'));
});
test("sinal_pesa destaca o peso do frete com ícone e texto, e o limiar vem de `decisoes` (Req 40.7)", () => {
  const normal = html(cardDe("card-amigao-0001"));
  assert.ok(!normal.includes("tela__destaque-frete") && !normal.includes("O frete pesa no preço"));
  const c = cardDe("card-amigao-0001");
  c.corpo.frete = { frete_medio: 16.62, frete_sobre_preco_pct: 23.7, sinal_pesa: true };
  c.decisoes = [{ regra: "sinal_pesa", valor: 23.7, limiar: 20, resultado: "pesa" }];
  const h = html(c);
  assert.ok(h.includes('data-destaque="sinal-pesa"') && h.includes("tela__destaque-frete"));
  assert.ok(h.includes("O frete pesa no preço") && h.includes("23,7%") && h.includes("acima do limite de 20%"));
  assert.ok(h.includes("triangle-alert"), "ícone, não só cor");
});
test("fallback e Texto_Padrao saem dos campos do Card (Req 40.8, 33.6, 33.8)", () => {
  const c = cardDe("card-amigao-0001");
  assert.ok(!html(c).includes("modelo de reserva") && !html(c).includes("texto padrão, sem IA"));
  c.fallback = true;
  c.perfil_usado = "ollama-local";
  assert.ok(html(c).includes("modelo de reserva: ollama-local"));
  const t = cardDe("card-amigao-0002");
  assert.equal(t.texto_padrao, true);
  assert.ok(html(t).includes("texto padrão, sem IA"));
  assert.ok(!html(t).includes("IA rascunho"), "texto padrão não leva o selo de IA");
});
test("Card inválido no contrato não quebra a tela (Req 46.6)", () => {
  const c = cardDe("card-amigao-0001");
  delete c.corpo.faixa;
  assert.ok(paraHtml(cardAmigao(c)).includes("Não foi possível exibir este item"));
});
test("API simulada: categorias e cadastro válido devolvem Card analisado com o cadastro enviado (Req 40.2, 40.11)", async () => {
  const api = novaApi();
  const { itens } = await api.listarCategorias();
  assert.ok(itens.length > 0 && itens.every((i) => i.valor && i.rotulo));
  const c = await api.gerarAnaliseAmigao(formulario());
  assert.equal(c.corpo.estado, "analisado");
  assert.deepEqual(c.corpo.cadastro, { categoria_canonica: "cama_mesa_banho", nome_exibicao: "Cama, mesa e banho", preco_brl: "120.00", uf_vendedor: "SP" });
  assert.equal(c.versao_card, 1);
  assert.ok(c.acoes_permitidas.includes("ajustar_preco"));
  assert.equal((await api.listarCards({ sellerId: "seller_001", agente: "amigao" })).itens.some((x) => x.card_id === c.card_id), true);
});
test("API simulada: preço baixo faz o frete pesar e o Card mostra o destaque (Req 40.7)", async () => {
  const c = await novaApi().gerarAnaliseAmigao(formulario({ preco: 60 }));
  assert.equal(c.corpo.frete.sinal_pesa, true);
  assert.ok(html(c).includes("O frete pesa no preço"));
  const normal = await novaApi().gerarAnaliseAmigao(formulario({ preco: 200 }));
  assert.equal(normal.corpo.frete.sinal_pesa, false);
  assert.ok(!html(normal).includes("O frete pesa no preço"));
});
test("Card inválido: cada erro cai num campo do formulário e tem mensagem em pt-BR (Req 40.3, 40.12)", async () => {
  const api = novaApi();
  const casos = [
    [formulario({ preco: 0 }), [{ campo: "preco", motivo: "preco_nao_positivo" }], "invalido"],
    [formulario({ uf_vendedor: "XX" }), [{ campo: "uf_vendedor", motivo: "uf_invalida" }], "invalido"],
    [formulario({ categoria: "nao_existe" }), [{ campo: "categoria", motivo: "categoria_nao_mapeada" }], "categoria_nao_mapeada"],
  ];
  const form = paraHtml(formularioAmigao({ categorias: [] }));
  for (const [envio, erros, status] of casos) {
    const c = await api.gerarAnaliseAmigao(envio);
    assert.equal(c.corpo.estado, "invalido");
    assert.equal(c.corpo.status, status);
    assert.deepEqual(c.corpo.erros, erros);
    assert.equal(c.corpo.motivo_invalido, status === "invalido" ? erros[0].motivo : null);
    for (const e of c.corpo.erros) {
      assert.ok(form.includes(`name="${e.campo}"`), `campo ${e.campo} existe no formulário`);
      assert.ok(typeof ERROS_CAMPO[e.motivo] === "string" && ERROS_CAMPO[e.motivo].length > 0);
    }
    assert.deepEqual(c.acoes_permitidas, ["feedback_util", "feedback_nao_util"]);
  }
  // Os dois erros ao mesmo tempo voltam juntos, um por campo.
  const dois = await api.gerarAnaliseAmigao(formulario({ preco: -1, uf_vendedor: "ZZ" }));
  assert.deepEqual(dois.corpo.erros.map((e) => e.campo).sort(), ["preco", "uf_vendedor"]);
});
test("API simulada: erro de servidor e agente desabilitado rejeitam com o código padronizado", async () => {
  await assert.rejects(novaApi({ cenario: "erro" }).gerarAnaliseAmigao(formulario()), { codigo: "ERRO_INTERNO" });
  const api = novaApi();
  api.definirAgenteHabilitado("amigao", false);
  await assert.rejects(api.gerarAnaliseAmigao(formulario()), { codigo: "AGENTE_DESABILITADO" });
  await assert.rejects(novaApi().gerarAnaliseAmigao({ seller_id: "seller_001" }), { codigo: "REQUISICAO_INVALIDA" });
});
test("no cenário fallback o Card novo vem do modelo de reserva (Req 33.6)", async () => {
  const c = await novaApi({ cenario: "fallback" }).gerarAnaliseAmigao(formulario());
  assert.equal(c.fallback, true);
  assert.ok(html(c).includes("modelo de reserva: simulado-reserva"));
});
test("a lista de UFs tem as 27 siglas", () => {
  assert.equal(new Set(UFS).size, 27);
});

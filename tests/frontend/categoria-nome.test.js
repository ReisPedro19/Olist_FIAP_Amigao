// Testes da tarefa 14.7 (Req 46.16, 40.1, 42.7; gate 6.6, A-07): nome de exibição da categoria no Painel.
// O Painel usa o que a API devolve (`nome_exibicao`, ou `rotulo` em GET /v1/categorias) e nunca mostra o
// identificador interno (Categoria_Canonica) fora da trilha, do log e de Configurações.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { criarApiSimulada } from "../../Prototipo/api-simulada.js";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { cardAmigao, formularioAmigao, montarFormulario } from "../../Prototipo/views/amigao.js";
import { cardOportunidade } from "../../Prototipo/views/_cards.js";
const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const YAML = readFileSync(new URL("../../config/categorias_nome.yaml", import.meta.url), "utf8");
/** Lê só o bloco `nomes:` (pares `codigo: Nome`); o arquivo não usa aspas nem estruturas aninhadas. */
const NOMES = Object.fromEntries(
  [...YAML.split(/^nomes:\s*$/m)[1].matchAll(/^ {2}([a-z0-9_]+): (.+?)\s*$/gm)].map((m) => [m[1], m[2]]),
);
const ATOR = { usuario_id: "seller:seller_001", papel: "seller" };
const novaApi = () => criarApiSimulada({ dados: DADOS });
const semTrilha = (h) => h.replace(/<details class="trilha"[\s\S]*?<\/details>/g, "");
/** Texto visível aproximado: sem tags e sem atributos (o valor interno do campo vai em atributo). */
const textoVisivel = (h) => h.replace(/<[^>]*>/g, " ");
const CODIGOS = Object.keys(NOMES).filter((c) => c.includes("_"));
const codigosNoTexto = (h) => CODIGOS.filter((c) => new RegExp(`(^|[^a-z0-9_])${c}($|[^a-z0-9_])`).test(textoVisivel(h)));
const cardsDe = (tipo) => DADOS.cards.filter((c) => c.tipo === tipo);

test("exemplo.json bate com config/categorias_nome.yaml (seletor, Cards e títulos)", () => {
  assert.equal(Object.keys(NOMES).length, 73);
  assert.ok(DADOS.categorias.length >= 8);
  for (const { valor, rotulo } of DADOS.categorias) assert.equal(rotulo, NOMES[valor], `categorias: ${valor}`);
  const rotulos = DADOS.categorias.map((c) => c.rotulo);
  assert.deepEqual(rotulos, [...rotulos].sort((a, b) => a.localeCompare(b, "pt-BR")), "ordem alfabética do rótulo");
  let conferidos = 0;
  for (const c of DADOS.cards) {
    const k = c.corpo;
    if (k.cadastro) (assert.equal(k.cadastro.nome_exibicao, NOMES[k.cadastro.categoria_canonica], c.card_id), conferidos++);
    if (k.oportunidade_id) {
      assert.equal(k.nome_exibicao, NOMES[k.categoria], c.card_id);
      assert.equal(k.texto.titulo, `${NOMES[k.categoria]} em ${k.uf}`, `título de ${c.card_id}`);
      conferidos++;
    }
  }
  assert.ok(conferidos >= 6, "controle: Cards do Amigão e do Mercado conferidos");
});

test("seletor: mostra o nome, envia o identificador (Req 40.1, 46.16)", async () => {
  const { itens } = await novaApi().listarCategorias();
  assert.ok(itens.some((i) => i.valor === "cama_mesa_banho" && i.rotulo === "Cama, mesa e banho"));
  const h = paraHtml(formularioAmigao({ categorias: itens }));
  for (const { valor, rotulo } of itens) assert.ok(h.includes(`data-valor="${valor}">${rotulo}<`), rotulo);
  assert.deepEqual(codigosNoTexto(h), [], "identificador interno visível no seletor");
  const pedido = montarFormulario({ categoria: "cama_mesa_banho", preco: "92,50", peso_g: "1200", altura_cm: "10", largura_cm: "30", comprimento_cm: "40", uf_vendedor: "SP" }, { sellerId: "seller_001", idFormulario: "x" });
  assert.equal(pedido.categoria, "cama_mesa_banho");
});

test("Card do Amigão mostra o nome da categoria e não o identificador (Req 40.1, 46.16)", async () => {
  const api = novaApi();
  for (const c of cardsDe("amigao")) {
    const h = paraHtml(cardAmigao(c));
    assert.ok(h.includes(c.corpo.cadastro.nome_exibicao), c.card_id);
    assert.deepEqual(codigosNoTexto(semTrilha(h)), [], `${c.card_id}: identificador fora da trilha`);
  }
  const card = await api.gerarAnaliseAmigao({ id_formulario: "f1", seller_id: "seller_001", categoria: "esporte_lazer", preco: 120, peso_g: 1200, altura_cm: 10, largura_cm: 30, comprimento_cm: 40, uf_vendedor: "SP" });
  assert.equal(card.corpo.cadastro.nome_exibicao, "Esporte e lazer");
  assert.ok(paraHtml(cardAmigao(card)).includes("Esporte e lazer"));
});

test("Mercado: título e Cadastro guiado usam o nome (Req 42.7, 46.16)", async () => {
  const api = novaApi();
  const ops = cardsDe("mercado_oportunidade");
  assert.ok(ops.length > 0);
  for (const c of ops) {
    const h = paraHtml(cardOportunidade(c, { cadastro: new Map() }));
    assert.ok(h.includes(`${NOMES[c.corpo.categoria]} em ${c.corpo.uf}`), c.card_id);
    assert.deepEqual(codigosNoTexto(semTrilha(h)), [], `${c.card_id}: identificador fora da trilha`);
  }
  const op = ops[0];
  const resposta = await api.enviarAcao({ id_acao: "a1", tipo: "seguir", card_id: op.card_id, versao_card: op.versao_card, payload: { texto_editado: null, preco: null }, ator: ATOR });
  const rascunho = resposta.rascunho_cadastro;
  assert.equal(rascunho.nome_exibicao, NOMES[op.corpo.categoria]);
  const h = paraHtml(cardOportunidade(op, { cadastro: new Map([[op.card_id, rascunho]]) }));
  assert.ok(h.includes(`>${NOMES[op.corpo.categoria]}<`), "Cadastro guiado mostra o nome");
  assert.deepEqual(codigosNoTexto(semTrilha(h)), []);
});

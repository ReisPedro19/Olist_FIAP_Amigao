// Testes da tarefa FE 3.3 (FE Req 21.1, 7.3, 22.2): Tema_Olist e componentes aplicados em todas as telas.
//  - no máximo uma ação primária por contexto (Card, modal, formulário);
//  - nomes de subagentes só na trilha, no log e no console;
//  - nenhum valor literal de cor nos estilos e nas telas (só Tokens_Design).
// O mesmo conjunto de regras roda sobre as telas montadas em axe/aplicacao-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import fc from "fast-check";
import { ACOES_CONHECIDAS, acoesDoCard, variantesDasAcoes } from "../../Prototipo/components/acoes.js";
import { ACOES_COM_CONFIRMACAO, modalDeConfirmacao, opcoesDaConfirmacao } from "../../Prototipo/components/modal.js";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { cardAmigao, cardCaso, cardMensagem, cardOportunidade } from "../../Prototipo/views/_cards.js";
const RAIZ = fileURLToPath(new URL("../../Prototipo/", import.meta.url));
const DADOS = JSON.parse(readFileSync(join(RAIZ, "dados/exemplo.json"), "utf8"));
const RUNS = { numRuns: 200 };
const html = (nos) => paraHtml({ tag: "div", attrs: {}, filhos: [nos].flat(Infinity).filter(Boolean) });
const primarios = (h) => (h.match(/class="[^"]*\bbotao--primario\b/g) ?? []).length;
/** Nomes de subagentes da spec principal (Req 22.2 do FE). */
const SUBAGENTES = [
  "normalizador", "benchmark_preco", "estimador_frete", "risco_logistico", "regras_confianca", "explicador_amigao", "detector_atraso", "mascarador_pii",
  "classificador", "decisor_escalonamento", "redator_review", "validador_review", "roteador_risco", "agendador", "atualidade", "concorrencia_ranking",
  "explicador_mercado", "perfil_assinante", "elegibilidade", "segmentacao", "oferta", "redator_mensagem", "validador_mensagem",
];
const COMPOSTOS = SUBAGENTES.filter((n) => n.includes("_"));
const tituloComSublinhado = (n) => n.split("_").map((p) => p[0].toUpperCase() + p.slice(1)).join("_");
/**
 * Nomes compostos ("benchmark_preco", "Detector_Atraso") valem em qualquer ponto do texto. Os de uma palavra só
 * ("oferta", "atualidade") também são português comum, então só contam quando são o texto inteiro de um nó.
 */
const citaSubagente = (texto) =>
  SUBAGENTES.filter((n) =>
    n.includes("_")
      ? new RegExp(`(^|[^\\p{L}_])(${n}|${tituloComSublinhado(n)})($|[^\\p{L}_])`, "u").test(texto)
      : new RegExp(`>\\s*${n}\\s*<|data-subagente="${n}"`, "i").test(texto),
  );
const semTrilha = (h) => h.replace(/<div class="trilha"[\s\S]*?<\/ol><\/div>/g, "");
const arquivos = (dir, saida = []) => {
  for (const nome of readdirSync(dir)) {
    const caminho = join(dir, nome);
    if (statSync(caminho).isDirectory()) arquivos(caminho, saida);
    else saida.push(caminho);
  }
  return saida;
};
const cardsMontados = () =>
  DADOS.cards.map((c) => ({
    c,
    no: { amigao: () => cardAmigao(c, { checks: new Map() }), review_caso: () => cardCaso(c, { checks: new Map(), textoEditado: null }), mercado_oportunidade: () => cardOportunidade(c, { cadastro: new Map() }), reativacao_mensagem: () => cardMensagem(c, { checks: new Map(), textoEditado: null }) }[c.tipo](),
  }));
// ---- Req 7.3: no máximo uma ação primária por contexto ----
test("Property: qualquer `acoes_permitidas` gera no máximo um botão primário e mantém um botão por ação (Req 7.3; F8)", () => {
  fc.assert(
    fc.property(fc.uniqueArray(fc.constantFrom(...ACOES_CONHECIDAS), { maxLength: ACOES_CONHECIDAS.length }), fc.constantFrom("amigao", "review_caso", "mercado_oportunidade", "reativacao_mensagem"), (lista, tipo) => {
      const h = html(acoesDoCard({ card_id: "c-1", versao_card: 1, tipo, estado: "aberto", acoes_permitidas: lista }));
      assert.ok(primarios(h) <= 1, `${primarios(h)} primárias para ${lista.join(",")}`);
      assert.equal((h.match(/<button[^>]*\sdata-acao=/g) ?? []).length, lista.length);
    }),
    RUNS,
  );
});
test("variantesDasAcoes mantém a primeira primária e rebaixa as seguintes (Req 7.3)", () => {
  assert.deepEqual(variantesDasAcoes(["aprovar", "editar", "rejeitar"]), ["primario", "secundario", "destrutivo"]);
  assert.deepEqual(variantesDasAcoes(["aprovar", "gerar_rascunho", "seguir"]), ["primario", "secundario", "secundario"]);
  assert.deepEqual(variantesDasAcoes([]), []);
});
test("cada modal de confirmação tem uma só ação de confirmar, primária ou destrutiva (Req 7.3)", () => {
  for (const acao of ACOES_COM_CONFIRMACAO) {
    const o = opcoesDaConfirmacao(acao);
    const h = html(modalDeConfirmacao({ titulo: o.titulo, texto: o.texto, rotuloConfirmar: o.rotuloConfirmar, destrutivo: o.destrutivo }));
    assert.ok(primarios(h) <= 1, acao);
    assert.equal(primarios(h) + (h.match(/botao--destrutivo/g) ?? []).length, 1, `${acao}: uma confirmação`);
  }
});
test("cada Card de exemplo montado pelas telas tem no máximo uma ação primária (Req 7.3)", () => {
  const montados = cardsMontados();
  assert.ok(montados.length >= 10);
  for (const { c, no } of montados) assert.ok(primarios(html(no)) <= 1, c.card_id);
});
// ---- Req 22.2: nomes de subagentes só na trilha, no log e no console ----
test("os Cards de exemplo trazem subagentes na trilha, e fora dela não aparece nenhum (Req 22.2)", () => {
  let nasTrilhas = 0;
  for (const { c, no } of cardsMontados()) {
    const h = html(no);
    nasTrilhas += citaSubagente(h).length;
    assert.deepEqual(citaSubagente(semTrilha(h)), [], `${c.card_id}: subagente fora da trilha`);
  }
  assert.ok(nasTrilhas > 0, "controle: a trilha deve mostrar os subagentes (senão o teste não prova nada)");
});
test("o detector acusa um nome de subagente fora da trilha (controle do teste)", () => {
  assert.deepEqual(citaSubagente("calculado por benchmark_preco e Detector_Atraso"), ["benchmark_preco", "detector_atraso"]);
  assert.deepEqual(citaSubagente("<p>Há uma oferta de frete. A atualidade do dado é boa.</p>"), []);
  assert.deepEqual(citaSubagente("<td>Oferta</td>"), ["oferta"]);
});
test("o código das telas e dos componentes não escreve nomes de subagentes, exceto o log (Req 22.2)", () => {
  const permitidos = new Set(["views/log.js", "views/config.js"]);
  const fontes = arquivos(RAIZ).filter((f) => /\.(js|html|css)$/.test(f) && !/\/(dados|amostras|docs|fonts)\//.test(f));
  for (const f of fontes) {
    const rel = relative(RAIZ, f).replaceAll("\\", "/");
    if (permitidos.has(rel)) continue;
    const achados = COMPOSTOS.filter((n) => new RegExp(`\\b(${n}|${tituloComSublinhado(n)})\\b`, "i").test(readFileSync(f, "utf8")));
    assert.deepEqual(achados, [], `${rel} cita subagente`);
  }
});
// ---- Req 21.1, 21.2, 1.3: Tema_Olist aplicado, sem valores literais de cor ----
test("o protótipo usa o arquivo único de tokens e nenhuma cor literal fora dele (Req 21.1 a 21.3, 1.3)", () => {
  const index = readFileSync(join(RAIZ, "index.html"), "utf8");
  assert.match(index, /<html lang="pt-BR"/);
  assert.match(index, /href="theme\/tokens\.css"/);
  assert.ok(index.indexOf("theme/tokens.css") < index.indexOf("theme/base.css"), "tokens antes dos demais estilos");
  const ligados = [...index.matchAll(/<link rel="stylesheet" href="([^"]+)"/g)].map((m) => m[1]);
  for (const css of ["theme/base.css", "theme/agentes.css", "views/telas.css", "components/card.css", "components/botao.css", "components/lista.css", "components/modal.css", "components/acoes.css"]) assert.ok(ligados.includes(css), `${css} ligado em index.html`);
  const literal = /#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(/;
  const fontes = arquivos(RAIZ).filter((f) => /\.(css|js|html)$/.test(f) && !/\/(dados|amostras|docs|fonts|icons)\//.test(f.replaceAll("\\", "/")) && !f.replaceAll("\\", "/").endsWith("theme/tokens.css"));
  for (const f of fontes) {
    const linhas = readFileSync(f, "utf8").split("\n").filter((l) => literal.test(l) && !/^\s*(\/\/|\*|\/\*)/.test(l) && !/href="#/.test(l) && !/#\/|#principal|#[a-z-]+"|\[href/.test(l));
    assert.deepEqual(linhas, [], `${relative(RAIZ, f)} tem cor literal`);
  }
});

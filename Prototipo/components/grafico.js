/**
 * Gráfico de barras com alternativa textual em tabela (FE Req 20.6, tarefa fe 5.4).
 *
 * Estrutura: `figure` nomeado pelo `figcaption`, as barras e um `details` com a mesma informação em
 * tabela (componente `tabela`, FE Req 11.5 e 11.6). As barras são só a leitura visual: ficam com
 * `aria-hidden`, porque a tabela já entrega cada rótulo e cada valor a quem usa leitor de tela.
 *
 * A cor nunca é a única informação (FE Req 2.7, theme/uso-de-cor.md): cada barra tem rótulo direto
 * e o valor escrito ao lado. Cada barra é um `svg` com um `rect` de largura em percentual, sem
 * `style` inline. Cor, tamanho e raio vêm de components/grafico.css, só com Tokens_Design.
 *
 * O componente não calcula regra de negócio. `valor` serve só para a escala das barras, e o texto
 * exibido é `valorFormatado`, que chega da API ou de lib/formatacao.js. Sem `valorFormatado`, o valor
 * aparece com `formatarNumero` (separadores pt-BR). Todo texto vira nó de texto (lib/elemento.js).
 */
import { GRAFICO } from "../i18n/pt-BR.js";
import { el } from "../lib/elemento.js";
import { formatarNumero } from "../lib/formatacao.js";
import { tabela } from "./tabela.js";

/**
 * Largura de cada barra, em percentual da maior. Valores precisam ser números finitos e não negativos.
 * Se todos forem zero, todas as barras ficam com 0.
 * @param {number[]} valores
 * @returns {number[]} percentuais de 0 a 100, com no máximo duas casas
 */
export function proporcoes(valores) {
  if (!Array.isArray(valores)) throw new TypeError("proporcoes: informe uma lista de números.");
  for (const v of valores) {
    if (typeof v !== "number" || !Number.isFinite(v) || v < 0) throw new RangeError("proporcoes: cada valor precisa ser um número finito e não negativo.");
  }
  const maior = Math.max(0, ...valores);
  return valores.map((v) => (maior === 0 ? 0 : Math.round((v / maior) * 10000) / 100));
}

/**
 * @param {object} o
 * @param {string} o.id
 * @param {string} o.titulo texto do `figcaption` e legenda da tabela
 * @param {string} o.rotuloCategoria cabeçalho da primeira coluna da tabela
 * @param {string} o.rotuloValor cabeçalho da coluna de valores
 * @param {Array<{id:string, rotulo:string, valor:number, valorFormatado?:string}>} o.dados na ordem em que devem aparecer
 * @param {boolean} [o.tabelaAberta] abre a tabela de início
 */
export function graficoDeBarras({ id, titulo, rotuloCategoria, rotuloValor, dados = [], tabelaAberta = false } = {}) {
  if (!id || !titulo) throw new TypeError("graficoDeBarras: informe `id` e `titulo`.");
  if (!rotuloCategoria || !rotuloValor) throw new TypeError("graficoDeBarras: informe `rotuloCategoria` e `rotuloValor`.");
  if (!Array.isArray(dados)) throw new TypeError("graficoDeBarras: `dados` precisa ser uma lista.");
  const ids = dados.map((d) => d.id);
  if (new Set(ids).size !== ids.length) throw new RangeError("graficoDeBarras: `dados` com id repetido.");

  const legenda = el("figcaption", { class: "grafico__titulo", id: `${id}-titulo` }, titulo);
  if (dados.length === 0) {
    return el("figure", { class: ["grafico", "grafico--vazio"], id, "aria-labelledby": `${id}-titulo` }, legenda, el("p", { class: "grafico__vazio" }, GRAFICO.sem_dados));
  }

  const larguras = proporcoes(dados.map((d) => d.valor));
  const texto = (d) => d.valorFormatado ?? formatarNumero(d.valor);
  const barras = el(
    "ul",
    { class: "grafico__barras", "aria-hidden": "true" },
    dados.map((d, i) =>
      el(
        "li",
        { class: "grafico__item", "data-item": d.id },
        el("span", { class: "grafico__rotulo" }, d.rotulo),
        el(
          "svg",
          { class: "grafico__barra", width: "100%", height: "100%", focusable: "false", "aria-hidden": "true" },
          el("rect", { class: "grafico__trilho", x: "0", y: "0", width: "100%", height: "100%" }),
          el("rect", { class: "grafico__preenchimento", x: "0", y: "0", width: `${larguras[i]}%`, height: "100%", "data-proporcao": larguras[i] }),
        ),
        el("span", { class: "grafico__valor" }, texto(d)),
      ),
    ),
  );
  const alternativa = el(
    "details",
    { class: ["grafico__alternativa", "tela__detalhes"], open: tabelaAberta || undefined },
    el("summary", {}, GRAFICO.ver_tabela),
    tabela({
      id: `${id}-tabela`,
      legenda: titulo,
      colunas: [
        { id: "rotulo", rotulo: rotuloCategoria },
        { id: "valor", rotulo: rotuloValor, numerica: true },
      ],
      linhas: dados.map((d) => ({ id: d.id, celulas: { rotulo: d.rotulo, valor: texto(d) } })),
    }),
  );
  return el("figure", { class: "grafico", id, "aria-labelledby": `${id}-titulo` }, legenda, barras, alternativa);
}

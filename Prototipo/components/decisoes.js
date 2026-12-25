/**
 * "Por que esta decisão" (FE Req 23.6, tarefa fe 4.9; spec principal 48.3 e 46.12).
 *
 * Mostra, junto à Trilha_Pipeline, o botão "por que esta decisão" e, expandida, a lista recebida em
 * `card.decisoes` (Esquema_Card 1.1, `contratos/esquema_card/decisoes.json`): regra, valor medido,
 * limiar e resultado de cada item, na ordem recebida.
 *
 * O Painel não calcula nada aqui. Número aparece com as mesmas casas decimais que vieram da API
 * (`formatarNumero`, vírgula decimal e ponto de milhar), sem arredondar, sem converter proporção em
 * percentual e sem comparar valor com limiar. Códigos (`regra`, `resultado` e `valor` em texto) são
 * traduzidos pela microcopy de `i18n/pt-BR.js`. Código fora da tabela aparece como veio, em nó de
 * texto: texto da API nunca vira marcação.
 *
 * Exceção de formatação: os fatores do score_comb do Mercado (`REGRAS_FATOR_SCORE`) mostram nota (0 a 1),
 * peso e contribuição, sempre com 4 casas ("1,0000"), para as três linhas se alinharem.
 *
 * Acessibilidade: o controle é um `<button>` nativo (Tab, Enter e Espaço sem código extra), com
 * `aria-expanded` e `aria-controls` ligados à lista. Recolhida por padrão, a lista fica com `hidden`.
 */
import { CONTROLES, DECISOES } from "../i18n/pt-BR.js";
import { formatarNumero } from "../lib/formatacao.js";
import { el } from "../lib/elemento.js";
import { botao } from "./botao.js";

const idDaLista = (cardId) => `decisoes-${String(cardId).replace(/[^A-Za-z0-9_-]/g, "-")}`;

/**
 * Casas decimais com que o número veio da API, para formatar sem arredondar (formatação, não regra).
 * `0.16` → 2, `19.4` → 1, `5` → 0, `1.5e-7` → 8. Limitado a 20, o máximo de `formatarNumero`.
 */
export function casasRecebidas(valor) {
  if (Number.isInteger(valor)) return 0;
  const [mantissa, expoente = "0"] = String(Math.abs(valor)).split("e");
  const casas = (mantissa.split(".")[1]?.length ?? 0) - Number(expoente);
  return Math.min(20, Math.max(0, casas));
}

/** Texto de `valor` ou `limiar`: número formatado, código traduzido, texto como veio ou "não se aplica". */
export function textoDoValor(valor) {
  if (valor === null || valor === undefined) return DECISOES.nao_se_aplica;
  if (typeof valor === "number") return formatarNumero(valor, casasRecebidas(valor));
  const texto = String(valor);
  return Object.hasOwn(DECISOES.valores, texto) ? DECISOES.valores[texto] : texto;
}

const traduzir = (tabela, codigo) => (Object.hasOwn(tabela, codigo) ? tabela[codigo] : String(codigo));
/**
 * Resultado da regra: código traduzido ou, quando é um decimal em texto (ex.: a contribuição "0.1494" de um
 * fator do score_comb do Mercado), o mesmo número com vírgula e as mesmas casas (formatação, não regra).
 */
export function textoDoResultado(resultado) {
  const texto = String(resultado);
  if (Object.hasOwn(DECISOES.resultados, texto)) return DECISOES.resultados[texto];
  const m = /^-?\d+\.(\d+)$/.exec(texto);
  return m ? formatarNumero(Number(texto), m[1].length) : texto;
}

/**
 * Fatores do score_comb do Mercado (S3). Para eles o item traz nota normalizada, peso e contribuição, não
 * valor, limiar e resultado: os rótulos vêm de `DECISOES.fator_score`.
 */
export const REGRAS_FATOR_SCORE = Object.freeze(["score_demanda", "score_espaco", "score_concorrencia"]);
/** Casas fixas dos fatores do score_comb ("1,0000", "0,5000"): as 4 com que o S3 grava a contribuição. */
export const CASAS_FATOR_SCORE = 4;
/** Número de um fator do score_comb com 4 casas; texto decimal ("0.1494") é lido antes. Outro valor segue o padrão. */
export function textoDoFator(valor, padrao) {
  const n = typeof valor === "number" ? valor : typeof valor === "string" && /^-?\d+(\.\d+)?$/.test(valor) ? Number(valor) : null;
  return n === null ? padrao(valor) : formatarNumero(n, CASAS_FATOR_SCORE);
}
/** Um item da lista. Cada parte é um nó de texto, nunca HTML. */
function itemDaDecisao(d) {
  const fator = REGRAS_FATOR_SCORE.includes(d.regra);
  const rotulos = fator ? DECISOES.fator_score : DECISOES;
  const valor = fator ? (v) => textoDoFator(v, textoDoValor) : textoDoValor;
  const resultado = fator ? (v) => textoDoFator(v, textoDoResultado) : textoDoResultado;
  return el(
    "li",
    { class: "decisoes__item", "data-regra": d.regra },
    el("span", { class: "decisoes__regra" }, traduzir(DECISOES.regras, d.regra)),
    el("span", { class: "decisoes__campo", "data-campo": "valor" }, `${rotulos.valor}: ${valor(d.valor)}`),
    el("span", { class: "decisoes__campo", "data-campo": "limiar" }, ` · ${rotulos.limiar}: ${valor(d.limiar)}`),
    el("span", { class: "decisoes__campo", "data-campo": "resultado" }, ` · ${rotulos.resultado}: ${resultado(d.resultado)}`),
  );
}

/**
 * @param {object} o
 * @param {string} o.cardId
 * @param {Array} o.itens `card.decisoes` (Esquema_Card 1.1)
 * @returns {object|null} nó, ou `null` quando o Card não traz decisões (lista vazia é o padrão)
 */
export function decisoes({ cardId, itens } = {}) {
  if (!Array.isArray(itens) || itens.length === 0) return null;
  const id = idDaLista(cardId);
  const gatilho = botao({ rotulo: CONTROLES.por_que_esta_decisao, variante: "terciario", icone: "chevron-down" });
  return el(
    "div",
    { class: "decisoes", "data-decisoes": cardId },
    { ...gatilho, attrs: { ...gatilho.attrs, "aria-expanded": "false", "aria-controls": id, "data-decisoes-botao": true } },
    el("ul", { class: "decisoes__lista", id, hidden: true, "aria-label": DECISOES.rotulo }, itens.map(itemDaDecisao)),
  );
}

/** Expande ou recolhe a lista do botão. Devolve o novo estado (`true` = expandida). */
export function alternarDecisoes(botaoEl) {
  const expandir = botaoEl.getAttribute("aria-expanded") !== "true";
  const lista = botaoEl.closest(".decisoes")?.querySelector(".decisoes__lista");
  botaoEl.setAttribute("aria-expanded", String(expandir));
  if (lista) {
    if (expandir) lista.removeAttribute("hidden");
    else lista.setAttribute("hidden", "");
  }
  return expandir;
}

/** Liga, por delegação, todos os botões "por que esta decisão" dentro de `raiz`. Devolve a função que desliga. */
export function ligarDecisoes(raiz) {
  const aoClicar = (e) => {
    const b = e.target.closest?.("[data-decisoes-botao]");
    if (b && raiz.contains(b)) alternarDecisoes(b);
  };
  raiz.addEventListener("click", aoClicar);
  return () => raiz.removeEventListener("click", aoClicar);
}

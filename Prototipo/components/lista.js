/**
 * Lista, lista e detalhe e paginação (FE Req 11.1 a 11.4, 11.7, tarefa fe 2.7).
 *
 * Serve à caixa de entrada do Reviews + Alertas e às filas da Reativação. O componente só
 * mostra os itens e o total que a API entrega: não ordena nem decide quais itens existem.
 * Os nós usam `lib/elemento.js` (sem `innerHTML`).
 *
 * Linha (Req 11.1, 11.2): altura mínima de 56 px, divisor na Cor_Borda e, na selecionada,
 * borda lateral na Cor_Marca com fundo de realce (e `aria-current="true"`, para não depender de cor).
 *
 * Lista e detalhe (Req 11.3, 11.4): a partir de 1024 px os dois aparecem lado a lado. Abaixo disso
 * aparece um deles por vez (`data-vista="lista" | "detalhe"`) e o detalhe tem a ação "voltar para a lista".
 *
 * Paginação (Req 11.7): com mais de 20 itens a lista é paginada e informa "Mostrando 1 a 20 de 87 itens".
 */
import { CONTROLES, LISTA } from "../i18n/pt-BR.js";
import { el } from "../lib/elemento.js";
import { botao } from "./botao.js";
/** Itens por página e limite acima do qual a lista pagina (Req 11.7). */
export const ITENS_POR_PAGINA = 20;
/** `true` quando a lista tem mais de 20 itens e precisa de paginação (Req 11.7). */
export const precisaPaginar = (total) => Number.isInteger(total) && total > ITENS_POR_PAGINA;
/**
 * Janela de uma página. `pagina` começa em 1 e é limitada ao intervalo válido. `de` e `ate` são
 * posições a partir de 1 (0 e 0 em lista vazia). Os itens vêm na ordem recebida.
 */
export function paginar(itens, pagina = 1, tamanho = ITENS_POR_PAGINA) {
  if (!Array.isArray(itens)) throw new TypeError("paginar: `itens` deve ser uma lista.");
  if (!Number.isInteger(tamanho) || tamanho <= 0) throw new RangeError("paginar: `tamanho` deve ser inteiro maior que zero.");
  const total = itens.length;
  const totalPaginas = Math.max(1, Math.ceil(total / tamanho));
  const atual = Math.min(Math.max(Number.isInteger(pagina) ? pagina : 1, 1), totalPaginas);
  const inicio = (atual - 1) * tamanho;
  const fatia = itens.slice(inicio, inicio + tamanho);
  return { itens: fatia, pagina: atual, totalPaginas, total, de: total === 0 ? 0 : inicio + 1, ate: inicio + fatia.length };
}
/**
 * Linha da lista (Req 11.1, 11.2). Com `href` vira link, sem ele vira botão (`data-item`).
 * `selos` são nós já prontos (severidade, estado). Texto da API entra como nó de texto.
 */
export function linhaDeLista({ id, titulo, resumo, meta, selos = [], href, selecionado = false } = {}) {
  if (!id || !titulo) throw new TypeError("linhaDeLista: informe `id` e `titulo`.");
  const conteudo = [
    el("span", { class: "lista__principal" }, el("span", { class: "lista__titulo" }, titulo), resumo && el("span", { class: "lista__resumo" }, resumo)),
    el("span", { class: "lista__lateral" }, selos, meta && el("span", { class: "lista__meta" }, meta)),
  ];
  const comuns = { class: ["lista__linha", selecionado && "lista__linha--selecionada"], "data-item": id, "aria-current": selecionado ? "true" : undefined };
  return el("li", { class: "lista__item" }, href ? el("a", { ...comuns, href }, conteudo) : el("button", { ...comuns, type: "button" }, conteudo));
}
/** Lista de linhas, dentro de uma região nomeada. `itens` são as linhas da página atual. */
export function lista({ id, rotulo, itens = [], selecionadoId, href } = {}) {
  if (!rotulo) throw new TypeError("lista: informe `rotulo`.");
  return el(
    "ul",
    { class: "lista", id, "aria-label": rotulo },
    itens.map((i) => linhaDeLista({ ...i, href: href?.(i), selecionado: i.id === selecionadoId })),
  );
}
/**
 * Paginação (Req 11.7): resumo com o total e botões para as páginas vizinhas. Só aparece quando
 * `total` passa de 20; antes disso devolve `null`, e quem monta a tela não coloca nada.
 */
export function paginacao({ total, pagina = 1, tamanho = ITENS_POR_PAGINA, substantivo = LISTA.substantivo_padrao } = {}) {
  if (!precisaPaginar(total)) return null;
  const { totalPaginas, pagina: atual, de, ate } = paginar(new Array(total), pagina, tamanho);
  const plural = total === 1 ? substantivo.singular : substantivo.plural;
  return el(
    "nav",
    { class: "paginacao", "aria-label": LISTA.paginacao },
    el("p", { class: ["paginacao__resumo", "texto-apoio"] }, LISTA.resumo(de, ate, total, plural), " ", el("span", { class: "paginacao__pagina" }, `(${LISTA.pagina(atual, totalPaginas)})`)),
    el(
      "div",
      { class: "paginacao__botoes" },
      botao({ rotulo: LISTA.ver_anteriores, variante: "secundario", desabilitado: atual <= 1, id: "paginacao-anterior" }),
      botao({ rotulo: LISTA.ver_proximos, variante: "secundario", desabilitado: atual >= totalPaginas, id: "paginacao-proxima" }),
    ),
  );
}
/**
 * Lista e detalhe. `vista` só importa abaixo de 1024 px: "lista" mostra a lista, "detalhe" mostra o
 * detalhe com o botão "voltar para a lista" (Req 11.4). Em 1024 px ou mais os dois aparecem (Req 11.3).
 */
export function listaEDetalhe({ id, lista: listaNo, paginacao: paginacaoNo, detalhe, tituloDetalhe = LISTA.detalhe, vista = "lista" } = {}) {
  if (!["lista", "detalhe"].includes(vista)) throw new RangeError(`listaEDetalhe: vista "${vista}" inválida.`);
  return el(
    "div",
    { class: "lista-detalhe", id, "data-vista": vista },
    el("section", { class: "lista-detalhe__lista", "aria-label": "Lista" }, listaNo, paginacaoNo),
    el(
      "section",
      { class: "lista-detalhe__detalhe", "aria-label": tituloDetalhe },
      botao({ rotulo: CONTROLES.voltar_para_lista, variante: "terciario", icone: "arrow-left", id: id ? `${id}-voltar` : undefined }),
      detalhe,
    ),
  );
}
// ---- Comportamento ----
/**
 * Alterna a vista em telas abaixo de 1024 px. Ao abrir o detalhe o foco vai ao primeiro título
 * do detalhe; ao voltar, à linha que estava selecionada (Req 11.4, WCAG 2.4.3). Devolve o elemento focado.
 */
export function definirVista(doc, raiz, vista) {
  if (!["lista", "detalhe"].includes(vista)) throw new RangeError(`definirVista: vista "${vista}" inválida.`);
  raiz.setAttribute("data-vista", vista);
  if (vista === "detalhe") {
    const alvo = raiz.querySelector(".lista-detalhe__detalhe :is(h1, h2, h3)");
    if (!alvo) return null;
    if (!alvo.hasAttribute("tabindex")) alvo.setAttribute("tabindex", "-1");
    alvo.focus();
    return alvo;
  }
  const linha = raiz.querySelector(".lista__linha[aria-current=true]") ?? raiz.querySelector(".lista__linha");
  linha?.focus();
  return linha ?? null;
}
/**
 * Liga a lista e detalhe: clicar numa linha marca como selecionada e chama `aoSelecionar(id)`;
 * "voltar para a lista" retorna à vista da lista. Quem chama carrega o detalhe e o coloca em
 * `.lista-detalhe__detalhe` (o componente não busca dados).
 */
export function ligarListaEDetalhe(doc, raiz, { aoSelecionar } = {}) {
  const aoClicar = (e) => {
    const linha = e.target.closest?.(".lista__linha");
    if (linha && raiz.contains(linha)) {
      for (const l of raiz.querySelectorAll(".lista__linha--selecionada")) {
        l.classList.remove("lista__linha--selecionada");
        l.removeAttribute("aria-current");
      }
      linha.classList.add("lista__linha--selecionada");
      linha.setAttribute("aria-current", "true");
      raiz.setAttribute("data-vista", "detalhe");
      aoSelecionar?.(linha.dataset.item);
      return;
    }
    if (e.target.closest?.(".lista-detalhe__detalhe > .botao")) definirVista(doc, raiz, "lista");
  };
  raiz.addEventListener("click", aoClicar);
  return () => raiz.removeEventListener("click", aoClicar);
}

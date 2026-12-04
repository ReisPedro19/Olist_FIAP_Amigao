/**
 * Casca comum das telas (tarefa 6.2; Req 37.1, 37.9, 45.4).
 *
 * Cada tela devolve uma `section[data-view]` com o `h1` do título e um espaço vazio
 * (`[data-conteudo]`) onde a tarefa 6.4 coloca o conteúdo e os estados. O `h1` recebe o foco
 * ao trocar de tela (a11y.js) e o `id` liga a seção ao título.
 */
import { TITULOS } from "../i18n/pt-BR.js";
import { el } from "../lib/elemento.js";
export function cascaDaTela(id, filhos = []) {
  return el(
    "section",
    { class: "tela", "data-view": id, "aria-labelledby": `titulo-${id}` },
    el("h1", { id: `titulo-${id}` }, TITULOS[id]),
    el("div", { class: "tela__conteudo", "data-conteudo": true }, filhos),
  );
}

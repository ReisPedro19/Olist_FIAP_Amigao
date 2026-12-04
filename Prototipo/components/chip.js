/**
 * Chips de filtro e de sugestão de pergunta (FE Req 9.5, 9.6, tarefa fe 2.5).
 *
 * Chip de filtro: botão com `aria-pressed`. Selecionado, ele muda a cor de fundo, mostra
 * o ícone de marcação e tem `aria-pressed="true"`. O ícone fica sempre no DOM e o CSS o
 * esconde quando `aria-pressed="false"` (components/chip.css), então alternar o estado
 * mexe só no atributo.
 * Chip de sugestão: botão simples, sem estado, que dispara a pergunta no Chat_Agente.
 * Alvo de toque de 44 × 44 px em ambos (FE Req 7.7).
 */
import { el, icone } from "../lib/elemento.js";

export function chipFiltro({ rotulo, selecionado = false, id } = {}) {
  return el(
    "button",
    { type: "button", class: "chip chip--filtro", id, "aria-pressed": selecionado ? "true" : "false" },
    icone("check", { classe: "chip__marca" }),
    el("span", {}, rotulo),
  );
}

export function chipSugestao({ rotulo, id } = {}) {
  return el("button", { type: "button", class: "chip", id }, rotulo);
}

/** Valor seguinte de `aria-pressed`. Função pura. */
export const alternarPressionado = (valorAtual) => (valorAtual === "true" ? "false" : "true");

/**
 * Liga a alternância a um chip de filtro já no DOM. Chama `aoAlterar(selecionado)` e
 * devolve a função que remove o ouvinte. Quem aplica o filtro é a tela.
 */
export function ligarChipFiltro(elemento, aoAlterar = () => {}) {
  const tratar = () => {
    const proximo = alternarPressionado(elemento.getAttribute("aria-pressed"));
    elemento.setAttribute("aria-pressed", proximo);
    aoAlterar(proximo === "true");
  };
  elemento.addEventListener("click", tratar);
  return () => elemento.removeEventListener("click", tratar);
}

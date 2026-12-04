/**
 * Utilitários de acessibilidade do Painel (FE Req 20.3, 20.4, 5.9, tarefa fe 2.1).
 *
 * - `atualizarTituloDaAba`: título "<tela> | Olist Intelligent Marketplace" (Req 20.3).
 * - `focarTitulo`: foco no `h1` da nova tela (Req 20.4).
 * - `prenderFoco`: armadilha de foco e Esc para o menu sobreposto e para modais (Req 5.9).
 *
 * `proximoIndiceDeFoco` e `ehFocavel` são puras. O resto recebe o documento por
 * parâmetro, para testar sem navegador.
 */
import { tituloDaAba } from "./i18n/pt-BR.js";
export const SELETOR_FOCAVEL = [
  "a[href]",
  "button:not([disabled])",
  "input:not([disabled]):not([type=hidden])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  "summary",
  '[tabindex]:not([tabindex="-1"])',
].join(",");
/** Índice do próximo foco dentro de uma lista circular. `passo` é 1 (Tab) ou -1 (Shift+Tab). */
export function proximoIndiceDeFoco(total, atual, passo) {
  if (!Number.isInteger(total) || total <= 0) return -1;
  if (!Number.isInteger(atual) || atual < 0 || atual >= total) return passo < 0 ? total - 1 : 0;
  return (((atual + passo) % total) + total) % total;
}
/** Um elemento recebe foco se não está oculto por atributo, `inert` ou `display: none`. */
export function ehFocavel(elemento) {
  if (elemento.hidden || elemento.hasAttribute("inert") || elemento.getAttribute("aria-hidden") === "true") return false;
  return elemento.getClientRects().length > 0;
}
export const elementosFocaveis = (raiz) => [...raiz.querySelectorAll(SELETOR_FOCAVEL)].filter(ehFocavel);
export function atualizarTituloDaAba(doc, tela) {
  doc.title = tituloDaAba(tela);
  return doc.title;
}
/**
 * Move o foco para o título da tela. O `h1` não é interativo, então recebe
 * `tabindex="-1"` para aceitar foco por script sem entrar na ordem do Tab.
 * Devolve o elemento focado, ou `null` se a tela não tem `h1`.
 */
export function focarTitulo(doc, raiz = doc.querySelector("main")) {
  const titulo = raiz?.querySelector("h1");
  if (!titulo) return null;
  if (!titulo.hasAttribute("tabindex")) titulo.setAttribute("tabindex", "-1");
  titulo.focus();
  return titulo;
}
/**
 * Troca de tela: atualiza o título da aba e, exceto na primeira carga, move o foco
 * para o `h1` (o foco inicial da página não deve ser tomado do link "pular").
 */
export function aoTrocarDeTela(doc, { tela, primeira = false } = {}) {
  atualizarTituloDaAba(doc, tela);
  return primeira ? null : focarTitulo(doc);
}
/**
 * Mantém o Tab e o Shift+Tab dentro de `recipiente` e chama `aoEsc` com Esc (Req 5.9).
 * Devolve `soltar()`, que remove o ouvinte. Quem chama devolve o foco ao elemento de origem.
 */
export function prenderFoco(doc, recipiente, { aoEsc } = {}) {
  const tratar = (evento) => {
    if (evento.key === "Escape") {
      evento.preventDefault();
      aoEsc?.(evento);
      return;
    }
    if (evento.key !== "Tab") return;
    const itens = elementosFocaveis(recipiente);
    if (itens.length === 0) {
      evento.preventDefault();
      return;
    }
    const atual = itens.indexOf(doc.activeElement);
    const proximo = proximoIndiceDeFoco(itens.length, atual, evento.shiftKey ? -1 : 1);
    // Só intervém nas bordas ou quando o foco escapou do recipiente.
    const naBorda = atual === -1 || (evento.shiftKey ? atual === 0 : atual === itens.length - 1);
    if (naBorda) {
      evento.preventDefault();
      itens[proximo].focus();
    }
  };
  doc.addEventListener("keydown", tratar);
  return () => doc.removeEventListener("keydown", tratar);
}

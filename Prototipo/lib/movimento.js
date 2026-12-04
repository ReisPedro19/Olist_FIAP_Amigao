/**
 * Movimento no JavaScript (FE Req 18.1, 18.3, tarefa fe 2.10).
 *
 * O CSS cuida da maior parte (theme/movimento.css). Este módulo serve a quem agenda
 * efeitos por script, como a rolagem até um campo inválido ou o foco em um título.
 * `duracaoEfetiva` é pura. As outras duas recebem a janela por parâmetro, para
 * testar sem navegador.
 */

export const DURACAO_MIN_MS = 150;
export const DURACAO_MAX_MS = 300;

/** Limita uma duração pedida ao intervalo de 150 a 300 ms. Movimento reduzido vale 0. */
export function duracaoEfetiva(ms, reduzido = false) {
  if (reduzido) return 0;
  if (typeof ms !== "number" || !Number.isFinite(ms)) return DURACAO_MIN_MS;
  return Math.min(DURACAO_MAX_MS, Math.max(DURACAO_MIN_MS, ms));
}

/** Lê a preferência do sistema. Sem `matchMedia`, assume movimento reduzido (mais seguro). */
export function movimentoReduzido(janela = globalThis.window) {
  if (!janela || typeof janela.matchMedia !== "function") return true;
  return janela.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Comportamento para `scrollIntoView` e `scrollTo`: suave só sem Movimento_Reduzido. */
export const comportamentoDeRolagem = (janela = globalThis.window) => (movimentoReduzido(janela) ? "auto" : "smooth");

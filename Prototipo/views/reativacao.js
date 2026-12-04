/** Tela "reativacao": casca com título. O conteúdo e os estados chegam na tarefa 6.4 (Req 45.4). */
import { cascaDaTela } from "./_casca.js";
export const id = "reativacao";
/** `contexto`: { sellerId, estado } da sessão. Devolve um nó. */
export function renderizar(contexto) {
  void contexto;
  return cascaDaTela(id);
}

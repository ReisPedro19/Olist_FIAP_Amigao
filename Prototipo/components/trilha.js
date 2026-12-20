/**
 * Trilha_Pipeline recolhível (FE Req 23.1 a 23.4, tarefa fe 4.2).
 *
 * Mostra o botão "ver como foi calculado" e, expandida, uma lista ordenada com as etapas do pipeline
 * na ordem recebida no Card: subagente, tipo (cálculo, regra ou IA), status e motivo. Na etapa de IA
 * com status "degradado" aparece "texto padrão, sem IA". O componente só formata o que vem em
 * `card.trilha`: não ordena, não filtra e não calcula nada. Os nomes de subagente aparecem só aqui,
 * no Log/Auditoria e no Console_Admin (FE Req 22.2).
 *
 * Acessibilidade: o controle é um `<button>` nativo, então Tab, Enter e Espaço funcionam sem código.
 * `aria-expanded` e `aria-controls` ligam o botão à lista. A lista recolhida fica com `hidden`.
 */
import { CONTROLES, STATUS_ETAPA, TIPOS_ETAPA, TRILHA } from "../i18n/pt-BR.js";
import { el } from "../lib/elemento.js";
import { botao } from "./botao.js";

const idDaLista = (cardId) => `trilha-${String(cardId).replace(/[^A-Za-z0-9_-]/g, "-")}`;

/** Uma etapa da lista. Texto da API entra como nó de texto (nunca como HTML). */
const SEPARADOR = () => el("span", { "aria-hidden": "true" }, " · ");
// O motivo só interessa quando a etapa não rodou como esperado; em "ok" ele é ruído.
const STATUS_COM_MOTIVO = new Set(["pulado", "falhou", "degradado"]);
function etapaDaTrilha(e) {
  const tipo = TIPOS_ETAPA[e.tipo] ?? e.tipo;
  const status = STATUS_ETAPA[e.status] ?? e.status;
  return el(
    "li",
    { class: "trilha__etapa", "data-status": e.status, "data-tipo": e.tipo },
    el("span", { class: "trilha__subagente" }, e.etapa, SEPARADOR(), e.subagente),
    SEPARADOR(),
    el("span", { class: "trilha__tipo" }, tipo),
    SEPARADOR(),
    el("span", { class: "trilha__status" }, status),
    e.motivo && STATUS_COM_MOTIVO.has(e.status) ? [SEPARADOR(), el("span", { class: "trilha__motivo" }, TRILHA.motivo(e.motivo))] : null,
    e.tipo === "ia" && e.status === "degradado" ? [SEPARADOR(), el("span", { class: "trilha__degradada" }, TRILHA.etapa_degradada)] : null,
  );
}

/**
 * @param {object} o
 * @param {string} o.cardId
 * @param {Array} o.etapas `card.trilha` (Esquema_Card 1.1)
 * @returns {object|null} nó, ou `null` quando o Card não traz trilha
 */
export function trilha({ cardId, etapas } = {}) {
  if (!Array.isArray(etapas) || etapas.length === 0) return null;
  const id = idDaLista(cardId);
  const gatilho = botao({ rotulo: CONTROLES.ver_como_foi_calculado, variante: "terciario", icone: "chevron-down" });
  return el(
    "div",
    { class: "trilha", "data-trilha": cardId },
    { ...gatilho, attrs: { ...gatilho.attrs, "aria-expanded": "false", "aria-controls": id, "data-trilha-botao": true } },
    el("ol", { class: "trilha__etapas", id, hidden: true, "aria-label": TRILHA.rotulo }, etapas.map(etapaDaTrilha)),
  );
}

/** Expande ou recolhe a trilha do botão. Devolve o novo estado (`true` = expandida). */
export function alternarTrilha(botaoEl) {
  const expandir = botaoEl.getAttribute("aria-expanded") !== "true";
  const lista = botaoEl.closest(".trilha")?.querySelector(".trilha__etapas");
  botaoEl.setAttribute("aria-expanded", String(expandir));
  if (lista) {
    if (expandir) lista.removeAttribute("hidden");
    else lista.setAttribute("hidden", "");
  }
  return expandir;
}

/** Liga, por delegação, todos os botões de trilha dentro de `raiz`. Devolve a função que desliga. */
export function ligarTrilhas(raiz) {
  const aoClicar = (e) => {
    const b = e.target.closest?.("[data-trilha-botao]");
    if (b && raiz.contains(b)) alternarTrilha(b);
  };
  raiz.addEventListener("click", aoClicar);
  return () => raiz.removeEventListener("click", aoClicar);
}

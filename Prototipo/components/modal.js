/**
 * Modal de confirmação (FE Req 12.1 a 12.4, tarefa fe 2.8).
 *
 * Estrutura (Req 12.1): título, texto, ação primária e "cancelar", em caixa de 20 px de raio e sombra
 * média (modal.css). Papel `dialog` com `aria-modal`, nomeado pelo título e descrito pelo texto.
 *
 * Foco (Req 12.2): ao abrir, o foco vai para o modal (para "cancelar", a opção menos arriscada);
 * Tab e Shift+Tab ficam dentro dele; o resto da página fica `inert`; ao fechar, o foco volta ao
 * elemento que abriu. Esc ou "cancelar" fecham sem executar a ação (Req 12.3).
 *
 * Quais ações pedem confirmação (Req 12.4): aplicar preço sugerido, aprovar mensagem, escalar caso e
 * rollback de configuração, mais o pedido de opt-out. A lista vem de `ACOES[...].confirmacao` e de
 * `CONFIRMACOES` em i18n/pt-BR.js; `opcoesDaConfirmacao` monta o modal a partir delas.
 */
import { ACOES, CONFIRMACOES, CONTROLES } from "../i18n/pt-BR.js";
import { prenderFoco } from "../a11y.js";
import { el, montar } from "../lib/elemento.js";
import { botao } from "./botao.js";
/** Ações que abrem o modal de confirmação antes de enviar (Req 12.4, 25 da spec de front-end). */
export const ACOES_COM_CONFIRMACAO = Object.freeze([
  ...Object.entries(ACOES).filter(([, a]) => a.confirmacao).map(([nome]) => nome),
  ...Object.keys(CONFIRMACOES),
]);
export const requerConfirmacao = (acao) => ACOES_COM_CONFIRMACAO.includes(acao);
/**
 * Opções do modal para uma ação: `{ titulo, texto, rotuloConfirmar, destrutivo }`. Lança `RangeError`
 * para uma ação que não pede confirmação.
 */
export function opcoesDaConfirmacao(acao, { tipoDeCard } = {}) {
  if (!requerConfirmacao(acao)) throw new RangeError(`opcoesDaConfirmacao: a ação "${acao}" não pede confirmação.`);
  const def = ACOES[acao] ?? CONFIRMACOES[acao];
  return {
    titulo: def.confirmacao.titulo,
    texto: def.confirmacao.texto,
    rotuloConfirmar: (tipoDeCard && def.contexto?.[tipoDeCard]) || def.rotulo,
    destrutivo: Boolean(def.destrutiva),
  };
}
/** Nó do modal, dentro do fundo que o cobre. Texto vindo de fora entra como nó de texto. */
export function modalDeConfirmacao({ id = "modal", titulo, texto, rotuloConfirmar, rotuloCancelar = CONTROLES.cancelar, destrutivo = false } = {}) {
  if (!titulo || !texto || !rotuloConfirmar) throw new TypeError("modalDeConfirmacao: informe `titulo`, `texto` e `rotuloConfirmar`.");
  return el(
    "div",
    { class: "modal-fundo", "data-modal-fundo": true },
    el(
      "div",
      { class: ["modal", "mov-modal-entrada"], id, role: "dialog", "aria-modal": "true", "aria-labelledby": `${id}-titulo`, "aria-describedby": `${id}-texto` },
      el("h2", { class: "modal__titulo", id: `${id}-titulo` }, titulo),
      el("p", { class: "modal__texto", id: `${id}-texto` }, texto),
      el(
        "div",
        { class: "modal__acoes" },
        botao({ rotulo: rotuloCancelar, variante: "secundario", id: `${id}-cancelar` }),
        botao({ rotulo: rotuloConfirmar, variante: destrutivo ? "destrutivo" : "primario", id: `${id}-confirmar` }),
      ),
    ),
  );
}
/**
 * Abre o modal e devolve uma promessa que resolve `true` (confirmou) ou `false` (cancelou ou Esc).
 * O foco volta ao elemento de origem e o fundo deixa de ser `inert` em qualquer desfecho.
 * Só um modal por vez: um segundo pedido enquanto há um aberto resolve `false`.
 */
export function confirmar(doc, opcoes) {
  if (doc.querySelector("[data-modal-fundo]")) return Promise.resolve(false);
  const origem = doc.activeElement;
  const fundo = montar(doc, modalDeConfirmacao(opcoes));
  const modal = fundo.querySelector(".modal");
  const irmaos = [...doc.body.children].filter((n) => !n.hasAttribute("inert") && n !== fundo);
  for (const n of irmaos) n.setAttribute("inert", "");
  doc.body.appendChild(fundo);
  return new Promise((resolver) => {
    let encerrado = false;
    let soltar = () => {};
    const encerrar = (resultado) => {
      if (encerrado) return;
      encerrado = true;
      soltar();
      fundo.remove();
      for (const n of irmaos) n.removeAttribute("inert");
      if (origem?.isConnected) origem.focus();
      resolver(resultado);
    };
    soltar = prenderFoco(doc, modal, { aoEsc: () => encerrar(false) });
    fundo.querySelector(`#${modal.id}-cancelar`).addEventListener("click", () => encerrar(false));
    fundo.querySelector(`#${modal.id}-confirmar`).addEventListener("click", () => encerrar(true));
    fundo.querySelector(`#${modal.id}-cancelar`).focus();
  });
}

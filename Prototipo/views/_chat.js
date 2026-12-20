/**
 * Chat_Agente nas áreas de agente (tarefa 14.4; Req 39.1, 39.3, 39.7, 37.4, 29.7).
 *
 * `montarChatDaTela` acrescenta ao fim da tela uma seção com o chat do agente. Ela fica fora de `[data-conteudo]`,
 * que a tela redesenha, para a conversa não se perder. O Painel só liga o componente `chat` à API: os textos vêm de
 * `chat.delta`, `chat.fim` e dos Cards da API. Mensagem acima de 1.000 caracteres vira erro no próprio campo, sem envio.
 *
 * Card da resposta: o Painel o guarda no estado (versão maior vence, FE Req 25.7) e o mostra com o mesmo componente da
 * tela, sem ações. Ele ganha o prefixo `chat-` no `card_id` do DOM para não duplicar ids com o Card da tela, e as ações
 * continuam na tela do agente.
 */
import { criarChat } from "../components/chat.js";
import { ligarDecisoes } from "../components/decisoes.js";
import { ligarTrilhas } from "../components/trilha.js";
import { AGENTES, CHAT, mensagemDeErro } from "../i18n/pt-BR.js";
import { el, montar } from "../lib/elemento.js";
import { cardAmigao, cardCaso, cardMensagem, cardOportunidade } from "./_cards.js";
import { estadoAgenteDesabilitado } from "./_comum.js";
/** Limite da mensagem (`ChatRequisicao`, Req 39.1). Conta caracteres, não unidades UTF-16. */
export const MAX_MENSAGEM = 1000;
const ID_TECNICO = { amigao: "amigao", reviews: "reviews_alertas", mercado: "mercado", reativacao: "reativacao" };
const SEM_CHECKS = new Map();
const DESENHO = {
  amigao: (c) => cardAmigao(c),
  reviews: (c) => cardCaso(c, { checks: SEM_CHECKS }),
  mercado: (c) => cardOportunidade(c, { cadastro: new Map() }),
  reativacao: (c) => cardMensagem(c, { checks: SEM_CHECKS }),
};
/** Erro do campo para a mensagem, ou `null`. */
export const validarMensagem = (texto) => ([...texto].length > MAX_MENSAGEM ? CHAT.limite_mensagem(MAX_MENSAGEM) : null);
/**
 * @param {Element} raiz seção `data-view` da tela
 * @param {object} ctx `{ api, estado, contexto }` recebido de app.js
 * @param {string} agente chave de AGENTES (amigao, reviews, mercado, reativacao)
 * @returns {Function} desliga o chat e cancela a resposta em andamento
 */
export function montarChatDaTela(raiz, ctx, agente) {
  const doc = raiz.ownerDocument;
  const idTitulo = `chat-titulo-${agente}`;
  const corpo = el("div", { "data-chat-raiz": true });
  const secao = el("section", { class: ["tela__secao", "tela__chat"], "data-chat-secao": agente, "aria-labelledby": idTitulo }, el("h2", { id: idTitulo }, CHAT.titulo(AGENTES[agente].nome)), corpo);
  const no = montar(doc, secao);
  raiz.appendChild(no);
  const alvo = no.querySelector("[data-chat-raiz]");
  if (ctx.contexto?.agentes?.[ID_TECNICO[agente]] === false) {
    alvo.replaceChildren(montar(doc, estadoAgenteDesabilitado()));
    return () => no.remove?.();
  }
  let vivo = true;
  let aborto = null;
  /** Card do chat: vai ao estado e é mostrado sem ações, com id próprio no DOM. */
  const desenharCard = (c) => {
    return DESENHO[agente]({ ...c, card_id: `chat-${c.card_id}`, acoes_permitidas: [] });
  };
  async function responder(texto) {
    aborto = new AbortController();
    const sinal = aborto.signal;
    chat.iniciarResposta();
    const aoEvento = ({ tipo, dado }) => {
      if (!vivo || sinal.aborted) return;
      if (tipo === "chat.delta") chat.aplicarDelta(dado.texto);
      else if (tipo === "chat.fim") {
        for (const c of dado.cards ?? []) ctx.estado.aplicarCard(c);
        chat.finalizar({ texto_final: dado.texto_final, substituido: dado.substituido, cards: dado.cards });
      } else if (tipo === "erro") chat.falhar();
    };
    try {
      await ctx.api.conversarComAgente({ agente, sellerId: ctx.estado.sellerId, mensagem: texto }, { aoEvento, sinal });
    } catch (e) {
      if (vivo && !sinal.aborted) chat.falhar(mensagemDeErro(e?.codigo, { correlacao: e?.correlacao }));
    }
  }
  const chat = criarChat(alvo, { agente, id: `chat-${agente}`, sugestoes: CHAT.sugestoes_por_agente[agente], desenharCard, validar: validarMensagem, aoEnviar: responder });
  const desligarTrilhas = ligarTrilhas(alvo);
  const desligarDecisoes = ligarDecisoes(alvo);
  return () => {
    vivo = false;
    aborto?.abort();
    chat.desligar();
    desligarTrilhas();
    desligarDecisoes();
  };
}
/** Liga o chat à tela junto com `desligarTela` (resultado de `iniciarTela`) e devolve um único `desligar`. */
export function comChat(raiz, ctx, agente, desligarTela) {
  const desligarChat = montarChatDaTela(raiz, ctx, agente);
  return () => {
    desligarChat();
    desligarTela();
  };
}

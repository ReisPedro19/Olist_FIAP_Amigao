/**
 * Tela "Amigão" (tarefa 6.4; Req 38, 45.5). Lista as análises de preço e frete do seller, com os
 * estados carregando, vazio, erro, fallback, texto padrão, dados insuficientes e agente desabilitado.
 * Os selos de fallback, texto padrão e dados insuficientes vêm do Card (`card()`).
 */
import { el } from "../lib/elemento.js";
import { cascaDaTela } from "./_casca.js";
import { cardAmigao, payloadDoCard } from "./_cards.js";
import { estadoAgenteDesabilitado, estadoCarregando, estadoVazio, guardarCards, iniciarTela } from "./_comum.js";
import { TEXTOS } from "./_textos.js";

export const id = "amigao";

export function renderizar() {
  return cascaDaTela(id, estadoCarregando("amigao"));
}

export function aoMontar(raiz, ctx) {
  const doc = raiz.ownerDocument;
  return iniciarTela(raiz, ctx, {
    agente: "amigao",
    async carregar() {
      const { itens } = await ctx.api.listarCards({ sellerId: ctx.estado.sellerId, agente: "amigao" });
      return { ids: guardarCards(ctx.estado, itens) };
    },
    desenhar(dados, { checks }) {
      if (ctx.contexto?.agentes?.amigao === false) return estadoAgenteDesabilitado();
      if (dados.ids.length === 0) return estadoVazio(TEXTOS.amigao.vazio);
      return el("section", { class: "tela__secao", "aria-labelledby": "secao-amigao" }, el("h2", { id: "secao-amigao" }, TEXTOS.titulos_secao.amigao), el("div", { class: "tela__grade" }, dados.ids.map((i) => cardAmigao(ctx.estado.card(i), { checks }))));
    },
    montarPayload: ({ card, acao }) => payloadDoCard(doc, card, acao),
  });
}

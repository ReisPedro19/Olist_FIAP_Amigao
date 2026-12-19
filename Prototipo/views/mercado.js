/**
 * Tela "Olist Plus · Mercado" (tarefa 6.4; Req 42, 45.5). Top 5 de oportunidades, cadastro guiado ao
 * seguir e relatório semanal. Estados: carregando, vazio (amostra insuficiente), só para assinantes
 * (R-12), erro e agente desabilitado.
 */
import { ESTADOS_TELA } from "../i18n/pt-BR.js";
import { el } from "../lib/elemento.js";
import { formatarData, formatarQuantidade } from "../lib/formatacao.js";
import { cascaDaTela } from "./_casca.js";
import { cardOportunidade } from "./_cards.js";
import { estadoAgenteDesabilitado, estadoCarregando, estadoVazio, guardarCards, iniciarTela } from "./_comum.js";
import { TEXTOS } from "./_textos.js";
import { comChat } from "./_chat.js";

export const id = "mercado";

export function renderizar() {
  return cascaDaTela(id, estadoCarregando("mercado"));
}

export function aoMontar(raiz, ctx) {
  const { api, estado } = ctx;
  const cadastro = new Map(); // card_id -> rascunho_cadastro devolvido por `seguir`
  return comChat(raiz, ctx, "mercado", iniciarTela(raiz, ctx, {
    agente: "mercado",
    async carregar() {
      const sellerId = estado.sellerId;
      const r = await api.listarOportunidadesMercado({ sellerId });
      const relatorio = r.assinante ? await api.obterRelatorioSemanal({ sellerId }).catch((e) => (e.status === 404 ? null : Promise.reject(e))) : null;
      const ids = guardarCards(estado, r.itens);
      const foco = estado.consumirFoco(); // link de um Destaque_Agente da tela Início (FE Req 6.7)
      return { ids, foco: foco && ids.includes(foco) ? foco : null, assinante: r.assinante, atingiram: r.atingiram_piso, relatorio };
    },
    desenhar(dados, { checks }) {
      if (ctx.contexto?.agentes?.mercado === false) return estadoAgenteDesabilitado();
      if (!dados.assinante) return estadoVazio(TEXTOS.mercado.nao_assinante, "nao-assinante");
      if (dados.ids.length === 0) return estadoVazio(ESTADOS_TELA.vazio_mercado);
      return [
        el(
          "section",
          { class: "tela__secao", "aria-labelledby": "secao-oportunidades" },
          el("h2", { id: "secao-oportunidades" }, TEXTOS.titulos_secao.mercado),
          dados.atingiram !== null && el("p", { class: "texto-apoio" }, TEXTOS.mercado.piso(formatarQuantidade(dados.atingiram, "oportunidade"))),
          el("div", { class: "tela__grade" }, dados.ids.map((i) => cardOportunidade(estado.card(i), { checks, cadastro }))),
        ),
        el(
          "section",
          { class: "tela__secao", "aria-labelledby": "secao-relatorio" },
          el("h2", { id: "secao-relatorio" }, TEXTOS.mercado.relatorio),
          el("p", {}, dados.relatorio ? TEXTOS.mercado.relatorio_gerado(formatarData(dados.relatorio.gerado_em)) : TEXTOS.mercado.relatorio_ausente),
        ),
      ];
    },
    aoResultado(resultado, { card, redesenhar }) {
      const r = resultado.resposta?.rascunho_cadastro;
      if (resultado.resultado === "concluida" && r) {
        cadastro.set(card.card_id, r);
        redesenhar(card.card_id);
      }
    },
  }));
}

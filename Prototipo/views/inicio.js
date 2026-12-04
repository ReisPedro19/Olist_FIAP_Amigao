/**
 * Tela "Início" mínima (tarefa 6.4; a tela completa é a tarefa FE 3.2). Indicadores e prioridades vêm
 * da API; cada agente aparece como Destaque_Agente com link para a sua tela.
 */
import { destaqueAgente } from "../components/card.js";
import { AGENTE_POR_ID_TECNICO, CONTROLES, ESTADOS_TELA } from "../i18n/pt-BR.js";
import { el } from "../lib/elemento.js";
import { formatarNumero } from "../lib/formatacao.js";
import { cascaDaTela } from "./_casca.js";
import { estadoCarregando, estadoVazio, iniciarTela } from "./_comum.js";
import { TEXTOS } from "./_textos.js";

export const id = "inicio";
const ROTA_DO_AGENTE = { amigao: "amigao", reviews_alertas: "reviews", mercado: "mercado", reativacao: "reativacao" };
const ROTULO_DO_LINK = { amigao: CONTROLES.conhecer_amigao, reviews_alertas: CONTROLES.ver_casos, mercado: CONTROLES.conhecer_mercado, reativacao: CONTROLES.conhecer_reativacao };

export function renderizar() {
  return cascaDaTela(id, estadoCarregando());
}

export function aoMontar(raiz, ctx) {
  return iniciarTela(raiz, ctx, {
    async carregar() {
      return { ids: [], inicio: await ctx.api.obterInicio({ sellerId: ctx.estado.sellerId }) };
    },
    desenhar({ inicio }) {
      const t = TEXTOS.inicio;
      return [
        el(
          "section",
          { class: "tela__secao", "aria-labelledby": "secao-indicadores" },
          el("h2", { id: "secao-indicadores" }, t.indicadores),
          el(
            "dl",
            { class: "tela__resumo" },
            inicio.indicadores.flatMap((i) => [el("dt", {}, i.rotulo), el("dd", {}, formatarNumero(i.valor))]),
          ),
        ),
        el(
          "section",
          { class: "tela__secao", "aria-labelledby": "secao-prioridades" },
          el("h2", { id: "secao-prioridades" }, t.prioridades),
          inicio.prioridades.length === 0 ? estadoVazio(ESTADOS_TELA.vazio_inicio) : el("ul", {}, inicio.prioridades.map((p) => el("li", {}, p.titulo ?? p.texto ?? ""))),
        ),
        el(
          "section",
          { class: "tela__secao", "aria-labelledby": "secao-agentes-inicio" },
          el("h2", { id: "secao-agentes-inicio" }, t.agentes),
          el(
            "div",
            { class: "tela__grade" },
            inicio.agentes
              .filter((a) => a.habilitado)
              .map((a) => {
                const chave = AGENTE_POR_ID_TECNICO[a.agente];
                return destaqueAgente({ agente: chave, frase: t.frases[chave], acao: { rotulo: ROTULO_DO_LINK[a.agente], href: `#/${ROTA_DO_AGENTE[a.agente]}` }, variante: "neutro" });
              }),
          ),
        ),
      ];
    },
  });
}

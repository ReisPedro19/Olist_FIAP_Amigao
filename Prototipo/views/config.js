/**
 * Tela "Configurações" (tarefa 6.4; Req 44, 45.5). Só para o Administrador (app.js bloqueia a rota).
 * No protótipo mostra o estado atual do ambiente e dos agentes, sem edição.
 */
import { seloModoSimulado, selo } from "../components/selo.js";
import { tabela } from "../components/tabela.js";
import { AGENTES, AGENTE_POR_ID_TECNICO } from "../i18n/pt-BR.js";
import { el } from "../lib/elemento.js";
import { cascaDaTela } from "./_casca.js";
import { estadoCarregando, iniciarTela } from "./_comum.js";
import { TEXTOS } from "./_textos.js";

export const id = "config";

export function renderizar() {
  return cascaDaTela(id, estadoCarregando());
}

export function aoMontar(raiz, ctx) {
  return iniciarTela(raiz, ctx, {
    async carregar() {
      return { ids: [], contexto: await ctx.api.obterContexto({ sellerId: ctx.estado.sellerId }) };
    },
    desenhar({ contexto }) {
      const t = TEXTOS.config;
      return [
        el("p", { class: "texto-apoio" }, t.somente_leitura),
        el(
          "section",
          { class: "tela__secao", "aria-labelledby": "secao-ambiente" },
          el("h2", { id: "secao-ambiente" }, t.contexto),
          el("dl", { class: "tela__resumo" }, [
            el("dt", {}, t.perfil),
            el("dd", {}, contexto.perfil_ativo),
            el("dt", {}, t.modo_simulado),
            el("dd", {}, contexto.modo_simulado ? seloModoSimulado() : t.desligado),
            el("dt", {}, t.autenticacao),
            el("dd", {}, contexto.modo_autenticacao === "simulado" ? t.autenticacao_simulada : contexto.modo_autenticacao),
          ]),
        ),
        el(
          "section",
          { class: "tela__secao", "aria-labelledby": "secao-agentes" },
          el("h2", { id: "secao-agentes" }, t.agentes),
          tabela({
            id: "tabela-agentes",
            legenda: t.agentes,
            colunas: [
              { id: "agente", rotulo: t.colunas.agente },
              { id: "situacao", rotulo: t.colunas.situacao },
            ],
            linhas: contexto.agentes.map((a) => ({
              id: a.agente,
              celulas: {
                agente: AGENTES[AGENTE_POR_ID_TECNICO[a.agente]]?.nome ?? a.agente,
                situacao: a.habilitado ? selo({ cor: "sucesso", icone: "check", texto: t.ligado }) : selo({ cor: "info", icone: "info", texto: t.desligado }),
              },
            })),
          }),
        ),
      ];
    },
  });
}

/**
 * Tela "Log/Auditoria" (tarefa 6.4; Req 22.8, 45.5). Registros do Log_Estruturado com dados pessoais
 * já ocultados pela API, filtrados por agente. Os nomes de subagentes aparecem aqui, na coluna "Etapa".
 */
import { chipFiltro } from "../components/chip.js";
import { tabela } from "../components/tabela.js";
import { AGENTES, AGENTE_POR_ID_TECNICO } from "../i18n/pt-BR.js";
import { el } from "../lib/elemento.js";
import { formatarData, SEM_VALOR } from "../lib/formatacao.js";
import { cascaDaTela } from "./_casca.js";
import { estadoCarregando, estadoVazio, iniciarTela } from "./_comum.js";
import { TEXTOS } from "./_textos.js";

export const id = "log";
const AGENTES_FILTRO = Object.values(AGENTES).map((a) => a.agente_id);

export function renderizar() {
  return cascaDaTela(id, estadoCarregando());
}

export function aoMontar(raiz, ctx) {
  const doc = raiz.ownerDocument;
  const sel = { agente: null };
  return iniciarTela(raiz, ctx, {
    async carregar() {
      const { itens } = await ctx.api.consultarLog({ sellerId: ctx.estado.sellerId, agente: sel.agente ?? undefined });
      return { ids: [], itens };
    },
    desenhar(dados) {
      const filtros = el(
        "div",
        { class: "tela__filtros", role: "group", "aria-label": TEXTOS.log.filtros },
        AGENTES_FILTRO.map((a) => chipFiltro({ rotulo: AGENTES[AGENTE_POR_ID_TECNICO[a]].nome, selecionado: sel.agente === a, id: `log-${a}` })),
      );
      const aviso = el("p", { class: ["texto-apoio"] }, TEXTOS.log.aviso);
      if (dados.itens.length === 0) return [el("h2", {}, TEXTOS.log.tabela), filtros, estadoVazio(TEXTOS.log.vazio)];
      const col = TEXTOS.log.colunas;
      return [
        el("h2", {}, TEXTOS.log.tabela),
        aviso,
        filtros,
        tabela({
          id: "tabela-log",
          legenda: TEXTOS.log.tabela,
          colunas: [
            { id: "quando", rotulo: col.quando },
            { id: "agente", rotulo: col.agente },
            { id: "subagente", rotulo: col.subagente },
            { id: "evento", rotulo: col.evento },
            { id: "acao", rotulo: col.acao },
            { id: "resultado", rotulo: col.resultado },
            { id: "correlacao", rotulo: col.correlacao },
          ],
          linhas: dados.itens.map((e) => ({
            id: e.id,
            celulas: {
              quando: `${formatarData(e.ts)} ${String(e.ts).slice(11, 16)}`,
              agente: AGENTES[AGENTE_POR_ID_TECNICO[e.agente]]?.nome ?? SEM_VALOR,
              subagente: e.subagente ?? SEM_VALOR,
              evento: e.tipo_evento,
              acao: e.acao ?? SEM_VALOR,
              resultado: e.resultado ?? SEM_VALOR,
              correlacao: e.correlacao,
            },
          })),
        }),
      ];
    },
    ligar(area, { recarregar }) {
      const aoClicar = async (e) => {
        const chip = e.target.closest?.(".chip--filtro");
        if (!chip) return;
        const agente = chip.id.replace(/^log-/, "");
        sel.agente = sel.agente === agente ? null : agente;
        await recarregar();
        doc.getElementById(chip.id)?.focus();
      };
      area.addEventListener("click", aoClicar);
      return () => area.removeEventListener("click", aoClicar);
    },
  });
}

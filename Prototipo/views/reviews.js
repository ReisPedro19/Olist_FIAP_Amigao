/**
 * Tela "Reviews + Alertas" (tarefa 6.4; Req 41, 45.5). Caixa de entrada de casos com filtros por tipo e
 * situação, detalhe do caso com rascunho editável, e as ações de `acoes_permitidas`. Estados: carregando,
 * vazio, sem resultado do filtro, erro, escalado, contato bloqueado e agente desabilitado.
 */
import { chipFiltro } from "../components/chip.js";
import { definirVista, lista, listaEDetalhe } from "../components/lista.js";
import { selo, seloSeveridade } from "../components/selo.js";
import { ESTADOS_CARD, ESTADOS_TELA } from "../i18n/pt-BR.js";
import { el } from "../lib/elemento.js";
import { formatarData } from "../lib/formatacao.js";
import { cascaDaTela } from "./_casca.js";
import { cardCaso, payloadDoCard, tituloDoCaso } from "./_cards.js";
import { estadoAgenteDesabilitado, estadoCarregando, estadoVazio, guardarCards, iniciarTela } from "./_comum.js";
import { TEXTOS } from "./_textos.js";
import { comChat } from "./_chat.js";

export const id = "reviews";
const TIPOS = ["atraso", "iminente", "avaliacao", "mensagem"];
const STATUS = ["aberto", "em_tratamento", "escalado", "resolvido"];

export function renderizar() {
  return cascaDaTela(id, estadoCarregando("reviews"));
}

function filtros(ativos) {
  const grupo = (rotulo, chave, valores, nome) =>
    el(
      "div",
      { class: "tela__filtros", role: "group", "aria-label": rotulo },
      valores.map((v) => chipFiltro({ rotulo: nome(v), selecionado: ativos[chave] === v, id: `filtro-${chave}-${v}` })),
    );
  return el(
    "div",
    { class: "tela__barra" },
    grupo(TEXTOS.reviews.filtros_tipo, "tipo", TIPOS, (v) => TEXTOS.reviews.tipos[v]),
    grupo(TEXTOS.reviews.filtros_status, "status", STATUS, (v) => ESTADOS_CARD[v]),
  );
}

export function aoMontar(raiz, ctx) {
  const doc = raiz.ownerDocument;
  const { api, estado } = ctx;
  const sel = { tipo: null, status: null, id: null, vista: "lista" };
  return comChat(raiz, ctx, "reviews", iniciarTela(raiz, ctx, {
    agente: "reviews",
    async carregar() {
      const { itens } = await api.listarCasosReviews({ sellerId: estado.sellerId, tipo: sel.tipo ?? undefined, status: sel.status ?? undefined });
      const ids = guardarCards(estado, itens);
      // Link de um Destaque_Agente da tela Início: abre o caso em foco (FE Req 6.7).
      const foco = estado.consumirFoco();
      if (foco && ids.includes(foco)) {
        sel.id = foco;
        sel.vista = "detalhe";
        return { ids, foco };
      }
      return { ids };
    },
    desenhar(dados, { checks }) {
      if (ctx.contexto?.agentes?.reviews_alertas === false) return estadoAgenteDesabilitado();
      const barra = filtros(sel);
      if (dados.ids.length === 0) {
        const filtrando = sel.tipo || sel.status;
        return [barra, estadoVazio(filtrando ? ESTADOS_TELA.sem_resultado_filtro : ESTADOS_TELA.vazio_casos, filtrando ? "sem-resultado" : "vazio")];
      }
      if (!dados.ids.includes(sel.id)) sel.id = dados.ids[0];
      const itens = dados.ids.map((i) => {
        const c = estado.card(i);
        const corpo = c.corpo;
        return {
          id: i,
          titulo: tituloDoCaso(c),
          resumo: corpo.rascunho?.resumo ?? TEXTOS.reviews.sem_rascunho,
          meta: formatarData(corpo.tempos?.aberto_em),
          selos: [seloSeveridade(corpo.classificacao.severidade), selo({ cor: "info", icone: "info", texto: ESTADOS_CARD[c.estado] ?? c.estado })],
        };
      });
      const atual = estado.card(sel.id);
      return [
        barra,
        listaEDetalhe({
          id: "casos",
          lista: [el("h2", {}, TEXTOS.reviews.lista), lista({ id: "lista-casos", rotulo: TEXTOS.reviews.lista, itens, selecionadoId: sel.id })],
          detalhe: [el("h2", {}, TEXTOS.titulos_secao.caso), cardCaso(atual, { checks, textoEditado: estado.textoEditado(sel.id) })],
          vista: sel.vista,
        }),
      ];
    },
    montarPayload: ({ card, acao }) => payloadDoCard(doc, card, acao),
    ligar(area, { redesenhar, recarregar }) {
      const aoClicar = async (e) => {
        const chip = e.target.closest?.(".chip--filtro");
        const linha = e.target.closest?.(".lista__linha");
        const voltar = e.target.closest?.("#casos-voltar");
        if (chip) {
          const [, chave, valor] = chip.id.match(/^filtro-(tipo|status)-(.+)$/);
          sel[chave] = sel[chave] === valor ? null : valor;
          sel.vista = "lista";
          const idChip = chip.id;
          await recarregar();
          doc.getElementById(idChip)?.focus();
        } else if (linha) {
          sel.id = linha.dataset.item;
          sel.vista = "detalhe";
          redesenhar();
          const raizLista = area.querySelector(".lista-detalhe");
          if (raizLista) definirVista(doc, raizLista, "detalhe");
        } else if (voltar) {
          sel.vista = "lista";
          redesenhar();
          const raizLista = area.querySelector(".lista-detalhe");
          if (raizLista) definirVista(doc, raizLista, "lista");
        }
      };
      area.addEventListener("click", aoClicar);
      return () => area.removeEventListener("click", aoClicar);
    },
  }));
}


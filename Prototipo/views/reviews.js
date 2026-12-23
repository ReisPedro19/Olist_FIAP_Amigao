/**
 * Tela "Reviews + Alertas" (tarefas 6.4 e 17.2; Req 41, 45.5). Caixa de entrada de casos com filtros por tipo,
 * severidade e situação (41.3), detalhe do caso com rascunho editável e as ações de `acoes_permitidas`. Ao abrir
 * um caso, a tela busca o Card atual por `api.obterCaso`. Estados: carregando, vazio, sem resultado do filtro,
 * erro, escalado (sem rascunho e com o motivo, 41.8), contato bloqueado e agente desabilitado.
 */
import { chipFiltro } from "../components/chip.js";
import { ligarContador } from "../components/formulario.js";
import { definirVista, lista, listaEDetalhe } from "../components/lista.js";
import { selo, seloSeveridade } from "../components/selo.js";
import { ESTADOS_CARD, ESTADOS_TELA, mensagemDeErro } from "../i18n/pt-BR.js";
import { el } from "../lib/elemento.js";
import { cascaDaTela } from "./_casca.js";
import { aberturaDoCaso, cardCaso, motivoDoCaso, payloadDoCard, tituloDoCaso } from "./_cards.js";
import { estadoAgenteDesabilitado, estadoCarregando, estadoVazio, guardarCards, iniciarTela, notificacoesDe } from "./_comum.js";
import { TEXTOS } from "./_textos.js";
import { comChat } from "./_chat.js";
export const id = "reviews";
const TIPOS = ["atraso", "iminente", "avaliacao", "mensagem"];
const SEVERIDADES = ["alta", "media", "baixa"];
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
    grupo(TEXTOS.reviews.filtros_severidade, "severidade", SEVERIDADES, (v) => TEXTOS.reviews.severidades[v]),
    grupo(TEXTOS.reviews.filtros_status, "status", STATUS, (v) => ESTADOS_CARD[v]),
  );
}
export function aoMontar(raiz, ctx) {
  const doc = raiz.ownerDocument;
  const { api, estado } = ctx;
  const sel = { tipo: null, severidade: null, status: null, id: null, vista: "lista" };
  let recarregarTela = async () => {};
  /** Busca o Card atual do caso aberto (`GET /v1/reviews/casos/{id}`). O estado só aceita versão maior (Req 25.7). */
  const atualizarDetalhe = async (cardId) => {
    const casoId = estado.card(cardId)?.corpo?.caso_id;
    if (!casoId) return;
    try {
      estado.aplicarCard(await api.obterCaso(casoId));
    } catch (erro) {
      if (erro?.codigo === "RECURSO_NAO_ENCONTRADO") await recarregarTela();
      else notificacoesDe(doc).notificar({ texto: mensagemDeErro(erro?.codigo ?? "ERRO_INTERNO", { correlacao: erro?.correlacao }), tipo: "erro" });
    }
  };
  return comChat(raiz, ctx, "reviews", iniciarTela(raiz, ctx, {
    agente: "reviews",
    async carregar() {
      const { itens } = await api.listarCasosReviews({ sellerId: estado.sellerId, tipo: sel.tipo ?? undefined, severidade: sel.severidade ?? undefined, status: sel.status ?? undefined });
      const ids = guardarCards(estado, itens);
      // Link de um Destaque_Agente da tela Início: abre o caso em foco (FE Req 6.7).
      const foco = estado.consumirFoco();
      if (foco && ids.includes(foco)) {
        sel.id = foco;
        sel.vista = "detalhe";
        atualizarDetalhe(foco);
        return { ids, foco };
      }
      return { ids };
    },
    desenhar(dados, { checks }) {
      if (ctx.contexto?.agentes?.reviews_alertas === false) return estadoAgenteDesabilitado();
      const barra = filtros(sel);
      if (dados.ids.length === 0) {
        const filtrando = sel.tipo || sel.severidade || sel.status;
        return [barra, estadoVazio(filtrando ? ESTADOS_TELA.sem_resultado_filtro : ESTADOS_TELA.vazio_casos, filtrando ? "sem-resultado" : "vazio")];
      }
      if (!dados.ids.includes(sel.id)) sel.id = dados.ids[0];
      // Tipo, severidade, motivo e tempo desde a abertura (Req 41.2): tudo vem do Card, o Painel só formata.
      const itens = dados.ids.map((i) => {
        const c = estado.card(i);
        const corpo = c.corpo;
        return {
          id: i,
          titulo: tituloDoCaso(c),
          resumo: motivoDoCaso(c),
          meta: aberturaDoCaso(c),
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
    // Os checks do 422 saem da tela quando a ação passa, o Card muda (409) ou a ação deixa de valer. O Card novo já
    // foi desenhado antes de os checks serem limpos, então a tela redesenha uma vez mais.
    aoResultado(resultado, { redesenhar }) {
      if (["concluida", "conflito", "nao_permitida"].includes(resultado.resultado)) redesenhar();
    },
    // O contador de frases do campo de resposta é recriado a cada desenho (Req 41.6).
    aoDesenhar(area) {
      const desligar = [...area.querySelectorAll(".campo__contador")].map((c) => ligarContador(doc, c.id.replace(/-contador$/, "")));
      return () => desligar.forEach((d) => d());
    },
    ligar(area, { redesenhar, recarregar }) {
      recarregarTela = recarregar;
      const aoClicar = async (e) => {
        const chip = e.target.closest?.(".chip--filtro");
        const linha = e.target.closest?.(".lista__linha");
        const voltar = e.target.closest?.("#casos-voltar");
        if (chip) {
          const [, chave, valor] = chip.id.match(/^filtro-(tipo|severidade|status)-(.+)$/);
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
          await atualizarDetalhe(sel.id);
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

/**
 * Tela "Olist Plus · Reativação" (tarefa 6.4; Req 43, 45.5). Resumo da fila, lista de elegíveis ou
 * excluídos (só por `cliente_pseudo` abreviado) e a mensagem sugerida do cliente escolhido. A Plataforma
 * não envia a mensagem. Estados: carregando, vazio, erro, sem mensagem, só para assinantes e desabilitado.
 */
import { chipFiltro } from "../components/chip.js";
import { definirVista, lista, listaEDetalhe } from "../components/lista.js";
import { ESTADOS_TELA } from "../i18n/pt-BR.js";
import { el } from "../lib/elemento.js";
import { formatarNumero } from "../lib/formatacao.js";
import { cascaDaTela } from "./_casca.js";
import { cardMensagem, payloadDoCard } from "./_cards.js";
import { clienteCurto, estadoAgenteDesabilitado, estadoCarregando, estadoVazio, guardarCards, iniciarTela } from "./_comum.js";
import { TEXTOS } from "./_textos.js";
import { comChat } from "./_chat.js";

export const id = "reativacao";

export function renderizar() {
  return cascaDaTela(id, estadoCarregando("reativacao"));
}

export function aoMontar(raiz, ctx) {
  const doc = raiz.ownerDocument;
  const { api, estado } = ctx;
  const sel = { lista: "elegivel", cliente: null, vista: "lista" };
  // Cards de mensagem já carregados, por cliente_pseudo; `false` = sem mensagem sugerida.
  const mensagens = new Map();
  let ids = [];
  const persona = () => ctx.contexto?.vendedores?.find((v) => v.id === estado.sellerId);
  return comChat(raiz, ctx, "reativacao", iniciarTela(raiz, ctx, {
    agente: "reativacao",
    async carregar() {
      const sellerId = estado.sellerId;
      if (persona()?.assinante === false) return { ids: [], assinante: false };
      const [resumo, fila] = await Promise.all([api.obterResumoReativacao({ sellerId }), api.listarFilaReativacao({ sellerId, status: sel.lista })]);
      mensagens.clear();
      ids = [];
      // Link de um Destaque_Agente da tela Início: abre a mensagem em foco (FE Req 6.7).
      const idFoco = estado.consumirFoco();
      let foco = null;
      if (idFoco) {
        const c = await api.obterCard(idFoco).catch(() => null);
        if (c?.tipo === "reativacao_mensagem" && fila.itens.some((i) => i.cliente_pseudo === c.corpo.cliente_pseudo)) {
          guardarCards(estado, [c]);
          ids.push(c.card_id);
          mensagens.set(c.corpo.cliente_pseudo, c);
          sel.cliente = c.corpo.cliente_pseudo;
          sel.vista = "detalhe";
          foco = c.card_id;
        }
      }
      return { ids, foco, assinante: true, resumo, itens: fila.itens };
    },
    desenhar(dados, { checks }) {
      if (ctx.contexto?.agentes?.reativacao === false) return estadoAgenteDesabilitado();
      if (!dados.assinante) return estadoVazio(TEXTOS.mercado.nao_assinante, "nao-assinante");
      const resumo = el(
        "section",
        { class: "tela__secao", "aria-labelledby": "secao-resumo" },
        el("h2", { id: "secao-resumo" }, TEXTOS.reativacao.resumo),
        el("dl", { class: "tela__resumo" }, [
          el("dt", {}, TEXTOS.reativacao.elegiveis),
          el("dd", {}, formatarNumero(dados.resumo.elegiveis)),
          el("dt", {}, TEXTOS.reativacao.excluidos),
          el("dd", {}, formatarNumero(dados.resumo.excluidos)),
        ]),
        el(
          "div",
          { class: "tela__filtros", role: "group", "aria-label": TEXTOS.reativacao.filtros },
          chipFiltro({ rotulo: TEXTOS.reativacao.lista_elegivel, selecionado: sel.lista === "elegivel", id: "lista-elegivel" }),
          chipFiltro({ rotulo: TEXTOS.reativacao.lista_excluido, selecionado: sel.lista === "excluido", id: "lista-excluido" }),
        ),
      );
      if (dados.itens.length === 0) return [resumo, estadoVazio(TEXTOS.reativacao.vazio)];
      if (!dados.itens.some((i) => i.cliente_pseudo === sel.cliente)) sel.cliente = null;
      const itens = dados.itens.map((i) => ({
        id: i.cliente_pseudo,
        titulo: TEXTOS.reativacao.cliente(clienteCurto(i.cliente_pseudo)),
        resumo: i.motivo_exclusao ? TEXTOS.reativacao.motivos_exclusao[i.motivo_exclusao] ?? i.motivo_exclusao : `${i.cluster_rfm?.replaceAll("_", " ")} · ${i.categoria_principal?.replaceAll("_", " ")}`,
        meta: i.janela ? TEXTOS.reativacao.janela(formatarNumero(i.janela.inicio_dias), formatarNumero(i.janela.fim_dias)) : undefined,
      }));
      const msg = sel.cliente ? mensagens.get(sel.cliente) : undefined;
      const card = msg ? estado.card(msg.card_id) : null;
      const detalhe = !sel.cliente
        ? estadoVazio(TEXTOS.reativacao.detalhe_vazio, "detalhe-vazio")
        : msg === undefined
          ? estadoVazio(ESTADOS_TELA.carregando, "carregando")
          : card
            ? cardMensagem(card, { checks, textoEditado: estado.textoEditado(card.card_id) })
            : estadoVazio(TEXTOS.reativacao.sem_mensagem, "sem-mensagem");
      return [
        resumo,
        listaEDetalhe({
          id: "fila",
          lista: [el("h2", {}, sel.lista === "elegivel" ? TEXTOS.reativacao.lista_elegivel : TEXTOS.reativacao.lista_excluido), lista({ id: "lista-fila", rotulo: TEXTOS.reativacao.filtros, itens, selecionadoId: sel.cliente })],
          detalhe: [el("h2", {}, TEXTOS.reativacao.mensagem), detalhe],
          vista: sel.vista,
        }),
      ];
    },
    montarPayload: ({ card, acao }) => payloadDoCard(doc, card, acao),
    ligar(area, { redesenhar, recarregar }) {
      async function abrirCliente(pseudo) {
        sel.cliente = pseudo;
        sel.vista = "detalhe";
        if (!mensagens.has(pseudo)) {
          redesenhar();
          try {
            const c = await api.obterMensagemReativacao({ sellerId: estado.sellerId, clientePseudo: pseudo });
            guardarCards(estado, [c]);
            ids.push(c.card_id);
            mensagens.set(pseudo, c);
          } catch (e) {
            if (e.status !== 404) throw e;
            mensagens.set(pseudo, false);
          }
        }
        redesenhar();
        const r = area.querySelector(".lista-detalhe");
        if (r) definirVista(doc, r, "detalhe");
      }
      const aoClicar = async (e) => {
        const chip = e.target.closest?.(".chip--filtro");
        const linha = e.target.closest?.(".lista__linha");
        if (chip) {
          sel.lista = chip.id === "lista-excluido" ? "excluido" : "elegivel";
          sel.cliente = null;
          sel.vista = "lista";
          const idChip = chip.id;
          await recarregar();
          doc.getElementById(idChip)?.focus();
        } else if (linha) await abrirCliente(linha.dataset.item);
        else if (e.target.closest?.("#fila-voltar")) {
          sel.vista = "lista";
          redesenhar();
          const r = area.querySelector(".lista-detalhe");
          if (r) definirVista(doc, r, "lista");
        }
      };
      area.addEventListener("click", aoClicar);
      return () => area.removeEventListener("click", aoClicar);
    },
  }));
}

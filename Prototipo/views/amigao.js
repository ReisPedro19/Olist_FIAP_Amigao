/**
 * Tela "Amigão" (tarefas 6.4 e 14.1; Req 38, 40.1 a 40.3, 40.7, 40.8, 1.1, 1.9, 1.10, 33.6, 33.8, 36.5).
 *
 * Formulário de cadastro à esquerda e análises à direita (`.grade-amigao`). O Painel só envia o
 * formulário e exibe o Card que a API devolve: Preco_Alvo e base, faixa, posição do preço, frete, risco
 * e confiança. Nenhum número de negócio nasce aqui, só formatação. Os erros de S1 (`erros[{campo,
 * motivo}]`) e o formato do preço aparecem junto do campo, com `aria-invalid` e `aria-describedby`
 * (tarefa 14.6, A-03); o servidor decide o valor.
 *
 * "Aplicar preço sugerido" (tarefa 14.2; Req 40.4 a 40.6, 40.9, 40.10, 9.9): o modal de confirmação
 * mostra o preço do Card; "cancelar" fecha, devolve o foco ao botão e não chama a API (ADR-005, o
 * cancelamento não é ação pública). Confirmar envia `aplicar_preco_sugerido` com `id_acao` e `versao_card`;
 * o Card que volta substitui o anterior e o campo de preço passa a mostrar o Preco_Alvo, editável. Com
 * Preco_Alvo nulo a ação aparece desabilitada com o motivo escrito (em `cardAmigao`). Conflito de versão,
 * erro de rede e 5xx seguem o componente `acoes`.
 *
 * "Desfazer" (tarefa fe 4.12; FE Req 12.6, 12.10; gate 6.6, A-02): aplicar preço sugerido, ajustar preço e
 * ignorar recomendação voltam com `reversao.reversivel_ate`, e o componente `acoes` passa `aoDesfazer` à
 * notificação. A reversão devolve o Card `analisado` com as ações de volta; o foco vai ao botão da ação
 * desfeita (`focarDepoisDeDesfazer` em `_comum.js`).
 *
 * Cadastro guiado (tarefa 18.9; Req 42.7, 20.11, 20.13; FE Req 24.3): aberta pelo "seguir" do Mercado, a
 * tela consome o `rascunho_cadastro` escolhido no estado, mostra o selo "a partir de oportunidade do Olist
 * Plus · Mercado" e os campos reaproveitados, pré-seleciona a categoria e a UF do vendedor e envia
 * `rascunho_cadastro_id` em cada análise desta montagem. Preço, peso e medidas ficam vazios (Req 9.2). A
 * coluna de análises começa vazia: as análises anteriores, de outros produtos, não aparecem até o seller
 * analisar o produto do cadastro guiado.
 *
 * Estados: carregando, vazio, erro, fallback e Texto_Padrao (selos do `card`), dados insuficientes e
 * agente desabilitado.
 */
import { botao, definirCarregando } from "../components/botao.js";
import { campo, ligarFormulario, lerCampoNumerico, lerCampoPreco, lerValores, mostrarErros } from "../components/formulario.js";
import { origemCadastroGuiado } from "../components/selo.js";
import { AMIGAO, CADASTRO_GUIADO, mensagemDeErro } from "../i18n/pt-BR.js";
import { el, montar } from "../lib/elemento.js";
import { cascaDaTela } from "./_casca.js";
import { cardAmigao, payloadDoCard, precoDoCampo } from "./_cards.js";
import { estadoAgenteDesabilitado, estadoCarregando, guardarCards, iniciarTela, notificacoesDe } from "./_comum.js";
import { formatarMoeda } from "../lib/formatacao.js";
import { comChat } from "./_chat.js";
export { cardAmigao, destaqueFretePesa } from "./_cards.js";
export const id = "amigao";
const ID_FORMULARIO = "formulario-amigao";
/** UFs do formulário. O servidor valida o domínio em S1 e devolve `uf_invalida`. */
export const UFS = Object.freeze("AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO".split(" "));
const opcoesDeUf = UFS.map((uf) => ({ valor: uf, rotulo: uf }));
/** Campos numéricos do formulário e a unidade de cada um (FE Req 10.4). */
const NUMERICOS = [
  ["preco", "R$"],
  ["peso_g", "g"],
  ["altura_cm", "cm"],
  ["largura_cm", "cm"],
  ["comprimento_cm", "cm"],
];
export const idDoCampo = (nome) => `amigao-${nome}`;
/**
 * `FormularioCadastro` do OpenAPI a partir dos valores do formulário (texto digitado). Números com
 * vírgula viram número; é formatação de entrada, não regra. Devolve `null` se algum número não lê.
 * `rascunhoCadastroId`: o `id` do `rascunho_cadastro` quando a tela veio do cadastro guiado (Req 20.11).
 */
export function montarFormulario(valores, { sellerId, idFormulario, rascunhoCadastroId = null }) {
  const numeros = {};
  for (const [nome] of NUMERICOS) {
    const r = (nome === "preco" ? lerCampoPreco : lerCampoNumerico)(valores[nome] ?? "", { obrigatorio: true });
    if (r.erro || typeof r.valor !== "number") return null;
    numeros[nome] = r.valor;
  }
  return {
    id_formulario: idFormulario,
    seller_id: sellerId,
    categoria: valores.categoria ?? "",
    ...numeros,
    uf_vendedor: valores.uf_vendedor ?? "",
    rascunho_cadastro_id: typeof rascunhoCadastroId === "string" && rascunhoCadastroId !== "" ? rascunhoCadastroId : null,
  };
}
/**
 * Valores iniciais do cadastro guiado: só categoria e UF do vendedor, os campos que o formulário tem
 * (Req 20.13). UF de destino e faixa são informativas e aparecem no selo. O preço fica vazio (Req 9.2).
 */
export const valoresDoRascunho = (rascunho) => (rascunho ? { categoria: rascunho.categoria ?? "", uf_vendedor: rascunho.uf_vendedor ?? "" } : {});
/**
 * Formulário de cadastro (Req 40.1). `valores`: o que o seller já digitou, para não perder ao redesenhar.
 * `rascunho`: o `rascunho_cadastro` do cadastro guiado; mostra o selo e os campos reaproveitados (FE Req 24.3).
 */
export function formularioAmigao({ categorias, valores = {}, enviando = false, rascunho = null }) {
  const r = AMIGAO.campos;
  return el(
    "form",
    { id: ID_FORMULARIO, class: "tela__formulario", "aria-labelledby": "titulo-formulario-amigao", "data-formulario": "amigao" },
    el("h2", { id: "titulo-formulario-amigao" }, AMIGAO.formulario),
    rascunho ? origemCadastroGuiado(rascunho) : null,
    rascunho ? el("p", { class: "texto-apoio", "data-cadastro-guiado": "preco" }, CADASTRO_GUIADO.preco_vazio) : null,
    campo({ id: idDoCampo("categoria"), nome: "categoria", rotulo: r.categoria, tipo: "selecao", obrigatorio: true, opcoes: categorias, valor: valores.categoria ?? "", motivoInvalido: "categoria_nao_mapeada" }),
    NUMERICOS.map(([nome, unidade]) =>
      campo({ id: idDoCampo(nome), nome, rotulo: r[nome], tipo: "numero", unidade, obrigatorio: true, valor: valores[nome] ?? "", formato: nome === "preco" ? "preco" : undefined, dica: nome === "preco" ? AMIGAO.dica_preco : undefined }),
    ),
    campo({ id: idDoCampo("uf_vendedor"), nome: "uf_vendedor", rotulo: r.uf_vendedor, tipo: "selecao", obrigatorio: true, opcoes: opcoesDeUf, valor: valores.uf_vendedor ?? "", motivoInvalido: "uf_invalida" }),
    el("div", { class: "acao-fixa" }, botao({ rotulo: AMIGAO.enviar, tipo: "submit", id: "analisar-produto", carregando: enviando })),
    el("div", { class: "tela__envio", "data-envio": true, role: "status" }),
  );
}
/** Texto do modal de "aplicar preço sugerido": traz o Preco_Alvo do Card, formatado (Req 40.4). */
export function textoDaConfirmacaoDoPreco({ card, acao }) {
  return acao === "aplicar_preco_sugerido" && typeof card.corpo.preco_alvo === "string" ? AMIGAO.card.confirmar_preco(formatarMoeda(Number(card.corpo.preco_alvo))) : undefined;
}
export function renderizar() {
  return cascaDaTela(id, estadoCarregando("amigao"));
}
export function aoMontar(raiz, ctx) {
  const doc = raiz.ownerDocument;
  const gerarId = () => globalThis.crypto.randomUUID();
  let dadosAtuais = null;
  let errosDoFormulario = []; // erros de S1 do último envio; reaplicados quando a tela é redesenhada
  let enviando = false; // evita duas análises ao mesmo tempo, mesmo que a tela seja redesenhada
  let tentativa = null; // { chave, id }: o mesmo formulário reenviado usa o mesmo id_formulario
  const rascunho = ctx.estado.consumirCadastroGuiado?.() ?? null; // cadastro guiado vindo do Mercado (Req 42.7)
  const formAtual = () => doc.getElementById(ID_FORMULARIO);
  const aviso = (texto) => {
    const alvo = formAtual()?.querySelector("[data-envio]");
    alvo?.replaceChildren(...(texto ? [montar(doc, typeof texto === "string" ? el("p", { class: "texto-apoio" }, texto) : texto)] : []));
  };
  async function enviar(valores) {
    if (enviando) return;
    const form = formAtual();
    const botaoEnviar = form.querySelector("#analisar-produto");
    const pedido = montarFormulario(valores, { sellerId: ctx.estado.sellerId, idFormulario: "", rascunhoCadastroId: rascunho?.id ?? null });
    if (!pedido) return;
    const chave = JSON.stringify(valores);
    if (tentativa?.chave !== chave) tentativa = { chave, id: gerarId() };
    pedido.id_formulario = tentativa.id;
    errosDoFormulario = [];
    enviando = true;
    definirCarregando(botaoEnviar, true);
    aviso(AMIGAO.analisando);
    try {
      const card = await ctx.api.gerarAnaliseAmigao(pedido);
      tentativa = null;
      if (card.corpo.estado === "invalido") {
        errosDoFormulario = card.corpo.erros;
        aviso(null);
        mostrarErros(doc, formAtual(), errosDoFormulario);
        return;
      }
      dadosAtuais.ids = [card.card_id, ...dadosAtuais.ids.filter((x) => x !== card.card_id)];
      ctx.estado.aplicarCard(card); // redesenha e leva o foco ao título do Card novo
      aviso(AMIGAO.analise_pronta);
    } catch (e) {
      aviso(el("p", { class: "tela__aviso" }, mensagemDeErro(e?.codigo, { correlacao: e?.correlacao })));
    } finally {
      enviando = false;
      const atual = formAtual()?.querySelector("#analisar-produto");
      if (atual) definirCarregando(atual, false);
    }
  }
  return comChat(raiz, ctx, "amigao", iniciarTela(raiz, ctx, {
    agente: "amigao",
    async carregar() {
      const [{ itens: categorias }, { itens }] = await Promise.all([ctx.api.listarCategorias(), ctx.api.listarCards({ sellerId: ctx.estado.sellerId, agente: "amigao" })]);
      // Cadastro guiado: a coluna de análises começa vazia, sem análises de outros produtos, até o seller
      // analisar este (revisão do designer-ux-a11y, item 13; docs/decisoes/mercado-tela.md, T16).
      const validos = itens.filter((c) => c.corpo.estado !== "invalido");
      dadosAtuais = { categorias, ids: rascunho ? [] : guardarCards(ctx.estado, validos) };
      return dadosAtuais;
    },
    desenhar(dados) {
      if (ctx.contexto?.agentes?.amigao === false) return estadoAgenteDesabilitado();
      const valores = formAtual() ? lerValores(formAtual()) : valoresDoRascunho(rascunho);
      const cards = dados.ids.map((i) => ctx.estado.card(i)).filter(Boolean);
      return el(
        "div",
        { class: "grade-amigao" },
        el("div", { class: "tela__secao" }, formularioAmigao({ categorias: dados.categorias, valores, rascunho })),
        el(
          "section",
          { class: "tela__secao", "aria-labelledby": "secao-analise-amigao" },
          el("h2", { id: "secao-analise-amigao" }, AMIGAO.analise),
          cards.length === 0 ? el("p", { class: "tela__estado", "data-estado-tela": "vazio", role: "status" }, AMIGAO.analise_vazia) : el("div", { class: "tela__grade" }, cards.map((c) => cardAmigao(c))),
        ),
      );
    },
    aoDesenhar() {
      const form = formAtual();
      if (!form) return null;
      const desligar = ligarFormulario(doc, form, { aoEnviar: enviar });
      if (errosDoFormulario.length > 0) mostrarErros(doc, form, errosDoFormulario);
      return desligar;
    },
    montarPayload: ({ card, acao }) => payloadDoCard(doc, card, acao),
    textoDaConfirmacao: textoDaConfirmacaoDoPreco,
    aoResultado(resultado) {
      if (resultado.resultado === "cancelada") notificacoesDe(doc).notificar({ texto: AMIGAO.card.cancelada, tipo: "info" });
    },
    ligar(area) {
      // Preço digitado fora do formato: o erro aparece no campo e nada é enviado (Req 40.9, 10.7).
      const aoClicarAjustar = (e) => {
        const b = e.target.closest?.('button[data-acao="ajustar_preco"]');
        const cardId = b?.closest?.("[data-card-id]")?.dataset.cardId;
        if (!cardId || precoDoCampo(doc, cardId) !== null) return;
        e.stopImmediatePropagation();
        mostrarErros(doc, area, [{ campo: `preco-${cardId}`, mensagem: AMIGAO.card.preco_invalido }]);
      };
      area.addEventListener("click", aoClicarAjustar, true);
      return () => area.removeEventListener("click", aoClicarAjustar, true);
    },
  }));
}

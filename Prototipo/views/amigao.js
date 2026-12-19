/**
 * Tela "Amigão" (tarefas 6.4 e 14.1; Req 38, 40.1 a 40.3, 40.7, 40.8, 1.1, 1.9, 1.10, 33.6, 33.8, 36.5).
 *
 * Formulário de cadastro à esquerda e análises à direita (`.grade-amigao`). O Painel só envia o
 * formulário e exibe o Card que a API devolve: Preco_Alvo e base, faixa, posição do preço, frete, risco
 * e confiança. Nenhum número de negócio nasce aqui, só formatação. Os erros de S1 (`erros[{campo,
 * motivo}]`) e o formato do preço aparecem junto do campo, com `aria-invalid` e `aria-describedby`
 * (tarefa 14.6, A-03); o servidor decide o valor. A confirmação do
 * "aplicar preço sugerido" é a 14.2.
 *
 * Estados: carregando, vazio, erro, fallback e Texto_Padrao (selos do `card`), dados insuficientes e
 * agente desabilitado.
 */
import { botao, definirCarregando } from "../components/botao.js";
import { campo, ligarFormulario, lerCampoNumerico, lerCampoPreco, lerValores, mostrarErros } from "../components/formulario.js";
import { AMIGAO, mensagemDeErro } from "../i18n/pt-BR.js";
import { el, montar } from "../lib/elemento.js";
import { cascaDaTela } from "./_casca.js";
import { cardAmigao, payloadDoCard } from "./_cards.js";
import { estadoAgenteDesabilitado, estadoCarregando, guardarCards, iniciarTela } from "./_comum.js";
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
 */
export function montarFormulario(valores, { sellerId, idFormulario }) {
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
    rascunho_cadastro_id: null,
  };
}
/** Formulário de cadastro (Req 40.1). `valores`: o que o seller já digitou, para não perder ao redesenhar. */
export function formularioAmigao({ categorias, valores = {}, enviando = false }) {
  const r = AMIGAO.campos;
  return el(
    "form",
    { id: ID_FORMULARIO, class: "tela__formulario", "aria-labelledby": "titulo-formulario-amigao", "data-formulario": "amigao" },
    el("h2", { id: "titulo-formulario-amigao" }, AMIGAO.formulario),
    campo({ id: idDoCampo("categoria"), nome: "categoria", rotulo: r.categoria, tipo: "selecao", obrigatorio: true, opcoes: categorias, valor: valores.categoria ?? "", motivoInvalido: "categoria_nao_mapeada" }),
    NUMERICOS.map(([nome, unidade]) =>
      campo({ id: idDoCampo(nome), nome, rotulo: r[nome], tipo: "numero", unidade, obrigatorio: true, valor: valores[nome] ?? "", formato: nome === "preco" ? "preco" : undefined, dica: nome === "preco" ? AMIGAO.dica_preco : undefined }),
    ),
    campo({ id: idDoCampo("uf_vendedor"), nome: "uf_vendedor", rotulo: r.uf_vendedor, tipo: "selecao", obrigatorio: true, opcoes: opcoesDeUf, valor: valores.uf_vendedor ?? "", motivoInvalido: "uf_invalida" }),
    el("div", { class: "acao-fixa" }, botao({ rotulo: AMIGAO.enviar, tipo: "submit", id: "analisar-produto", carregando: enviando })),
    el("div", { class: "tela__envio", "data-envio": true, role: "status" }),
  );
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
  const formAtual = () => doc.getElementById(ID_FORMULARIO);
  const aviso = (texto) => {
    const alvo = formAtual()?.querySelector("[data-envio]");
    alvo?.replaceChildren(...(texto ? [montar(doc, typeof texto === "string" ? el("p", { class: "texto-apoio" }, texto) : texto)] : []));
  };
  async function enviar(valores) {
    if (enviando) return;
    const form = formAtual();
    const botaoEnviar = form.querySelector("#analisar-produto");
    const pedido = montarFormulario(valores, { sellerId: ctx.estado.sellerId, idFormulario: "" });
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
      aviso(el("p", { class: "tela__aviso", role: "alert" }, mensagemDeErro(e?.codigo, { correlacao: e?.correlacao })));
    } finally {
      enviando = false;
      const atual = formAtual()?.querySelector("#analisar-produto");
      if (atual) definirCarregando(atual, false);
    }
  }
  return iniciarTela(raiz, ctx, {
    agente: "amigao",
    async carregar() {
      const [{ itens: categorias }, { itens }] = await Promise.all([ctx.api.listarCategorias(), ctx.api.listarCards({ sellerId: ctx.estado.sellerId, agente: "amigao" })]);
      dadosAtuais = { categorias, ids: guardarCards(ctx.estado, itens.filter((c) => c.corpo.estado !== "invalido")) };
      return dadosAtuais;
    },
    desenhar(dados) {
      if (ctx.contexto?.agentes?.amigao === false) return estadoAgenteDesabilitado();
      const valores = formAtual() ? lerValores(formAtual()) : {};
      const cards = dados.ids.map((i) => ctx.estado.card(i)).filter(Boolean);
      return el(
        "div",
        { class: "grade-amigao" },
        el("div", { class: "tela__secao" }, formularioAmigao({ categorias: dados.categorias, valores })),
        el(
          "section",
          { class: "tela__secao", "aria-labelledby": "secao-analise-amigao" },
          el("h2", { id: "secao-analise-amigao" }, AMIGAO.analise),
          cards.length === 0 ? el("p", { class: "tela__estado", "data-estado-tela": "vazio" }, AMIGAO.analise_vazia) : el("div", { class: "tela__grade" }, cards.map((c) => cardAmigao(c))),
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
  });
}

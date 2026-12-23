/**
 * Card, Destaque_Agente e esqueleto de carregamento (FE Req 8.1 a 8.8, 22.4, tarefa fe 2.4).
 *
 * O componente só monta o que recebe. Todo valor exibido (dado-chave, texto, n, confiança)
 * vem pronto da API_Painel e já formatado por quem chama (`lib/formatacao.js`). Nada aqui
 * calcula regra de negócio, e nada usa `innerHTML`: texto da API vira nó de texto.
 *
 * Ordem interna do Card (Req 8.2): cabeçalho com nome do agente e selos, título, dado-chave,
 * texto explicativo, metadados e ações. Os metadados do Req 38 da spec principal ficam no
 * rodapé, em texto de apoio (Req 8.3), seguidos dos controles "útil" e "não útil" (Req 8.8).
 * As ações do Card (`acoes_permitidas`) entram pelo parâmetro `acoes`, montado pelo
 * componente `acoes` (tarefa 2.9). Este arquivo não decide quais ações existem.
 *
 * Card clicável (Req 8.6): o título vira um link que cobre o Card inteiro (`.card__link::after`).
 * Assim o Card entra na ordem do Tab, ganha foco visível e o leitor de tela lê o destino.
 * Os botões internos ficam acima do link e continuam acionáveis.
 *
 * Transparência (FE Req 23.6, 23.7, tarefa fe 4.9): `transparenciaDoCard` junta a Trilha_Pipeline e
 * "por que esta decisão" (`decisoes`). O aviso de dado sensível aparece só com `dadoSensivel === true`.
 */
import { AGENTES, CARD, CONFIANCA, SELOS, formatarData } from "../i18n/pt-BR.js";
import { el, icone, soLeitor } from "../lib/elemento.js";
import { botao } from "./botao.js";
import { decisoes } from "./decisoes.js";
import { trilha } from "./trilha.js";
import { selo, seloFallback, seloIA, seloModoSimulado, seloTextoPadrao } from "./selo.js";
/** Limite de caracteres da frase do Destaque_Agente (Req 8.4). */
export const MAX_FRASE_DESTAQUE = 160;
/** Nomes de agente aceitos em `data-agente` (theme/agentes.css). */
export const CHAVES_DE_AGENTE = Object.freeze(Object.keys(AGENTES));
function agenteValido(agente, quem) {
  if (!Object.hasOwn(AGENTES, agente)) {
    throw new RangeError(`${quem}: agente "${agente}" inválido. Use ${CHAVES_DE_AGENTE.join(", ")}.`);
  }
  return AGENTES[agente];
}
/** Copia um nó acrescentando atributos (os nós de `lib/elemento.js` são dados simples). */
const comAtributos = (no, attrs) => ({ ...no, attrs: { ...no.attrs, ...attrs } });
/** Identidade do agente: ícone fixo e nome em texto, sempre juntos (Req 22.4). */
export function identidadeDoAgente(agente) {
  const { nome, icone: nomeIcone } = agenteValido(agente, "identidadeDoAgente");
  return el("span", { class: "agente-id", "data-agente": agente }, icone(nomeIcone, { tamanho: 20, classe: "agente-icone" }), el("span", {}, nome));
}
/** Controles "útil" e "não útil": botões terciários com ícone e rótulo acessível (Req 8.8). */
export function controlesDeFeedback({ desabilitado = false } = {}) {
  const botaoDe = (acao, rotulo, rotuloAcessivel, nomeIcone) =>
    comAtributos(botao({ rotulo, rotuloAcessivel, variante: "terciario", icone: nomeIcone, desabilitado }), { "data-acao": acao });
  return el(
    "div",
    { class: "card__feedback", role: "group", "aria-label": CARD.feedback },
    botaoDe("feedback_util", "útil", "marcar como útil", "thumbs-up"),
    botaoDe("feedback_nao_util", "não útil", "marcar como não útil", "thumbs-down"),
  );
}
/**
 * Selos do cabeçalho (Req 8.2, 9.3, 9.4). O Selo_IA aparece só quando há texto gerado por LLM
 * (`usaLlm` e não é texto padrão). Texto padrão, Modo_Simulado e fallback viram selos informativos.
 */
export function selosDoCard({ usaLlm = false, textoPadrao = false, modoSimulado = false, fallbackPerfil = null, dadosInsuficientes = false } = {}) {
  return [
    usaLlm && !textoPadrao && seloIA(),
    textoPadrao && seloTextoPadrao(),
    fallbackPerfil && seloFallback(fallbackPerfil),
    modoSimulado && seloModoSimulado(),
    dadosInsuficientes && selo({ cor: "atencao", icone: "triangle-alert", texto: SELOS.dados_insuficientes }),
  ];
}
/**
 * Metadados do rodapé (Req 8.3, 38.1 da spec principal): confiança, Data_Referencia, n e, quando
 * aplicável, "dados insuficientes". Em texto de apoio na Cor_Texto_Secundario, nunca só por cor.
 */
export function metadadosDoCard({ confianca, dataReferencia, n, dadosInsuficientes = false }) {
  if (!Object.hasOwn(CONFIANCA, confianca)) throw new RangeError(`metadadosDoCard: confiança "${confianca}" inválida.`);
  if (n !== undefined && n !== null && !(Number.isInteger(n) && n >= 0)) throw new RangeError("metadadosDoCard: n deve ser inteiro a partir de 0.");
  return el(
    "p",
    { class: ["card__metadados", "texto-meta"], "aria-label": CARD.metadados },
    el("span", { class: "card__meta", "data-meta": "confianca" }, CONFIANCA[confianca]),
    dataReferencia &&
      el("span", { class: "card__meta", "data-meta": "data" }, `${CARD.data_referencia}: `, el("time", { datetime: dataReferencia }, formatarData(dataReferencia))),
    n !== undefined && n !== null && el("span", { class: "card__meta", "data-meta": "n" }, CARD.amostra(n)),
    dadosInsuficientes && el("span", { class: "card__meta", "data-meta": "dados-insuficientes" }, CARD.dados_insuficientes),
  );
}
/**
 * Aviso de dado sensível (FE Req 23.7): ícone e texto, sem depender só de cor. Informativo, em
 * `role="note"`. O Painel não deduz nada: o aviso só existe quando o Card traz `dado_sensivel = true`.
 */
export const avisoDadoSensivel = () =>
  el("p", { class: ["aviso-status", "aviso-status--info", "card__aviso-sensivel", "texto-apoio"], role: "note", "data-aviso": "dado-sensivel" }, icone("info", { tamanho: 20 }), el("span", {}, SELOS.dado_sensivel));

/**
 * Trilha_Pipeline e "por que esta decisão", lado a lado abaixo do Card (FE Req 23.1, 23.6).
 * Recebe o Card da API (Esquema_Card 1.1) e devolve `null` quando ele não traz nenhum dos dois.
 */
export function transparenciaDoCard(c) {
  const t = trilha({ cardId: c.card_id, etapas: c.trilha });
  const d = decisoes({ cardId: c.card_id, itens: c.decisoes });
  return t || d ? el("div", { class: "card__transparencia" }, t, d) : null;
}

/**
 * Dado-chave que é frase (FE Req 8.2, tarefa fe 3.8): acima de 20 caracteres usa a escala de título
 * de seção, não a de indicador. "R$ 12.345,67" tem 12 caracteres e "88 concorrentes e 50% da receita
 * nos maiores sellers." tem 52. Só escolhe o estilo; o texto sai como chegou.
 */
const LIMITE_DADO_CURTO = 20;
const ehFrase = (dado) => String(dado).length > LIMITE_DADO_CURTO;

/**
 * Card (Req 8.1 a 8.8).
 *
 * @param {object} o
 * @param {"amigao"|"reviews"|"mercado"|"reativacao"} o.agente chave do agente (data-agente)
 * @param {string} o.titulo
 * @param {2|3|4} [o.nivelTitulo] nível do título, para manter a hierarquia da tela
 * @param {string} [o.dadoChave] valor em destaque, já formatado ("R$ 1.234,56")
 * @param {string} [o.rotuloDadoChave] o que o dado-chave mede ("preço sugerido")
 * @param {string} [o.texto] texto explicativo
 * @param {"baixa"|"media"|"alta"} o.confianca
 * @param {string} [o.dataReferencia] ISO "aaaa-mm-dd"
 * @param {number} [o.n]
 * @param {Array} [o.acoes] nós de ação (componente `acoes`)
 * @param {string} [o.href] torna o Card clicável (link do título cobre o Card)
 * @param {string} [o.destino] texto que anuncia o destino do clique, ex.: "abre o caso"
 * @param {boolean} [o.feedback] mostra "útil" e "não útil" (padrão: sim, Req 38.7)
 * @param {boolean} [o.dadoSensivel] `card.dado_sensivel`: mostra o aviso só quando for `true` (FE Req 23.7)
 * @param {object|null} [o.notas] `notasDeSinais(card.sinais_contexto)` (components/sinais.js, FE Req 24.1): faixa depois do texto
 */
export function card({
  agente,
  id,
  titulo,
  nivelTitulo = 3,
  dadoChave,
  rotuloDadoChave,
  texto,
  confianca,
  dataReferencia,
  n,
  dadosInsuficientes = false,
  usaLlm = false,
  textoPadrao = false,
  modoSimulado = false,
  fallbackPerfil = null,
  acoes = [],
  href,
  destino = CARD.destino_padrao,
  feedback = true,
  selecionado = false,
  dadoSensivel = false,
  notas = null,
} = {}) {
  agenteValido(agente, "card");
  if (!titulo) throw new TypeError("card: informe `titulo`.");
  if (![2, 3, 4].includes(nivelTitulo)) throw new RangeError("card: `nivelTitulo` deve ser 2, 3 ou 4.");
  const idTitulo = id ? `${id}-titulo` : undefined;
  const tituloNo = el(
    `h${nivelTitulo}`,
    { class: "card__titulo", id: idTitulo },
    href ? el("a", { class: "card__link", href }, titulo, soLeitor(` (${destino})`)) : titulo,
  );
  const selos = selosDoCard({ usaLlm, textoPadrao, modoSimulado, fallbackPerfil, dadosInsuficientes });
  const temAcoes = acoes.length > 0 || feedback;
  return el(
    "article",
    {
      class: ["card", href && "card--clicavel", selecionado && "card--selecionado"],
      id,
      "data-agente": agente,
      "aria-labelledby": idTitulo,
      "aria-current": selecionado ? "true" : undefined,
    },
    el("header", { class: "card__cabecalho" }, identidadeDoAgente(agente), el("span", { class: "card__selos" }, selos)),
    tituloNo,
    dadoChave &&
      el(
        "p",
        { class: ["card__dado-chave", ehFrase(dadoChave) && "card__dado-chave--frase"] },
        rotuloDadoChave && el("span", { class: ["card__dado-rotulo", "texto-apoio"] }, rotuloDadoChave),
        el("strong", { class: "card__dado-valor" }, dadoChave),
      ),
    texto && el("p", { class: "card__texto" }, texto),
    notas,
    dadoSensivel === true && avisoDadoSensivel(),
    el("footer", { class: "card__rodape" }, metadadosDoCard({ confianca, dataReferencia, n, dadosInsuficientes }), temAcoes && el("div", { class: "card__acoes" }, acoes, feedback && controlesDeFeedback())),
  );
}
/**
 * Destaque_Agente (Req 8.4, 8.5): ícone do agente, frase de até 160 caracteres e link de ação.
 * `variante`: "escuro" (Cor_Marinho, texto branco) ou "neutro" (Cor_Fundo_Neutro, texto marinho).
 * Com texto gerado por LLM, mostra o Selo_IA junto à frase.
 */
export function destaqueAgente({ agente, frase, acao, variante = "escuro", usaLlm = false } = {}) {
  const { nome, icone: nomeIcone } = agenteValido(agente, "destaqueAgente");
  if (!["escuro", "neutro"].includes(variante)) throw new RangeError(`destaqueAgente: variante "${variante}" inválida.`);
  if (typeof frase !== "string" || frase.trim() === "") throw new TypeError("destaqueAgente: informe `frase`.");
  if ([...frase].length > MAX_FRASE_DESTAQUE) throw new RangeError(`destaqueAgente: a frase tem mais de ${MAX_FRASE_DESTAQUE} caracteres.`);
  if (!acao?.rotulo || !acao?.href) throw new TypeError("destaqueAgente: informe `acao` com `rotulo` e `href`.");
  return el(
    "section",
    { class: ["destaque-agente", variante === "escuro" ? "superficie-escura" : "superficie-neutra"], "data-agente": agente, "aria-label": `${CARD.destaque}: ${nome}` },
    icone(nomeIcone, { tamanho: 24, classe: "agente-icone" }),
    el(
      "div",
      { class: "destaque-agente__corpo" },
      el("p", { class: "destaque-agente__agente" }, nome),
      el("p", { class: "destaque-agente__frase" }, frase),
      usaLlm && el("p", { class: "destaque-agente__selo" }, seloIA()),
    ),
    el("a", { class: "destaque-agente__acao", href: acao.href }, acao.rotulo),
  );
}
/**
 * Esqueleto de carregamento (Req 8.7): mesma estrutura e mesmas dimensões do Card final, em blocos
 * estáticos (sem brilho animado, Req 18.2). O texto "Carregando" é anunciado uma vez, por `role="status"`.
 * Com `anunciar: false` o esqueleto fica `aria-hidden` (A-09: a tela anuncia o conjunto uma vez).
 */
export function esqueletoDeCard({ agente, comDadoChave = true, linhasDeTexto = 3, anunciar = true } = {}) {
  if (agente) agenteValido(agente, "esqueletoDeCard");
  const bloco = (classe) => el("span", { class: ["esqueleto__bloco", classe], "aria-hidden": "true" });
  return el(
    "article",
    { class: "card card--esqueleto", "data-agente": agente, "aria-busy": "true", ...(anunciar ? { role: "status" } : { "aria-hidden": "true" }) },
    anunciar && soLeitor(CARD.carregando),
    el("div", { class: "card__cabecalho", "aria-hidden": "true" }, bloco("esqueleto__agente"), bloco("esqueleto__selo")),
    bloco("esqueleto__titulo"),
    comDadoChave && bloco("esqueleto__dado"),
    Array.from({ length: linhasDeTexto }, () => bloco("esqueleto__linha")),
    el("div", { class: "card__rodape", "aria-hidden": "true" }, el("div", { class: "esqueleto__metadados" }, bloco("esqueleto__meta-confianca"), bloco("esqueleto__meta-data"), bloco("esqueleto__meta-amostra")), bloco("esqueleto__acao")),
  );
}

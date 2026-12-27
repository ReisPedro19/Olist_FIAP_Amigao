/**
 * Montagem dos Cards por tipo (tarefa 6.4; Req 38, 40, 41, 42, 43; Esquema_Card 1.1).
 *
 * Cada função recebe o Card da API (e o estado do seller) e devolve nós. Só dá forma ao que veio da
 * API: textos, rótulos e formatação. Nenhum número de negócio é calculado aqui. As ações vêm de
 * `acoes_permitidas` pelo componente `acoes` (Property F8).
 */
import { acoesDoCard, blocoDeChecks, rotuloDaAcao } from "../components/acoes.js";
import { botao } from "../components/botao.js";
import { card as cardBase } from "../components/card.js";
import { campo, contarCaracteres, lerCampoNumerico } from "../components/formulario.js";
import { ACAO_CONCLUIDA, AMIGAO, CONTROLES, MERCADO, NIVEIS, TERMOS } from "../i18n/pt-BR.js";
import { camposReaproveitados } from "../components/selo.js";
import { formatarData, formatarMoeda, formatarNumero, formatarPercentual } from "../lib/formatacao.js";
import { el, icone } from "../lib/elemento.js";
import { TEXTOS } from "./_textos.js";
import { avisoDadosInsuficientes, cardInvalido, clienteCurto, envolverCard, trilhaDoCard } from "./_comum.js";

const AGENTE_DO_CARD = { amigao: "amigao", reviews_alertas: "reviews", mercado: "mercado", reativacao: "reativacao" };

/** Propriedades comuns do componente `card` a partir dos campos comuns do Esquema_Card. */
function comuns(c) {
  return {
    agente: AGENTE_DO_CARD[c.agente],
    id: `cartao-${c.card_id}`,
    confianca: c.confianca,
    dataReferencia: c.data_referencia,
    n: c.n,
    dadosInsuficientes: c.dados_insuficientes,
    usaLlm: c.usa_llm,
    textoPadrao: c.texto_padrao,
    modoSimulado: c.modo_simulado,
    fallbackPerfil: c.fallback ? c.perfil_usado : null,
    feedback: false,
    dadoSensivel: c.dado_sensivel === true,
  };
}

/** Monta o Card, ou a mensagem de Card inválido se o contrato for violado (Req 46.6). */
function seguro(c, montarCard) {
  try {
    return montarCard();
  } catch (e) {
    if (e instanceof RangeError || e instanceof TypeError) {
      console.warn(`Card ${c.card_id} inválido: ${e.message}`);
      return cardInvalido(c.card_id);
    }
    throw e;
  }
}

const dl = (itens) =>
  el(
    "dl",
    { class: "tela__resumo" },
    itens.filter(Boolean).flatMap(([rotulo, valor, extras]) => [el("dt", { ...extras }, rotulo), el("dd", { ...extras }, valor)]),
  );

/** Texto editável: guarda o que o seller digitou e mostra os checks do 422 junto ao campo (Req 25.6). */
function campoDeTexto(c, { valor, rotulo, limiteFrases, limiteCaracteres, motivos, textosChecks }) {
  const id = `texto-${c.card_id}`;
  const contador = limiteFrases ? { limite: limiteFrases, tipo: "frases" } : limiteCaracteres ? { limite: limiteCaracteres, tipo: "caracteres" } : undefined;
  const no = campo({ id, rotulo, tipo: "area", valor, contador, linhas: 4 });
  // O componente `acoes` lê o texto pelo `data-card-id` do campo. Com checks do 422, o campo fica `aria-invalid` e aponta para o bloco.
  const idChecks = `checks-${c.card_id}`;
  const recusado = motivos?.length > 0;
  const comId = (n) =>
    n.tag === "textarea"
      ? { ...n, attrs: { ...n.attrs, "data-card-id": c.card_id, "aria-invalid": recusado ? "true" : n.attrs["aria-invalid"], "aria-describedby": [n.attrs["aria-describedby"], recusado && idChecks].filter(Boolean).join(" ") } }
      : { ...n, filhos: n.filhos.map((f) => (typeof f === "string" ? f : comId(f))) };
  return [comId(no), recusado ? blocoDeChecks({ id: idChecks, motivos, textos: textosChecks }) : null];
}

// ---- Amigão (Req 40.2, 40.7, 40.8) ----
/** Liga o botão ao texto que explica por que está desabilitado. */
const comAria = (no, idDescricao) => ({ ...no, attrs: { ...no.attrs, "aria-describedby": idDescricao } });
const moeda = (v) => formatarMoeda(Number(v));
/** Destaque do peso do frete sobre o preço (Req 40.7): ícone, texto e cor, nunca só cor. */
export function destaqueFretePesa(c) {
  const frete = c.corpo.frete;
  const regra = c.decisoes?.find((d) => d.regra === "sinal_pesa");
  const pct = formatarPercentual(frete.frete_sobre_preco_pct);
  const texto = typeof regra?.limiar === "number" ? AMIGAO.frete_pesa.texto_com_limite(pct, formatarPercentual(regra.limiar, 0)) : AMIGAO.frete_pesa.texto(pct);
  return el(
    "div",
    { class: "tela__destaque-frete", role: "note", "data-destaque": "sinal-pesa" },
    icone("triangle-alert", { tamanho: 20 }),
    el("p", {}, el("strong", {}, AMIGAO.frete_pesa.titulo), " ", texto),
  );
}
/** Números da análise, já formatados (Req 40.2): base, faixa, posição, frete, risco e confiança. */
function numerosDaAnalise(c) {
  const k = c.corpo;
  const ca = AMIGAO.card;
  const base = k.base_preco_alvo;
  const comFaixa = !c.dados_insuficientes;
  return el(
    "section",
    { class: "tela__numeros", "aria-label": ca.numeros },
    dl([
      k.cadastro?.nome_exibicao ? [ca.categoria, k.cadastro.nome_exibicao] : null,
      base ? [ca.base_rotulo, ca.base(base.n, formatarData(base.data_referencia))] : null,
      comFaixa ? [ca.faixa, `${moeda(k.faixa.p25)} a ${moeda(k.faixa.p75)}`] : null,
      comFaixa ? [ca.metade, moeda(k.faixa.p50)] : null,
      comFaixa && k.faixa.posicao ? [ca.posicao_rotulo, ca.posicao[k.faixa.posicao]] : null,
      comFaixa ? [ca.frete, moeda(k.frete.frete_medio)] : null,
      comFaixa ? [ca.frete_sobre_preco, formatarPercentual(k.frete.frete_sobre_preco_pct), k.frete.sinal_pesa ? { "data-destaque": "sinal-pesa" } : null] : null,
      [ca.risco, NIVEIS[k.risco.classe]],
      [ca.confianca, NIVEIS[k.confianca.confianca_agente]],
      k.confianca.motivos?.length ? [ca.confianca_motivos, k.confianca.motivos.join(" ")] : null,
    ]),
  );
}
/** Card de análise do Amigão (Req 40.2, 40.7, 40.8). Card `invalido` não vira Card: os erros vão ao campo. */
export function cardAmigao(c, { checks } = {}) {
  void checks;
  return seguro(c, () => {
    const k = c.corpo;
    const ca = AMIGAO.card;
    const temPreco = typeof k.preco_alvo === "string";
    const decisao = k.decisao?.acao
      ? el("p", { class: "tela__decisao" }, `${ca.decisao}: ${ACAO_CONCLUIDA[k.decisao.acao].replace(/\.$/, "")}`, k.decisao.preco_final ? ` (${moeda(k.decisao.preco_final)})` : "")
      : null;
    // Campo de preço do seller: serve para ajustar o preço e, depois de aplicar o sugerido, mostra o valor
    // aplicado. Fica sempre editável (Req 40.9); o Painel não grava nada no cadastro.
    const precoAplicado = typeof k.decisao?.preco_final === "string" ? formatarNumero(Number(k.decisao.preco_final), 2) : null;
    const preco =
      c.acoes_permitidas.includes("ajustar_preco") || precoAplicado
        ? campo({ id: `preco-${c.card_id}`, rotulo: precoAplicado ? ca.campo_preco_aplicado : ca.campo_preco, tipo: "numero", unidade: "R$", dica: precoAplicado ? ca.dica_preco_aplicado : AMIGAO.dica_preco, valor: precoAplicado ?? "" })
        : null;
    // Preco_Alvo nulo: a ação aparece desabilitada e o motivo fica escrito (Req 40.10). Não faz parte de
    // `acoes_permitidas`, então não é um botão de ação (Property F8).
    const semAlvo = c.estado === "analisado" && !temPreco && !c.acoes_permitidas.includes("aplicar_preco_sugerido");
    const idMotivo = `motivo-aplicar-${c.card_id}`;
    const aplicarIndisponivel = semAlvo
      ? el(
          "div",
          { class: "tela__acao-indisponivel", "data-acao-indisponivel": "aplicar_preco_sugerido" },
          comAria(botao({ rotulo: rotuloDaAcao("aplicar_preco_sugerido", c.tipo), variante: "secundario", desabilitado: true }), idMotivo),
          el("p", { class: "texto-apoio", id: idMotivo }, ca.indisponivel((ca.sem_preco[k.motivo_preco_alvo] ?? ca.sem_preco.dados_insuficientes).replace(/\.$/, ""))),
        )
      : null;
    return envolverCard(
      c.card_id,
      cardBase({
        ...comuns(c),
        titulo: ca.titulo,
        dadoChave: temPreco ? moeda(k.preco_alvo) : undefined,
        rotuloDadoChave: ca.preco_sugerido,
        texto: temPreco ? [...k.texto.frases, ...k.texto.bullets].join(" ") : [AMIGAO.card.sem_preco[k.motivo_preco_alvo] ?? "", ...k.texto.frases].filter(Boolean).join(" "),
        acoes: [preco, aplicarIndisponivel, ...acoesDoCard(c)],
      }),
      decisao,
      k.frete.sinal_pesa ? destaqueFretePesa(c) : null,
      c.dados_insuficientes ? avisoDadosInsuficientes() : null,
      numerosDaAnalise(c),
      trilhaDoCard(c),
    );
  });
}
/** Payload do Amigão: preço digitado com vírgula vira o decimal da API (formatação, não regra). */
export function precoDoCampo(doc, cardId) {
  const entrada = doc.getElementById(`preco-${cardId}`);
  const r = lerCampoNumerico(entrada?.value ?? "", { obrigatorio: true });
  return r.erro || typeof r.valor !== "number" ? null : r.valor.toFixed(2);
}

// ---- Reviews + Alertas ----
export const tituloDoCaso = (c) => TEXTOS.reviews.tipos[c.corpo.tipo] ?? c.corpo.tipo;
/** Motivo da classificação do caso, em pt-BR (Req 41.2). */
export const motivoDoCaso = (c) => TEXTOS.reviews.motivo_do_caso(TEXTOS.reviews.motivos_caso[c.corpo.classificacao?.motivo] ?? c.corpo.classificacao?.motivo ?? "");
/** Tempo desde a abertura (Req 41.2), do campo `tempos.aberto_ha_dias` da API. Sem o campo, mostra a data de abertura. */
export const aberturaDoCaso = (c) => (Number.isInteger(c.corpo.tempos?.aberto_ha_dias) ? TEXTOS.reviews.aberto_ha(c.corpo.tempos.aberto_ha_dias) : formatarData(c.corpo.tempos?.aberto_em));
/** Limite de frases da resposta ao cliente (Req 41.6, 14.10), o mesmo `MAX_FRASES_RESPOSTA` do back-end. */
export const LIMITE_FRASES_RESPOSTA = 4;

export function cardCaso(c, { checks, textoEditado }) {
  return seguro(c, () => {
    const corpo = c.corpo;
    const rascunho = corpo.rascunho;
    const utilizavel = rascunho && ["proposto", "editado"].includes(rascunho.status);
    const editavel = c.acoes_permitidas.some((a) => ["editar", "aprovar"].includes(a));
    const campoTexto = editavel && utilizavel ? campoDeTexto(c, { valor: textoEditado ?? rascunho.resposta, rotulo: TEXTOS.reviews.resposta, limiteFrases: LIMITE_FRASES_RESPOSTA, motivos: checks.get(c.card_id) }) : [];
    return envolverCard(
      c.card_id,
      cardBase({
        ...comuns(c),
        titulo: tituloDoCaso(c),
        texto: rascunho?.resumo ?? (corpo.status === "escalado" ? TEXTOS.reviews.sem_resposta_escalado : TEXTOS.reviews.sem_rascunho),
        acoes: [...campoTexto, ...acoesDoCard(c)],
      }),
      el("p", { class: "texto-apoio", "data-caso": "motivo" }, `${motivoDoCaso(c)} · ${aberturaDoCaso(c)}`),
      corpo.mensagem_cliente
        ? el("blockquote", { class: "tela__citacao" }, el("p", { class: "texto-apoio" }, TEXTOS.reviews.mensagem_cliente), el("p", {}, corpo.mensagem_cliente))
        : el("p", { class: "texto-apoio", "data-caso": "sem-mensagem" }, TEXTOS.reviews.sem_mensagem),
      corpo.escalonamento?.escalado ? el("p", { class: "tela__aviso", role: "note" }, `${TEXTOS.reviews.escalado} ${TEXTOS.escalonamento_motivo(TEXTOS.reviews.motivos_escalonamento[corpo.escalonamento.motivo] ?? corpo.escalonamento.motivo)}`) : null,
      corpo.contato?.bloqueio ? el("p", { class: "tela__aviso", role: "note" }, TEXTOS.reviews.bloqueios[corpo.contato.bloqueio] ?? "") : null,
      trilhaDoCard(c),
    );
  });
}

// ---- Olist Plus · Mercado ----
/**
 * Card da oportunidade (Req 42.1, 42.2, 17.3, 16.4). Título, dado-chave, confiança e próximo passo vêm
 * prontos da API; a origem (data de referência e vendas comparáveis) fica só no rodapé do Card (Req 17.3).
 * A faixa de preço traz a dica do glossário (FE Req 14.3, `TERMOS.faixa_de_preco`). As métricas recebem o
 * rótulo "por item" (faixa de preço e frete, por item vendido) ou "por pedido" (prazo), como o S3 as calcula. Ações só de `acoes_permitidas` (Property F8): `seguida` e
 * `ignorada` trazem só o feedback.
 *
 * `cadastro`: algo com `get(card_id)` que devolve o `rascunho_cadastro` guardado depois de `seguir`, ou nada.
 * Com rascunho, o Card mostra os campos reaproveitados e o link para o cadastro guiado no Amigão (Req 42.7).
 */
/** Números da oportunidade (Req 16.4), num `details`: preço e frete por item, prazo por pedido. */
function metricasDaOportunidade(m) {
  const t = MERCADO.metricas;
  return el(
    "details",
    { class: "tela__detalhes" },
    el("summary", {}, t.titulo),
    dl([
      [t.concorrentes, formatarNumero(m.concorrentes)],
      [t.concentracao, formatarPercentual(m.concentracao_top10 * 100)],
      [t.faixa, [t.faixa_valor(formatarMoeda(m.preco_p25), formatarMoeda(m.preco_p75)), el("p", { class: "texto-apoio", "data-dica": "faixa" }, TERMOS.faixa_de_preco.dica)], { "data-metrica": "faixa" }],
      [t.frete, formatarMoeda(m.frete_medio), { "data-metrica": "frete" }],
      [t.prazo, formatarNumero(m.prazo_medio, 1), { "data-metrica": "prazo" }],
    ]),
  );
}

export function cardOportunidade(c, { cadastro } = {}) {
  return seguro(c, () => {
    const corpo = c.corpo;
    const r = cadastro?.get(c.card_id) ?? null;
    return envolverCard(
      c.card_id,
      cardBase({
        ...comuns(c),
        titulo: corpo.texto.titulo,
        dadoChave: corpo.texto.dado_chave,
        texto: [...corpo.texto.frases, corpo.texto.proximo_passo].filter(Boolean).join(" "),
        acoes: acoesDoCard(c),
      }),
      metricasDaOportunidade(corpo.metricas),
      r ? cadastroGuiado(c.card_id, r) : null,
      trilhaDoCard(c),
    );
  });
}

/**
 * Card do relatório semanal (Req 42.9; tarefa 18.14): retrato da quinta-feira, só para leitura. Sem
 * ações, sem "útil" e sem cadastro guiado. Tem a trilha ("ver como foi calculado") e "por que esta
 * decisão" (FE Req 23.1, 23.6; T23): o relatório é o retrato de outra execução, e a trilha do Card da
 * lista não explica este. Os ids do Card, da trilha e das decisões ganham o prefixo `relatorio-` para não
 * repetir os do Card da lista quando o `card_id` coincide (`transparenciaDoCard` gera os ids a partir do
 * `card_id`). Fica fora de `data-card`: o redesenho e o foco das ações não o acham. Os botões da trilha e
 * das decisões são ligados por delegação na área da tela (`ligarTrilhas` e `ligarDecisoes` em `_comum.js`).
 */
export function cardDoRelatorio(c) {
  return seguro(c, () => {
    const corpo = c.corpo;
    return el(
      "div",
      { class: "tela__card", "data-card-relatorio": c.card_id },
      cardBase({
        ...comuns(c),
        id: `relatorio-cartao-${c.card_id}`,
        nivelTitulo: 4,
        titulo: corpo.texto.titulo,
        dadoChave: corpo.texto.dado_chave,
        // Sem o próximo passo ("Seguir para..."): aqui não há ação, e o texto `so_leitura` aponta a lista.
        texto: corpo.texto.frases.join(" "),
        acoes: [],
        feedback: false,
      }),
      metricasDaOportunidade(corpo.metricas),
      trilhaDoCard({ ...c, card_id: `relatorio-${c.card_id}` }),
    );
  });
}

/** Campos reaproveitados do `rascunho_cadastro` e o link para o Amigão (Req 42.7, 20.13). Valores entram como texto. */
function cadastroGuiado(cardId, r) {
  const link = botao({ rotulo: CONTROLES.abrir_cadastro_guiado, variante: "secundario", href: "#/amigao" });
  return el(
    "section",
    { class: "tela__cadastro", "aria-labelledby": `cadastro-${cardId}` },
    el("h4", { id: `cadastro-${cardId}` }, MERCADO.cadastro),
    el("p", { class: "texto-apoio" }, MERCADO.cadastro_aviso),
    camposReaproveitados(r),
    { ...link, attrs: { ...link.attrs, "data-cadastro-guiado": cardId } },
  );
}

// ---- Olist Plus · Reativação (Req 43.3 a 43.8, 19.10) ----
/** Limite de caracteres da mensagem: o de `corpo.mensagem.limite`, ou 300 (Req 19.6) quando o Card não traz. */
export const limiteDaMensagem = (c) => (Number.isInteger(c?.corpo?.mensagem?.limite) && c.corpo.mensagem.limite > 0 ? c.corpo.mensagem.limite : 300);
/** O texto passou do limite (Req 43.4)? Só conta caracteres, como o contador do campo. */
export const excedeLimite = (texto, limite) => contarCaracteres(texto) > limite;
/** Percentual de cupom, já em pontos percentuais: "10%" ou "7,5%". */
const pctDoCupom = (v) => formatarPercentual(v, Number.isInteger(v) ? 0 : 1);
/** Oferta do S4 em texto (cupom ou cross-sell), ou o motivo da indisponibilidade (Req 43.8). */
function textoDaOferta(oferta, nomeCategoria) {
  const t = TEXTOS.reativacao;
  if (oferta?.tipo === "cupom" && typeof oferta.cupom?.valor_pct === "number") return t.oferta_cupom(pctDoCupom(oferta.cupom.valor_pct));
  const nome = oferta?.tipo === "cross_sell" && oferta.categoria_sugerida ? nomeCategoria(oferta.categoria_sugerida) : null;
  // No meio da frase o nome começa em minúscula, salvo sigla ("CDs"), como o S5 faz na mensagem.
  if (nome) return t.oferta_cross_sell(nome.length > 1 && nome[1] === nome[1].toUpperCase() && /\p{Lu}/u.test(nome[1]) ? nome : nome[0].toLowerCase() + nome.slice(1));
  return null;
}
/** Aviso de bloqueio da aprovação por excesso de caracteres (Req 43.4). Fica oculto até o texto passar do limite. */
export function avisoExcede(c, { visivel }) {
  return el("p", { class: ["tela__aviso", "texto-apoio"], id: `excede-${c.card_id}`, "data-excede": c.card_id, "data-limite": limiteDaMensagem(c), hidden: !visivel }, TEXTOS.reativacao.excede_300(formatarNumero(limiteDaMensagem(c))));
}
/** Bloqueia o botão "aprovar" quando o texto passa do limite e liga o botão ao aviso (Req 43.4). */
function bloquearAprovar(nos, c, bloquear) {
  if (!bloquear) return nos;
  const trocar = (n) => {
    if (!n || typeof n === "string") return n;
    if (n.attrs?.["data-acao"] === "aprovar") return { ...n, attrs: { ...n.attrs, disabled: true, "aria-describedby": `excede-${c.card_id}` } };
    return { ...n, filhos: n.filhos.map(trocar) };
  };
  return nos.map(trocar);
}
/**
 * Card da mensagem de reativação. Mostra a oferta, a mensagem com o contador "n de 300" (Req 43.3) e só as
 * ações de `acoes_permitidas` (Req 43.5, 19.10). Oferta indisponível: o motivo, sem ações de aprovação (Req 43.8).
 * Fora de `sugerida` a mensagem fica só para leitura. `nomeCategoria(valor)` devolve o nome de exibição recebido
 * da API (`GET /v1/categorias`) ou `null`; sem nome, a oferta de cross-sell não cita a categoria (FE Req 14.9).
 */
export function cardMensagem(c, { checks, textoEditado, nomeCategoria = () => null }) {
  return seguro(c, () => {
    const corpo = c.corpo;
    const t = TEXTOS.reativacao;
    const indisponivel = corpo.status === "indisponivel" || corpo.oferta?.tipo === "indisponivel";
    const editavel = !indisponivel && (c.acoes_permitidas.includes("editar") || c.acoes_permitidas.includes("aprovar"));
    const limite = limiteDaMensagem(c);
    const valor = textoEditado ?? corpo.mensagem?.texto ?? "";
    const campoTexto = editavel ? campoDeTexto(c, { valor, rotulo: t.mensagem, limiteCaracteres: limite, motivos: checks.get(c.card_id), textosChecks: t.checks }) : [];
    const leitura =
      !editavel && !indisponivel && corpo.mensagem?.texto
        ? [el("p", { class: "texto-apoio" }, t.mensagem_registrada), el("blockquote", { class: "tela__citacao", "data-mensagem": c.card_id }, el("p", {}, corpo.mensagem.texto))]
        : [];
    const excede = editavel && excedeLimite(valor, limite);
    const oferta = indisponivel ? null : textoDaOferta(corpo.oferta, nomeCategoria);
    return envolverCard(
      c.card_id,
      cardBase({
        ...comuns(c),
        titulo: t.cliente(clienteCurto(corpo.cliente_pseudo)),
        nivelTitulo: 3,
        texto: indisponivel ? ((Object.hasOwn(t.motivos_indisponivel, String(corpo.oferta?.motivo)) ? t.motivos_indisponivel[corpo.oferta.motivo] : null) ?? t.indisponivel_padrao) : [oferta, t.nao_enviada].filter(Boolean).join(" "),
        acoes: [...leitura, ...campoTexto, editavel ? avisoExcede(c, { visivel: excede }) : null, ...bloquearAprovar(acoesDoCard(c), c, excede)].filter(Boolean),
      }),
      trilhaDoCard(c),
    );
  });
}

/**
 * Payload de uma ação a partir dos campos da tela (Req 25.6). Só lê e formata: texto digitado e preço
 * com vírgula. O `aprovar` só leva o texto se o seller o mudou.
 */
export function payloadDoCard(doc, card, acao) {
  const vazio = { texto_editado: null, preco: null };
  if (acao === "ajustar_preco") return { ...vazio, preco: precoDoCampo(doc, card.card_id) };
  if (acao !== "editar" && acao !== "aprovar") return vazio;
  const campoTexto = doc.getElementById(`texto-${card.card_id}`);
  if (!campoTexto) return vazio;
  const original = card.corpo.rascunho?.resposta ?? card.corpo.mensagem?.texto ?? "";
  return acao === "aprovar" && campoTexto.value === original ? vazio : { ...vazio, texto_editado: campoTexto.value };
}

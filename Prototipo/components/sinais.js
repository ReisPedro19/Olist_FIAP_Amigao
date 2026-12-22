/**
 * Notas de sinal e interações entre agentes na interface (FE Req 24.1, 24.2, 24.4 a 24.7, tarefa fe 4.3).
 *
 * O Painel só mostra o que a API entrega. Nada aqui calcula regra de negócio, decide quem foi excluído
 * ou conta clientes: os valores chegam prontos (`card.sinais_contexto`, resposta de `GET /v1/reativacao/fila`
 * e `GET /v1/reativacao/resumo`, `GET /v1/analise-humana`). Texto da API vira nó de texto, nunca HTML.
 *
 * - `notaDeSinal` e `notasDeSinais`: faixa no Card com o nome do agente de origem e o resumo (Req 24.1).
 *   `log_de_jornada` nunca vira nota de Card: só aparece no Log/Auditoria (Req 24.6, `entradaDeJornada`).
 * - `motivoDeExclusao`: motivo e origem de um cliente excluído da Reativação (Req 24.2). O sinal
 *   `atendimento_recentemente_aberto` sempre mostra a origem "Reviews + Alertas".
 * - Cliente só por `cliente_pseudo`, em forma curta (Req 24.4). Se um texto da API trouxer e-mail, CPF ou
 *   telefone, `ocultarPii` troca o trecho por "dado oculto" antes de desenhar (defesa em profundidade; o
 *   mascaramento no servidor continua sendo a barreira principal).
 * - `grupoDeControle`: só a quantidade de clientes, sem lista (Req 24.7).
 * - `abasDoLog`, `painelAnaliseHumana`, `ligarAbas`, `ligarAnaliseHumana`: aba "Análise humana" só para o
 *   Administrador, com a Fila_Analise_Humana e as decisões "piloto no Mercado", "revisão PDCA" e "sem ação"
 *   (Req 24.5). Para o seller, `abasDoLog` devolve só o painel do registro.
 *
 * Acessibilidade: a nota é um `<li>` dentro de uma lista rotulada, com ícone e nome do agente (a cor sozinha
 * não comunica). As abas seguem o padrão WAI-ARIA: `role="tablist"`, setas, Home e End, `tabindex` móvel.
 * O resultado da decisão e o erro são anunciados na região `role="status"` do item.
 */
import { AGENTE_POR_ID_TECNICO, AGENTES, SINAIS } from "../i18n/pt-BR.js";
import { el, icone } from "../lib/elemento.js";
import { botao } from "./botao.js";
import { casasRecebidas } from "./decisoes.js";
import { formatarNumero } from "../lib/formatacao.js";

/** Tipos de sinal da enumeração fixa do Barramento (Req 20.1). */
export const TIPOS_DE_SINAL = Object.freeze(["risco_logistico_alto", "log_de_jornada", "atendimento_recentemente_aberto", "padrao_recorrente"]);
/** Saídas da decisão humana (OpenAPI `DecisaoAnaliseHumana`, R-10). */
export const DECISOES_ANALISE = Object.freeze(["piloto_mercado", "revisao_pdca", "sem_acao"]);

const tem = (tabela, chave) => typeof chave === "string" && Object.hasOwn(tabela, chave);
const traduzir = (tabela, codigo) => (tem(tabela, codigo) ? tabela[codigo] : String(codigo));

// ---- PII ----
const PADROES_PII = [
  /[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g, // e-mail
  /\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b/g, // CPF
  /(?:\+?55\s?)?\(?\b\d{2}\)?\s?9?\d{4}[-\s]?\d{4}\b/g, // telefone
];
/** Troca e-mail, CPF e telefone por "dado oculto". Devolve texto; não é regra de negócio. */
export function ocultarPii(texto) {
  return PADROES_PII.reduce((t, re) => t.replace(re, SINAIS.dado_oculto), String(texto ?? ""));
}
/** Forma curta do `cliente_pseudo` ("····ab12"), a mesma das telas. */
export const clienteCurto = (pseudo) => `····${String(pseudo).slice(-4)}`;

/** Nome fixo do agente a partir do id técnico do contrato (`reviews_alertas`). `null` se desconhecido. */
export function nomeDoAgenteDeOrigem(origem) {
  return tem(AGENTE_POR_ID_TECNICO, origem) ? AGENTES[AGENTE_POR_ID_TECNICO[origem]].nome : null;
}

// ---- Nota de sinal no Card (Req 24.1, 24.6) ----
/**
 * Nota de um sinal de contexto: ícone, nome do agente de origem e resumo.
 * Devolve `null` para `log_de_jornada` (só no Log/Auditoria, Req 24.6), para origem desconhecida e para
 * sinal sem resumo.
 * @param {{tipo:string, origem:string, resumo:string}} sinal item de `card.sinais_contexto`
 */
export function notaDeSinal(sinal) {
  if (!sinal || sinal.tipo === "log_de_jornada") return null;
  const nome = nomeDoAgenteDeOrigem(sinal.origem);
  if (!nome || typeof sinal.resumo !== "string" || sinal.resumo.trim() === "") return null;
  return el(
    "li",
    { class: ["nota-sinal", "texto-apoio"], "data-sinal": sinal.tipo, "data-origem": sinal.origem },
    icone("info", { tamanho: 20, classe: "nota-sinal__icone" }),
    el("span", { class: "nota-sinal__corpo" }, el("strong", { class: "nota-sinal__agente" }, SINAIS.nota(nome)), el("span", { class: "nota-sinal__resumo" }, ocultarPii(sinal.resumo))),
  );
}
/** Lista de notas do Card. `null` quando não há nota a mostrar (inclui só `log_de_jornada`). */
export function notasDeSinais(sinais) {
  const notas = (Array.isArray(sinais) ? sinais : []).map(notaDeSinal).filter(Boolean);
  return notas.length === 0 ? null : el("ul", { class: "sinais", "aria-label": SINAIS.lista, "data-sinais": true }, notas);
}

// ---- Cliente excluído da Reativação (Req 24.2, 24.4) ----
/**
 * Motivo de exclusão e origem de um cliente excluído (item da fila com `status=excluido`).
 * `origem` é o `origem_exclusao` do contrato. Para `atendimento_recentemente_aberto` a origem é sempre
 * "Reviews + Alertas", mesmo que a API venha sem ela.
 */
export function motivoDeExclusao({ clientePseudo, motivo, origem = null } = {}) {
  if (!clientePseudo) throw new TypeError("motivoDeExclusao: informe `clientePseudo`.");
  const origemEfetiva = motivo === "atendimento_recentemente_aberto" ? "reviews_alertas" : origem;
  const nomeOrigem = origemEfetiva ? (nomeDoAgenteDeOrigem(origemEfetiva) ?? String(origemEfetiva)) : null;
  return el(
    "div",
    { class: "exclusao", "data-cliente": clienteCurto(clientePseudo), "data-motivo": motivo ?? undefined },
    el("strong", { class: "exclusao__cliente" }, SINAIS.cliente(clienteCurto(clientePseudo))),
    el("span", { class: "exclusao__motivo" }, `${SINAIS.exclusao.motivo}: `, traduzir(SINAIS.exclusao.motivos, motivo)),
    nomeOrigem && el("span", { class: "exclusao__origem" }, `${SINAIS.exclusao.origem}: `, nomeOrigem),
  );
}

// ---- Grupo de controle (Req 24.7) ----
/** Quantidade de clientes no grupo de comparação. Recebe só o número: não há como listar clientes. */
export function grupoDeControle(quantidade) {
  if (!Number.isInteger(quantidade) || quantidade < 0) throw new RangeError("grupoDeControle: a quantidade deve ser inteiro a partir de 0.");
  return el(
    "p",
    { class: ["grupo-controle", "texto-apoio"], "data-controle": quantidade, "aria-label": SINAIS.controle.rotulo },
    el("strong", { class: "grupo-controle__quantidade" }, SINAIS.controle.quantidade(quantidade)),
    el("span", { class: "grupo-controle__aviso" }, ` ${SINAIS.controle.aviso}`),
  );
}

// ---- log_de_jornada no Log/Auditoria (Req 24.6) ----
/**
 * Entrada de `log_de_jornada` para o Log/Auditoria (nunca para o Card do Amigão).
 * @param {{evento:string, severidade?:string, categoria_canonica?:string, uf_destino?:string, caso_id?:string}} payload
 */
export function entradaDeJornada(payload = {}) {
  const campo = (rotulo, valor) => valor && el("span", { class: "jornada__campo" }, `${rotulo}: `, ocultarPii(valor));
  return el(
    "li",
    { class: "jornada", "data-sinal": "log_de_jornada" },
    el("strong", { class: "jornada__evento" }, traduzir(SINAIS.jornada.evento, payload.evento)),
    campo(SINAIS.jornada.categoria, payload.categoria_canonica?.replaceAll("_", " ")),
    campo(SINAIS.jornada.destino, payload.uf_destino),
    campo(SINAIS.jornada.caso, payload.caso_id),
  );
}

// ---- Aba "Análise humana" (Req 24.5) ----
const idSeguro = (texto) => String(texto).replace(/[^A-Za-z0-9_-]/g, "-");
const textoDoNumero = (n) => (typeof n === "number" ? formatarNumero(n, casasRecebidas(n)) : String(n));

function botaoDeDecisao(decisao) {
  const b = botao({ rotulo: SINAIS.analise.decisoes[decisao], rotuloAcessivel: SINAIS.analise.decisoes_acessiveis[decisao], variante: "secundario" });
  return { ...b, attrs: { ...b.attrs, "data-decisao": decisao } };
}

function itemDaFila(item) {
  const s = item.sinal ?? {};
  const origem = nomeDoAgenteDeOrigem(s.origem) ?? String(s.origem ?? "");
  const decidido = item.status === "decidido";
  const idEstado = `analise-estado-${idSeguro(item.id)}`;
  return el(
    "li",
    { class: "analise__item", "data-item": item.id, "data-status": item.status },
    el(
      "p",
      { class: "analise__resumo" },
      el("strong", { class: "analise__valor" }, ocultarPii(s.valor)),
      ` · ${SINAIS.analise.dimensao}: ${traduzir(SINAIS.analise.dimensoes, s.dimensao)}`,
      ` · ${SINAIS.analise.origem}: ${origem}`,
    ),
    el("p", { class: ["analise__metricas", "texto-apoio"] }, `${SINAIS.analise.ocorrencias(s.contagem, s.janela_dias)} · ${SINAIS.analise.limiar}: ${textoDoNumero(s.limiar)}`),
    decidido
      ? el("p", { class: "analise__decidido" }, SINAIS.analise.decidido(traduzir(SINAIS.analise.decisoes, item.decisao)))
      : el("div", { class: "analise__decisoes", role: "group", "aria-label": SINAIS.analise.grupo_decisao }, DECISOES_ANALISE.map(botaoDeDecisao)),
    el("p", { class: "analise__estado", id: idEstado, role: "status", "aria-live": "polite" }),
  );
}

/** Painel da Fila_Analise_Humana. `itens` é `GET /v1/analise-humana`.itens, na ordem recebida. */
export function painelAnaliseHumana({ itens = [], id = "analise-humana" } = {}) {
  return el(
    "section",
    { class: "analise", id, "data-analise": true, "aria-labelledby": `${id}-titulo` },
    el("h2", { class: "analise__titulo", id: `${id}-titulo` }, SINAIS.analise.titulo),
    itens.length === 0 ? el("p", { class: "analise__vazio" }, SINAIS.analise.vazio) : el("ul", { class: "analise__lista" }, itens.map(itemDaFila)),
  );
}

/**
 * Seções do Log/Auditoria. Administrador: abas "Registro" e "Análise humana". Seller: só o painel do registro,
 * sem aba e sem a fila (Req 24.5).
 * @param {object} o
 * @param {boolean} o.administrador papel vindo de `GET /v1/sessao`
 * @param {object} o.painelRegistro nó do painel que a tela já monta (o componente não o altera)
 * @param {Array} [o.itens] fila de análise humana
 */
export function abasDoLog({ administrador = false, painelRegistro, itens = [], id = "log" } = {}) {
  if (!painelRegistro) throw new TypeError("abasDoLog: informe `painelRegistro`.");
  if (administrador !== true) return painelRegistro;
  const aba = (chave, rotulo, selecionada) =>
    el("button", { class: "abas__aba", type: "button", role: "tab", id: `${id}-aba-${chave}`, "aria-selected": String(selecionada), "aria-controls": `${id}-painel-${chave}`, tabindex: selecionada ? "0" : "-1", "data-aba": chave }, rotulo);
  const painel = (chave, conteudo, visivel) => el("div", { class: "abas__painel", role: "tabpanel", id: `${id}-painel-${chave}`, "aria-labelledby": `${id}-aba-${chave}`, hidden: !visivel, tabindex: "0" }, conteudo);
  return el(
    "div",
    { class: "abas", "data-abas": true },
    el("div", { class: "abas__lista", role: "tablist", "aria-label": SINAIS.analise.abas }, aba("registro", SINAIS.analise.registro, true), aba("analise", SINAIS.analise.aba, false)),
    painel("registro", painelRegistro, true),
    painel("analise", painelAnaliseHumana({ itens, id: `${id}-analise` }), false),
  );
}

/** Ativa a aba `alvo` dentro de `raiz`. Devolve a aba ativada. */
export function ativarAba(raiz, alvo) {
  const abas = [...raiz.querySelectorAll('[role="tab"]')];
  for (const a of abas) {
    const ativa = a === alvo;
    a.setAttribute("aria-selected", String(ativa));
    a.setAttribute("tabindex", ativa ? "0" : "-1");
    const painel = raiz.querySelector(`#${a.getAttribute("aria-controls")}`);
    if (painel) {
      if (ativa) painel.removeAttribute("hidden");
      else painel.setAttribute("hidden", "");
    }
  }
  return alvo;
}

/** Próxima aba para uma tecla de navegação, ou `null` se a tecla não navega. Função pura. */
export function abaPorTecla(tecla, indiceAtual, total) {
  if (total <= 0) return null;
  if (tecla === "ArrowRight") return (indiceAtual + 1) % total;
  if (tecla === "ArrowLeft") return (indiceAtual - 1 + total) % total;
  if (tecla === "Home") return 0;
  if (tecla === "End") return total - 1;
  return null;
}

/** Liga clique e teclado das abas dentro de `raiz`. Devolve a função que desliga. */
export function ligarAbas(raiz) {
  const aoClicar = (ev) => {
    const aba = ev.target?.closest?.('[role="tab"]');
    if (aba && raiz.contains(aba)) ativarAba(raiz, aba);
  };
  const aoTeclar = (ev) => {
    const aba = ev.target?.closest?.('[role="tab"]');
    if (!aba || !raiz.contains(aba)) return;
    const abas = [...raiz.querySelectorAll('[role="tab"]')];
    const proxima = abaPorTecla(ev.key, abas.indexOf(aba), abas.length);
    if (proxima === null) return;
    ev.preventDefault?.();
    ativarAba(raiz, abas[proxima]);
    abas[proxima].focus?.();
  };
  raiz.addEventListener("click", aoClicar);
  raiz.addEventListener("keydown", aoTeclar);
  return () => {
    raiz.removeEventListener("click", aoClicar);
    raiz.removeEventListener("keydown", aoTeclar);
  };
}

/**
 * Registra uma decisão pela API e devolve o texto a anunciar. Não repete a decisão de um item já decidido.
 * @param {{id:string, status?:string}} item
 * @param {(id:string, decisao:string)=>Promise<object>} aoDecidir `api.decidirAnaliseHumana`
 * @returns {Promise<{ok:boolean, texto:string, item?:object}>}
 */
export async function registrarDecisao(item, decisao, aoDecidir) {
  if (!DECISOES_ANALISE.includes(decisao)) throw new RangeError(`registrarDecisao: decisão "${decisao}" inválida.`);
  if (item?.status === "decidido") return { ok: false, texto: SINAIS.analise.decidido(traduzir(SINAIS.analise.decisoes, item.decisao)) };
  try {
    const atualizado = await aoDecidir(item.id, decisao);
    return { ok: true, texto: SINAIS.analise.decidido(SINAIS.analise.decisoes[decisao]), item: atualizado };
  } catch {
    return { ok: false, texto: SINAIS.analise.erro };
  }
}

/**
 * Liga os botões de decisão dentro de `raiz` por delegação. Durante o envio os botões do item ficam
 * desabilitados (sem decisão duplicada). No sucesso, o grupo de botões sai e o resultado é anunciado em `role="status"`.
 * No erro, o aviso aparece na mesma região, os botões voltam e o foco retorna ao botão acionado.
 * No sucesso, o foco vai para a região de status do item (	abindex="-1"), porque o grupo de botões sai do DOM
 * e o foco do teclado não pode se perder (FE Req 24.5). Devolve a função que desliga.
 */
export function ligarAnaliseHumana(raiz, { aoDecidir } = {}) {
  if (typeof aoDecidir !== "function") throw new TypeError("ligarAnaliseHumana: informe `aoDecidir`.");
  const aoClicar = async (ev) => {
    const b = ev.target?.closest?.("[data-decisao]");
    if (!b || !raiz.contains(b)) return;
    const itemEl = b.closest("[data-item]");
    if (!itemEl || itemEl.getAttribute("data-ocupado") === "true") return;
    const botoes = [...itemEl.querySelectorAll("[data-decisao]")];
    const estado = itemEl.querySelector(".analise__estado");
    itemEl.setAttribute("data-ocupado", "true");
    for (const x of botoes) x.setAttribute("disabled", "");
    const r = await registrarDecisao({ id: itemEl.getAttribute("data-item") }, b.getAttribute("data-decisao"), aoDecidir);
    itemEl.removeAttribute("data-ocupado");
    if (estado) estado.textContent = r.texto;
    if (r.ok) {
      itemEl.setAttribute("data-status", "decidido");
      const grupo = itemEl.querySelector(".analise__decisoes");
      grupo?.parentNode?.removeChild(grupo);
      if (estado) {
        estado.setAttribute("tabindex", "-1");
        estado.focus?.();
      }
    } else {
      for (const x of botoes) x.removeAttribute("disabled");
      b.focus?.();
    }
  };
  raiz.addEventListener("click", aoClicar);
  return () => raiz.removeEventListener("click", aoClicar);
}

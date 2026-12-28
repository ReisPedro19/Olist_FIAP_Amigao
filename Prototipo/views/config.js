/**
 * Tela "Configurações" (Console_Admin, tarefa principal 22.2; Req 44.1 a 44.8, 29.10, 29.12, 32.7, 34.9, 34.10, 36.4).
 *
 * Só para o Administrador: `app.js` esconde a rota de quem não é, e esta tela também não chama a API
 * administrativa sem o papel (Req 44.9, 37.10). Consome as rotas `/v1/admin/...` do contrato 1.13.0 pela
 * fachada `api.js` (hoje a simulada; a troca para a real é a tarefa 23.3).
 *
 * O que a tela faz:
 *  - Ambiente: Modelo de IA em uso, Modo_Simulado com o botão de alternar e o 422 `sem_perfil_real_ativo` junto ao botão;
 *  - aviso de 80% do Orcamento_LLM recebido da API (Req 34.9);
 *  - tabela dos agentes (situação, modelo de IA efetivo e versão) e a escolha do item: Global ou um agente;
 *  - edição da configuração do item e dos Subagentes_IA dele: agente ligado, modelo de IA, modelos de reserva,
 *    temperatura, tokens e limites. O corpo do `PUT` é o conteúdo recebido com os campos do formulário trocados.
 *    Campo vazio herda do nível acima (Req 29.3). O 422 mostra cada campo e motivo junto ao campo (Req 44.8);
 *  - configuração efetiva com a origem de cada valor, como a API manda (Req 29.12);
 *  - histórico de versões com data, responsável e diferenças, e rollback com confirmação (Req 44.6, 44.7);
 *  - Perfis_LLM: listar, cadastrar, editar, ativar, desativar e testar a conexão (Req 44.3). Do segredo, só o
 *    nome (`segredo_ref`) e a presença (Req 32.7). Nenhum campo recebe valor de chave;
 *  - uso de IA por agente e modelo: tokens, custo estimado, uso da reserva e latência média (Req 34.10).
 *
 * O Painel não calcula regra de negócio: só formata (lib/formatacao.js, Intl pt-BR). A taxa de uso da reserva
 * chega em [0, 1] e vira percentual na exibição. Texto da API entra como nó de texto (lib/elemento.js).
 */
import { botao } from "../components/botao.js";
import { lerCampoNumerico, limparErroDoCampo, mostrarErros } from "../components/formulario.js";
import { confirmar } from "../components/modal.js";
import { selo, seloModoSimulado } from "../components/selo.js";
import { tabela } from "../components/tabela.js";
import { AGENTES, AGENTE_POR_ID_TECNICO, CONFIRMACOES, ERROS, mensagemDeErro } from "../i18n/pt-BR.js";
import { el, montar } from "../lib/elemento.js";
import { formatarData, formatarMoeda, formatarPercentual, SEM_VALOR } from "../lib/formatacao.js";
import { cascaDaTela } from "./_casca.js";
import { estadoCarregando, estadoVazio, iniciarTela, notificacoesDe } from "./_comum.js";
import { TEXTOS } from "./_textos.js";

export const id = "config";
export const PAPEL_ADMIN = "administrador";
export const ID_GLOBAL = "global";
/** Itens da configuração que o Console edita (ADM-P14): a Global e os quatro agentes. */
export const ITENS_CONFIG = Object.freeze([ID_GLOBAL, "amigao", "reviews_alertas", "mercado", "reativacao"]);
const AGENTES_TECNICOS = ITENS_CONFIG.slice(1);
export const ITEM_INICIAL = "amigao";
/** Provedores aceitos (`ProvedorLlm`, Req 31.7), na ordem do contrato. */
/**
 * Valor da opção "usar o do nível acima". Não é um id de perfil válido (o id começa por letra minúscula) e não é
 * vazio, porque `lib/elemento.js` omite atributo vazio e a opção passaria a valer o próprio texto.
 */
export const HERDAR = "(herdar)";
export const PROVEDORES = Object.freeze(["openai", "anthropic", "gemini", "azure_openai", "bedrock", "ollama", "openai_compativel", "simulado"]);

const t = TEXTOS.config;
const NUMERO = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 20 });

// ---- Funções puras (testadas em tests/frontend/config.test.js) ----

/** Nome de exibição do item: "Global" ou o nome fixo do agente (FE Req 22.1). */
export const nomeDoItem = (item) => (item === ID_GLOBAL ? t.item.global : (AGENTES[AGENTE_POR_ID_TECNICO[item]]?.nome ?? String(item)));

/** Texto de um valor de configuração. Nunca devolve "undefined", "NaN" ou "[object Object]" (Property F13). */
export function textoDoValor(valor) {
  if (valor === null || valor === undefined) return SEM_VALOR;
  if (typeof valor === "boolean") return valor ? t.sim : t.nao;
  if (typeof valor === "number") return Number.isFinite(valor) ? NUMERO.format(valor) : SEM_VALOR;
  if (typeof valor === "string") return valor;
  if (Array.isArray(valor)) return valor.length ? valor.map(textoDoValor).join(", ") : t.lista_vazia;
  if (typeof valor === "object") {
    const pares = Object.entries(valor);
    return pares.length ? pares.map(([k, v]) => `${k}: ${textoDoValor(v)}`).join("; ") : t.lista_vazia;
  }
  return SEM_VALOR;
}
/** "2018-10-15T12:00:00+00:00" -> "15/10/2018 12:00", sem `Date` (o horário é o da API). */
export const quando = (ts) => `${formatarData(ts)} ${String(ts ?? "").slice(11, 16)}`.trim();
/** Taxa em [0, 1] (`Taxa` do contrato) em percentual; sem base vira "sem base". */
export const textoDaTaxa = (taxa) => (taxa?.valor === null || taxa?.valor === undefined ? t.uso.sem_base : formatarPercentual(taxa.valor * 100));
/** Mensagem de um motivo do 422. Motivo novo usa a mensagem geral de configuração inválida. */
export const mensagemDoMotivo = (motivo) => t.motivos[motivo] ?? ERROS.CONFIG_INVALIDA;
/** Texto do motivo do teste de conexão. Motivo novo aparece como veio (termo técnico permitido no console). */
export const textoDoMotivoDoTeste = (motivo) => t.motivos_teste[motivo] ?? String(motivo ?? t.motivos_teste.falha_desconhecida);
/**
 * Nome do controle do formulário para o campo do 422. O 422 do perfil traz o caminho do arquivo, `perfis[i].campo`
 * (ADM-P10), e o da cadeia traz o índice, `llm.fallback[0]`. Os dois viram o `name` do controle.
 */
export const nomeDoControle = (campo) => String(campo ?? "").replace(/^perfis\[\d+\]\./, "").replace(/\[\d+\]$/, "");
/**
 * Separa os detalhes do 422 em erros de controle existente (`{campo: name, mensagem}`) e erros gerais, que a tela
 * lista no topo do formulário com o caminho técnico. Nenhum detalhe some (Req 44.8).
 */
export function separarErros(detalhes, nomes) {
  const doCampo = [];
  const gerais = [];
  for (const d of detalhes ?? []) {
    const nome = nomeDoControle(d.campo);
    const mensagem = mensagemDoMotivo(d.motivo);
    if (nomes.includes(nome) && !doCampo.some((e) => e.campo === nome)) doCampo.push({ campo: nome, mensagem });
    else gerais.push({ campo: String(d.campo ?? ""), mensagem });
  }
  return { doCampo, gerais };
}

const ler = (doc, caminho) => caminho.split(".").reduce((o, k) => (o !== null && typeof o === "object" ? o[k] : undefined), doc);
const valorDe = (efetiva, caminho) => efetiva?.campos?.find((c) => c.caminho === caminho);
function definir(doc, caminho, valor) {
  const partes = caminho.split(".");
  let o = doc;
  for (const k of partes.slice(0, -1)) {
    if (o[k] === null || typeof o[k] !== "object" || Array.isArray(o[k])) o[k] = {};
    o = o[k];
  }
  o[partes.at(-1)] = valor;
}
/** Tira o campo e os blocos que ficaram vazios por causa disso (o bloco do subagente fica, porque guarda o `tipo`). */
function remover(doc, caminho) {
  const partes = caminho.split(".");
  const pilha = [doc];
  for (const k of partes.slice(0, -1)) {
    const o = pilha.at(-1)?.[k];
    if (o === null || typeof o !== "object") return;
    pilha.push(o);
  }
  delete pilha.at(-1)[partes.at(-1)];
  for (let i = pilha.length - 1; i > 0; i--) {
    const ehBlocoDoSubagente = partes[0] === "subagentes" && i === 2;
    if (ehBlocoDoSubagente || Object.keys(pilha[i]).length > 0) break;
    delete pilha[i - 1][partes[i - 1]];
  }
}
const iguais = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/**
 * Campos do formulário de edição de `item`. Cada descritor traz o caminho na Configuracao_Agente, o tipo do
 * controle, o valor próprio do nível (do conteúdo recebido) e o valor herdado (da configuração efetiva do nível
 * acima, recebida da API). Subagente_IA ganha perfil e reserva próprios (Req 44.2).
 */
export function camposDaEdicao({ item, conteudo, efetivaGlobal, efetivaAgente }) {
  const herdado = (efetiva, caminho, nivel) => {
    const c = valorDe(efetiva, caminho);
    return c ? { valor: c.valor, nivel: nivel ?? (c.origem === "global" ? "global" : "agente") } : null;
  };
  const doNivel = (prefixo, base, efetivaAcima, nivelAcima, etapa = null) => [
    { caminho: `${prefixo}llm.perfil`, rotulo: etapa ? t.campos.perfil_da_etapa(etapa) : t.campos.perfil, tipo: "perfil", proprio: ler(base, "llm.perfil"), herdado: efetivaAcima ? herdado(efetivaAcima, "llm.perfil", nivelAcima) : null },
    { caminho: `${prefixo}llm.fallback`, rotulo: etapa ? t.campos.fallback_da_etapa(etapa) : t.campos.fallback, tipo: "lista", proprio: ler(base, "llm.fallback"), herdado: efetivaAcima ? herdado(efetivaAcima, "llm.fallback", nivelAcima) : null },
  ];
  const numericos = (efetivaAcima) =>
    [
      ["llm.temperatura", t.campos.temperatura],
      ["llm.max_tokens", t.campos.max_tokens],
      ["limites.amostra_minima", t.campos.amostra_minima],
      ["limites.max_frases", t.campos.max_frases],
    ].map(([caminho, rotulo]) => ({ caminho, rotulo, tipo: "numero", proprio: ler(conteudo, caminho), herdado: efetivaAcima ? herdado(efetivaAcima, caminho, "global") : null }));
  if (item === ID_GLOBAL) {
    return [{ caminho: "ia_habilitada", rotulo: t.campos.ia_habilitada, tipo: "booleano", proprio: conteudo.ia_habilitada, herdado: { valor: true, nivel: "global" } }, ...doNivel("", conteudo, null), ...numericos(null)];
  }
  const campos = [
    { caminho: "habilitado", rotulo: t.campos.habilitado, tipo: "booleano", proprio: conteudo.habilitado, herdado: herdado(efetivaGlobal, "habilitado", "global") ?? { valor: true, nivel: "global" } },
    ...doNivel("", conteudo, efetivaGlobal, "global"),
    ...numericos(efetivaGlobal),
  ];
  for (const [nome, sub] of Object.entries(conteudo.subagentes ?? {})) {
    if (sub?.tipo !== "subagente_ia") continue;
    campos.push(...doNivel(`subagentes.${nome}.`, sub, efetivaAgente, null, nome).map((c) => ({ ...c, subagente: nome })));
  }
  return campos;
}
/** Valor inicial de cada campo, no formato que o formulário lê (`valoresDoFormulario`). */
export function valoresIniciais(campos) {
  return Object.fromEntries(
    campos.map((c) => {
      if (c.tipo === "booleano") return [c.caminho, (c.proprio ?? c.herdado?.valor) !== false];
      if (c.tipo === "perfil") return [c.caminho, typeof c.proprio === "string" ? c.proprio : c.herdado ? HERDAR : ""];
      if (c.tipo === "lista") return [c.caminho, Array.isArray(c.proprio) ? [...c.proprio] : Array.isArray(c.herdado?.valor) ? [...c.herdado.valor] : []];
      return [c.caminho, typeof c.proprio === "number" ? NUMERO.format(c.proprio) : ""];
    }),
  );
}
/**
 * Corpo do `PUT .../config`: o conteúdo recebido com os campos do formulário trocados. Campo vazio sai do nível e
 * herda (Req 29.3). Valor igual ao herdado em campo que o nível não tinha continua ausente, então o formulário
 * sem mudança devolve o mesmo conteúdo (o servidor não cria versão, ADM-P15). Número que não se lê vira erro local.
 */
export function montarConteudo(conteudo, campos, valores) {
  const novo = structuredClone(conteudo);
  const erros = [];
  for (const c of campos) {
    const v = valores[c.caminho];
    const tinha = c.proprio !== undefined;
    if (c.tipo === "booleano") {
      if (tinha || v !== (c.herdado?.valor !== false)) definir(novo, c.caminho, v === true);
    } else if (c.tipo === "perfil") {
      if (v && v !== HERDAR) definir(novo, c.caminho, v);
      else remover(novo, c.caminho);
    } else if (c.tipo === "lista") {
      if (tinha || !iguais(v, c.herdado?.valor ?? [])) definir(novo, c.caminho, [...v]);
    } else {
      // Texto igual ao exibido no início: o valor próprio fica como veio, sem perder casas na formatação.
      if (tinha && typeof c.proprio === "number" && v === NUMERO.format(c.proprio)) continue;
      const r = lerCampoNumerico(v);
      if (r.erro) erros.push({ campo: c.caminho, motivo: r.erro });
      else if (r.valor === null) remover(novo, c.caminho);
      else if (!(tinha && r.valor === c.proprio)) definir(novo, c.caminho, r.valor);
    }
  }
  return { conteudo: novo, erros };
}
/**
 * `parametros` para o corpo: o `PerfilLlm` devolve `{}` quando o perfil não tem o bloco. Mandar `{}` de volta mudaria o
 * conteúdo gravado (versão nova sem mudança real), então objeto vazio vai como nulo, que o servidor trata como ausente (ADM-P9).
 */
const parametrosDoCorpo = (p) => (p && typeof p === "object" && Object.keys(p).length > 0 ? p : null);
/** Corpo `PerfilLlmEntrada` a partir dos valores do formulário. Mantém `parametros` e `ativo` do perfil editado (ADM-P8). */
export function entradaDoPerfil(valores, existente = null) {
  const textoOuNulo = (v) => (typeof v === "string" && v.trim() !== "" ? v.trim() : null);
  return {
    id: existente?.id ?? String(valores.id ?? "").trim(),
    provedor: String(valores.provedor ?? ""),
    modelo: textoOuNulo(valores.modelo),
    endpoint: textoOuNulo(valores.endpoint),
    segredo_ref: textoOuNulo(valores.segredo_ref),
    local: valores.local === true,
    regiao_processamento: textoOuNulo(valores.regiao_processamento),
    parametros: parametrosDoCorpo(existente?.parametros),
    ativo: existente?.ativo === true,
  };
}
/** Corpo para ativar ou desativar um perfil listado: o perfil inteiro, como o contrato pede (ADM-P8). */
export const entradaParaAtivar = (perfil, ativo) => ({
  id: perfil.id,
  provedor: perfil.provedor,
  modelo: perfil.modelo,
  endpoint: perfil.endpoint,
  segredo_ref: perfil.segredo_ref,
  local: perfil.local,
  regiao_processamento: perfil.regiao_processamento,
  parametros: parametrosDoCorpo(perfil.parametros),
  ativo,
});

// ---- Nós ----

const idDoCampo = (caminho) => `cfg-${caminho.replace(/[^a-z0-9_-]/gi, "-")}`;
const idDoPerfil = (perfilId, sufixo) => `perfil-${perfilId}-${sufixo}`;

function caixaDeMarcar({ id, nome, rotulo, marcado, dica, valor }) {
  return el(
    "div",
    { class: "campo campo--marcar" },
    el(
      "label",
      { class: "campo__marcar", for: id },
      el("input", { type: "checkbox", id, name: nome, value: valor, checked: marcado, "aria-describedby": dica ? `${id}-dica` : undefined }),
      el("span", {}, rotulo),
    ),
    dica && el("p", { class: "campo__dica", id: `${id}-dica` }, dica),
  );
}
function selecaoNativa({ id, nome, rotulo, opcoes, valor, dica }) {
  return el(
    "div",
    { class: "campo", "data-campo": id },
    el("label", { class: "campo__rotulo", for: id }, rotulo),
    el("div", { class: "campo__linha" }, el("select", { class: "campo__controle", id, name: nome, "aria-describedby": dica ? `${id}-dica` : undefined }, opcoes.map((o) => el("option", { value: o.valor, selected: o.valor === valor }, o.rotulo)))),
    dica && el("p", { class: "campo__dica", id: `${id}-dica` }, dica),
  );
}
function campoDeTexto({ id, nome, rotulo, valor, dica, obrigatorio = false, somenteLeitura = false, numerico = false }) {
  return el(
    "div",
    { class: "campo", "data-campo": id },
    el("label", { class: "campo__rotulo", for: id }, rotulo),
    el(
      "div",
      { class: "campo__linha" },
      el("input", {
        class: "campo__controle",
        id,
        name: nome,
        type: "text",
        inputmode: numerico ? "decimal" : undefined,
        value: valor === "" || valor === null || valor === undefined ? undefined : valor,
        autocomplete: "off",
        spellcheck: "false",
        readonly: somenteLeitura,
        "aria-required": obrigatorio ? "true" : undefined,
        "aria-describedby": dica ? `${id}-dica` : undefined,
      }),
    ),
    dica && el("p", { class: "campo__dica", id: `${id}-dica` }, dica),
  );
}
const textoHerdado = (h) => (h ? t.herda(textoDoValor(h.valor), t.nivel[h.nivel] ?? h.nivel) : undefined);

/** Controles de um descritor de `camposDaEdicao`. */
function controleDoCampo(c, valor, perfis) {
  const id = idDoCampo(c.caminho);
  if (c.tipo === "booleano") return caixaDeMarcar({ id, nome: c.caminho, rotulo: c.rotulo, marcado: valor });
  if (c.tipo === "perfil") {
    const opcoes = perfis.map((p) => ({ valor: p.id, rotulo: p.id }));
    if (c.herdado) opcoes.unshift({ valor: HERDAR, rotulo: t.herdar_opcao(textoDoValor(c.herdado.valor), t.nivel[c.herdado.nivel] ?? c.herdado.nivel) });
    return selecaoNativa({ id, nome: c.caminho, rotulo: c.rotulo, opcoes, valor });
  }
  if (c.tipo === "lista") {
    const dica = c.herdado && c.proprio === undefined ? `${t.campos.fallback_dica} ${textoHerdado(c.herdado)}` : t.campos.fallback_dica;
    return el(
      "fieldset",
      { class: "campo campo--grupo", "data-campo": id, id, "aria-describedby": `${id}-dica` },
      el("legend", { class: "campo__rotulo" }, c.rotulo),
      el("p", { class: "campo__dica", id: `${id}-dica` }, dica),
      perfis.map((p) => caixaDeMarcar({ id: `${id}-${p.id}`, nome: c.caminho, valor: p.id, rotulo: p.id, marcado: valor.includes(p.id) })),
    );
  }
  return campoDeTexto({ id, nome: c.caminho, rotulo: c.rotulo, valor, dica: textoHerdado(c.herdado), numerico: true });
}

/** Formulário de edição da configuração do item (Req 44.1, 44.2, 44.4). */
export function formularioDaConfig({ item, campos, valores, perfis }) {
  const doItem = campos.filter((c) => !c.subagente);
  const subs = [...new Set(campos.filter((c) => c.subagente).map((c) => c.subagente))];
  return el(
    "form",
    { class: "tela__formulario", id: "form-config", "data-item": item, novalidate: true, "aria-labelledby": "secao-edicao" },
    el("h3", { id: "secao-edicao" }, t.secoes.edicao),
    doItem.map((c) => controleDoCampo(c, valores[c.caminho], perfis)),
    subs.map((nome) =>
      el(
        "fieldset",
        { class: "tela__subagente", "data-subagente": nome },
        el("legend", {}, t.campos.subagente(nome)),
        campos.filter((c) => c.subagente === nome).map((c) => controleDoCampo(c, valores[c.caminho], perfis)),
      ),
    ),
    el("div", { class: "tela__barra" }, botao({ rotulo: t.salvar, tipo: "submit", id: "config-salvar" })),
  );
}

/** Tabela da configuração efetiva com a origem de cada valor, na ordem recebida (Req 29.12). */
export function tabelaEfetiva({ idTabela, legenda, efetiva }) {
  const col = t.colunas_efetiva;
  return tabela({
    id: idTabela,
    legenda,
    colunas: [
      { id: "campo", rotulo: col.campo },
      { id: "valor", rotulo: col.valor },
      { id: "origem", rotulo: col.origem },
    ],
    linhas: efetiva.campos.map((c) => ({ id: c.caminho, celulas: { campo: c.caminho, valor: textoDoValor(c.valor), origem: t.origem[c.origem] ?? String(c.origem) } })),
  });
}

/** Histórico de versões com data, responsável, impressão e diferenças; rollback nas que não são a ativa (Req 44.6, 44.7). */
export function historicoDeVersoes({ versoes, versaoAtiva }) {
  if (versoes.length === 0) return estadoVazio(t.versao.vazio);
  const col = t.versao.colunas;
  return el(
    "ol",
    { class: "versoes", "aria-labelledby": "secao-versoes" },
    versoes.map((v) =>
      el(
        "li",
        { class: "versao", "data-versao": v.versao },
        el("h4", { class: "versao__titulo" }, t.versao.titulo(v.versao), v.versao === versaoAtiva ? [" ", selo({ cor: "sucesso", icone: "check", texto: t.versao.ativa })] : null),
        el("p", { class: "texto-apoio" }, t.versao.meta(quando(v.ts), v.responsavel), " · ", t.versao.impressao(v.hash)),
        v.diff.length === 0
          ? el("p", { class: "texto-apoio" }, t.versao.sem_diff)
          : tabela({
              id: `diff-${v.versao}`,
              legenda: t.versao.legenda(v.versao),
              colunas: [
                { id: "campo", rotulo: col.campo },
                { id: "anterior", rotulo: col.anterior },
                { id: "novo", rotulo: col.novo },
              ],
              linhas: v.diff.map((d) => ({ id: d.caminho, celulas: { campo: d.caminho, anterior: textoDoValor(d.anterior), novo: textoDoValor(d.novo) } })),
            }),
        v.versao === versaoAtiva ? null : el("div", { class: "tela__barra" }, botao({ rotulo: t.versao.restaurar(v.versao), variante: "secundario", id: `reverter-${v.versao}` })),
      ),
    ),
  );
}

/** Situação de um perfil: ativo ou inativo, disponibilidade e último teste. */
function textoDoTeste(teste) {
  if (!teste) return t.perfis.sem_teste;
  return teste.ok ? t.perfis.teste_ok(quando(teste.ts), teste.latencia_ms === null ? SEM_VALOR : t.perfis.latencia(teste.latencia_ms)) : t.perfis.teste_falhou(quando(teste.ts), textoDoMotivoDoTeste(teste.motivo));
}
/**
 * Tabela dos Perfis_LLM (Req 44.3, 32.7, 47.8). Do segredo, só `segredo_ref` e `segredo_presente`: a tela lê
 * campos nomeados, então nenhum outro campo do objeto recebido aparece (Property 44, lado do Painel).
 */
export function tabelaDePerfis({ perfis }) {
  const p = t.perfis;
  const col = p.colunas;
  return tabela({
    id: "tabela-perfis",
    legenda: p.legenda,
    colunas: [
      { id: "id", rotulo: col.id },
      { id: "provedor", rotulo: col.provedor },
      { id: "modelo", rotulo: col.modelo },
      { id: "regiao", rotulo: col.regiao },
      { id: "segredo", rotulo: col.segredo },
      { id: "situacao", rotulo: col.situacao },
      { id: "teste", rotulo: col.teste },
      { id: "acoes", rotulo: col.acoes },
    ],
    linhas: perfis.map((x) => ({
      id: x.id,
      celulas: {
        id: x.id,
        provedor: p.provedores[x.provedor] ?? String(x.provedor),
        modelo: x.modelo ?? SEM_VALOR,
        regiao: el(
          "span",
          { class: "tela__celula" },
          x.local ? p.local : (x.regiao_processamento ?? SEM_VALOR),
          x.transferencia_internacional ? selo({ cor: "atencao", icone: "triangle-alert", texto: p.transferencia }) : null,
        ),
        segredo:
          x.segredo_ref === null
            ? p.sem_segredo
            : el("span", { class: "tela__celula" }, el("code", {}, x.segredo_ref), x.segredo_presente ? selo({ cor: "sucesso", icone: "check", texto: p.presente }) : selo({ cor: "erro", icone: "circle-x", texto: p.ausente })),
        situacao: el(
          "span",
          { class: "tela__celula" },
          x.ativo ? selo({ cor: "sucesso", icone: "check", texto: p.ativo }) : selo({ cor: "info", icone: "info", texto: p.inativo }),
          x.disponibilidade === "indisponivel" ? selo({ cor: "erro", icone: "circle-x", texto: p.indisponivel }) : null,
        ),
        teste: textoDoTeste(x.ultimo_teste),
        acoes: el(
          "span",
          { class: "tela__acoes-linha" },
          botao({ rotulo: p.testar, rotuloAcessivel: p.testar_acessivel(x.id), variante: "secundario", id: idDoPerfil(x.id, "testar") }),
          x.ativo
            ? botao({ rotulo: p.desativar, rotuloAcessivel: p.desativar_acessivel(x.id), variante: "secundario", id: idDoPerfil(x.id, "desativar") })
            : botao({ rotulo: p.ativar, rotuloAcessivel: p.ativar_acessivel(x.id), variante: "secundario", id: idDoPerfil(x.id, "ativar") }),
          botao({ rotulo: p.editar, rotuloAcessivel: p.editar_acessivel(x.id), variante: "terciario", id: idDoPerfil(x.id, "editar") }),
        ),
      },
    })),
  });
}

/** Formulário de cadastro (`existente = null`) ou de edição de um Perfil_LLM. Nenhum campo recebe valor de chave. */
export function formularioDePerfil({ existente = null } = {}) {
  const c = t.perfis.campos;
  const e = existente ?? {};
  return el(
    "form",
    { class: "tela__formulario", id: "form-perfil", novalidate: true, "aria-labelledby": "titulo-form-perfil", "data-perfil": existente?.id },
    el("h3", { id: "titulo-form-perfil", tabindex: "-1" }, existente ? t.perfis.formulario_edicao(existente.id) : t.perfis.formulario_novo),
    campoDeTexto({ id: "perfil-id", nome: "id", rotulo: c.id, valor: e.id, dica: c.id_dica, obrigatorio: true, somenteLeitura: Boolean(existente) }),
    selecaoNativa({ id: "perfil-provedor", nome: "provedor", rotulo: c.provedor, valor: e.provedor ?? "simulado", opcoes: PROVEDORES.map((v) => ({ valor: v, rotulo: t.perfis.provedores[v] })) }),
    campoDeTexto({ id: "perfil-modelo", nome: "modelo", rotulo: c.modelo, valor: e.modelo }),
    campoDeTexto({ id: "perfil-endpoint", nome: "endpoint", rotulo: c.endpoint, valor: e.endpoint }),
    campoDeTexto({ id: "perfil-segredo_ref", nome: "segredo_ref", rotulo: c.segredo_ref, valor: e.segredo_ref, dica: c.segredo_ref_dica }),
    caixaDeMarcar({ id: "perfil-local", nome: "local", rotulo: c.local, marcado: e.local === true }),
    campoDeTexto({ id: "perfil-regiao_processamento", nome: "regiao_processamento", rotulo: c.regiao, valor: e.regiao_processamento, dica: c.regiao_dica }),
    el("div", { class: "tela__barra" }, botao({ rotulo: t.perfis.salvar, tipo: "submit", id: "perfil-salvar" }), botao({ rotulo: t.perfis.cancelar, variante: "secundario", id: "perfil-cancelar" })),
  );
}

/** Uso de IA por agente e por Perfil_LLM recebido de `GET /v1/metricas` (Req 34.10). */
export function tabelaDeUso({ metricas }) {
  const u = t.uso;
  const linhas = metricas.agentes.flatMap((a) =>
    a.llm.map((l) => ({
      id: `${a.agente}-${l.perfil}`,
      celulas: {
        agente: nomeDoItem(a.agente),
        perfil: l.perfil,
        tokens: NUMERO.format(l.tokens),
        custo: formatarMoeda(l.custo_estimado),
        reserva: textoDaTaxa(l.taxa_fallback),
        latencia: l.latencia_media_ms === null ? SEM_VALOR : t.perfis.latencia(NUMERO.format(l.latencia_media_ms)),
      },
    })),
  );
  if (linhas.length === 0) return estadoVazio(u.vazio);
  return tabela({
    id: "tabela-uso",
    legenda: u.legenda,
    colunas: [
      { id: "agente", rotulo: u.colunas.agente },
      { id: "perfil", rotulo: u.colunas.perfil },
      { id: "tokens", rotulo: u.colunas.tokens, numerica: true },
      { id: "custo", rotulo: u.colunas.custo, numerica: true },
      { id: "reserva", rotulo: u.colunas.reserva, numerica: true },
      { id: "latencia", rotulo: u.colunas.latencia, numerica: true },
    ],
    linhas,
  });
}

/** Aviso de 80% do Orcamento_LLM, só quando a API diz `alerta = true` (Req 34.9). */
export function avisoDoOrcamento(orcamento) {
  if (!orcamento?.alerta) return null;
  const periodo = orcamento.periodo === "mensal" ? "mensal" : String(orcamento.periodo);
  const unidade = t.orcamento.unidades[orcamento.unidade] ?? String(orcamento.unidade);
  const fmt = (v) => (orcamento.unidade === "custo" ? formatarMoeda(v) : NUMERO.format(v));
  return el(
    "div",
    { class: "tela__aviso", role: "status", "data-aviso": "orcamento" },
    el("p", {}, t.orcamento.alerta(formatarPercentual(orcamento.consumo_pct), periodo)),
    el("p", { class: "texto-apoio" }, t.orcamento.consumo(fmt(orcamento.consumo), fmt(orcamento.limite), unidade)),
  );
}

/** Seção "Ambiente": Modelo de IA em uso, Modo_Simulado e autenticação (Req 44.5; ID-20). */
function secaoAmbiente({ contexto, erroModo }) {
  const ligado = contexto.modo_simulado === true;
  return el(
    "section",
    { class: "tela__secao", "aria-labelledby": "secao-ambiente" },
    el("h2", { id: "secao-ambiente" }, t.contexto),
    el("dl", { class: "tela__resumo" }, [
      el("dt", {}, t.perfil),
      el("dd", {}, contexto.perfil_ativo ?? SEM_VALOR),
      el("dt", {}, t.modo_simulado),
      el("dd", { "data-modo-simulado": ligado ? "ligado" : "desligado" }, ligado ? [t.ligado, " ", seloModoSimulado()] : t.desligado),
      el("dt", {}, t.autenticacao),
      el("dd", {}, contexto.modo_autenticacao === "simulado" ? t.autenticacao_simulada : String(contexto.modo_autenticacao)),
    ]),
    el("p", { class: "texto-apoio" }, ligado ? t.modo.ligado : t.modo.desligado),
    el(
      "div",
      { class: "tela__barra" },
      botao({ rotulo: ligado ? t.modo.desligar : t.modo.ligar, variante: "secundario", id: "config-modo" }),
    ),
    erroModo ? el("p", { class: "tela__erro", id: "config-modo-erro", role: "alert" }, erroModo) : null,
  );
}

/** Conteúdo da tela a partir dos dados carregados. `sel`: `{item, perfil, erroModo}`. */
export function conteudoConfig(dados, sel = {}) {
  if (dados.negado) return [estadoVazio(t.acesso_negado, "acesso-negado")];
  const { contexto, perfis, orcamento, metricas, configs, efetivas, versoes, item } = dados;
  const col = t.colunas;
  const habilitado = Object.fromEntries(contexto.agentes.map((a) => [a.agente, a.habilitado]));
  const config = configs[item];
  const campos = camposDaEdicao({ item, conteudo: config.conteudo, efetivaGlobal: efetivas[ID_GLOBAL], efetivaAgente: efetivas[item] });
  const subsIa = Object.entries(config.conteudo.subagentes ?? {}).filter(([, s]) => s?.tipo === "subagente_ia").map(([n]) => n);
  const versaoAtiva = config.versao;
  return [
    avisoDoOrcamento(orcamento),
    secaoAmbiente({ contexto, erroModo: sel.erroModo }),
    el(
      "section",
      { class: "tela__secao", "aria-labelledby": "secao-agentes" },
      el("h2", { id: "secao-agentes" }, t.agentes),
      tabela({
        id: "tabela-agentes",
        legenda: t.legenda_agentes,
        colunas: [
          { id: "agente", rotulo: col.agente },
          { id: "situacao", rotulo: col.situacao },
          { id: "modelo", rotulo: col.modelo },
          { id: "versao", rotulo: col.versao, numerica: true },
        ],
        linhas: AGENTES_TECNICOS.map((a) => ({
          id: a,
          celulas: {
            agente: nomeDoItem(a),
            situacao: habilitado[a] !== false ? selo({ cor: "sucesso", icone: "check", texto: t.ligado }) : selo({ cor: "info", icone: "info", texto: t.desligado }),
            modelo: textoDoValor(valorDe(efetivas[a], "llm.perfil")?.valor),
            versao: String(configs[a].versao),
          },
        })),
      }),
      selecaoNativa({ id: "config-item", nome: "item", rotulo: t.item.rotulo, dica: t.item.dica, valor: item, opcoes: ITENS_CONFIG.map((i) => ({ valor: i, rotulo: nomeDoItem(i) })) }),
    ),
    el(
      "section",
      { class: "tela__secao", "aria-labelledby": "secao-detalhe", "data-item": item },
      el("h2", { id: "secao-detalhe" }, t.detalhe(nomeDoItem(item))),
      formularioDaConfig({ item, campos, valores: sel.valores ?? valoresIniciais(campos), perfis }),
      el(
        "div",
        { class: "tela__secao" },
        el("h3", { id: "secao-efetiva" }, t.secoes.efetiva),
        el("p", { class: "texto-apoio" }, t.secoes.efetiva_dica),
        tabelaEfetiva({ idTabela: "tabela-efetiva", legenda: t.secoes.efetiva_de(nomeDoItem(item)), efetiva: efetivas[item] }),
        subsIa
          .filter((n) => efetivas[n])
          .map((n) => el("details", { class: "tela__detalhes", "data-efetiva": n }, el("summary", {}, t.secoes.efetiva_de(n)), tabelaEfetiva({ idTabela: `tabela-efetiva-${n}`, legenda: t.secoes.efetiva_de(n), efetiva: efetivas[n] }))),
      ),
      el("div", { class: "tela__secao" }, el("h3", { id: "secao-versoes", tabindex: "-1" }, t.secoes.versoes), historicoDeVersoes({ versoes: versoes.versoes, versaoAtiva })),
    ),
    el(
      "section",
      { class: "tela__secao", "aria-labelledby": "secao-perfis" },
      el("h2", { id: "secao-perfis", tabindex: "-1" }, t.secoes.perfis),
      el("p", { class: "texto-apoio" }, t.secoes.perfis_dica),
      tabelaDePerfis({ perfis }),
      sel.perfil ? formularioDePerfil({ existente: sel.perfil === "novo" ? null : (perfis.find((p) => p.id === sel.perfil) ?? null) }) : el("div", { class: "tela__barra" }, botao({ rotulo: t.perfis.cadastrar, variante: "secundario", id: "perfil-novo" })),
    ),
    el(
      "section",
      { class: "tela__secao", "aria-labelledby": "secao-uso" },
      el("h2", { id: "secao-uso" }, t.secoes.uso),
      el("p", { class: "texto-apoio" }, t.uso.periodo(metricas.periodo ?? SEM_VALOR)),
      tabelaDeUso({ metricas }),
    ),
  ].filter(Boolean);
}

/**
 * Carrega o que a tela mostra. `papel` vem da sessão (`ctx.papel`, de `GET /v1/sessao`; ADR-004, tarefa 23.3), e
 * quem decide o acesso é o servidor. Sem o papel de Administrador, não chama a API administrativa.
 * Os dados de cada agente (situação, perfil efetivo e versão) e do item escolhido vêm prontos da API.
 */
export async function carregarConfig({ api, admin, papel = admin ? PAPEL_ADMIN : null, sellerId, item = ITEM_INICIAL }) {
  if (!admin || papel !== PAPEL_ADMIN) return { negado: true };
  const [contexto, { itens: perfis }, orcamento, metricas, ...configsLista] = await Promise.all([
    api.obterContexto({ sellerId }),
    api.listarPerfisLlm({ papel }),
    api.consultarOrcamentoLlm({ papel }),
    api.consultarMetricas({ papel }),
    ...ITENS_CONFIG.map((id) => api.obterConfigAgente({ papel, id })),
  ]);
  const configs = Object.fromEntries(ITENS_CONFIG.map((id, i) => [id, configsLista[i]]));
  const subsIa = Object.entries(configs[item].conteudo.subagentes ?? {}).filter(([, s]) => s?.tipo === "subagente_ia").map(([n]) => n);
  const idsEfetiva = [...new Set([...ITENS_CONFIG, ...subsIa])];
  const [versoes, ...efetivasLista] = await Promise.all([api.listarVersoesConfig({ papel, id: item }), ...idsEfetiva.map((id) => api.obterConfigEfetiva({ papel, id }))]);
  const efetivas = Object.fromEntries(idsEfetiva.map((id, i) => [id, efetivasLista[i]]));
  return { ids: [], item, contexto, perfis, orcamento, metricas, configs, efetivas, versoes };
}

// ---- Leitura dos formulários (DOM) ----

/** Valores do formulário de configuração no formato de `valoresIniciais`. */
export function valoresDoFormulario(form, campos) {
  const valores = {};
  for (const c of campos) {
    const nome = c.caminho;
    const controles = [...form.elements].filter((e) => e.name === nome);
    if (c.tipo === "booleano") valores[nome] = controles[0]?.checked === true;
    else if (c.tipo === "lista") valores[nome] = controles.filter((e) => e.checked).map((e) => e.value);
    else valores[nome] = controles[0]?.value ?? "";
  }
  return valores;
}
function valoresDoPerfil(form) {
  const v = {};
  for (const e of form.elements) if (e.name) v[e.name] = e.type === "checkbox" ? e.checked : e.value;
  return v;
}
/** Mostra os erros do 422 (ou locais): junto ao controle e, os que não têm controle, no topo do formulário. */
function mostrarErrosDoFormulario(doc, form, detalhes) {
  form.querySelector("[data-erros-gerais]")?.remove();
  for (const c of form.querySelectorAll('[aria-invalid="true"]')) limparErroDoCampo(c);
  const nomes = [...new Set([...form.elements].filter((e) => e.classList?.contains("campo__controle")).map((e) => e.name))];
  const { doCampo, gerais } = separarErros(detalhes, nomes);
  const focado = mostrarErros(doc, form, doCampo);
  if (gerais.length > 0) {
    const bloco = montar(
      doc,
      el(
        "div",
        { class: "resumo-erros", role: "alert", tabindex: "-1", "data-erros-gerais": true },
        el("p", { class: "resumo-erros__titulo" }, el("strong", {}, t.erros_gerais)),
        el("ul", { class: "resumo-erros__lista" }, gerais.map((g) => el("li", {}, el("code", {}, g.campo), ": ", g.mensagem))),
      ),
    );
    form.insertBefore(bloco, form.querySelector("h3")?.nextSibling ?? form.firstChild);
    if (!focado) bloco.focus();
  }
}
const erroComCampo = (erro) => Array.isArray(erro?.detalhes) && erro.detalhes.length > 0 && ["CONFIG_INVALIDA", "LLM_NAO_PERMITIDO", "PERFIL_INDISPONIVEL"].includes(erro.codigo);

// ---- Tela ----

export function renderizar() {
  return cascaDaTela(id, estadoCarregando());
}
export function aoMontar(raiz, ctx) {
  const doc = raiz.ownerDocument;
  const sel = { item: ITEM_INICIAL, perfil: null, erroModo: null, valores: null };
  // Papel da sessão, nunca fixado na tela (ADR-004). Ele só segue para a simulada, que o confere; a real o descarta.
  const papel = ctx.papel ?? (ctx.admin ? PAPEL_ADMIN : null);
  let atual = null;
  const notificar = (texto, tipo = "sucesso") => notificacoesDe(doc).notificar({ texto, tipo });
  const avisarErro = (erro) => notificar(mensagemDeErro(erro?.codigo ?? "ERRO_INTERNO", { correlacao: erro?.correlacao }), "erro");
  /** Campos da edição do item exibido (o formulário lê estes caminhos). */
  const camposAtuais = () => (atual ? camposDaEdicao({ item: atual.item, conteudo: atual.configs[atual.item].conteudo, efetivaGlobal: atual.efetivas[ID_GLOBAL], efetivaAgente: atual.efetivas[atual.item] }) : []);
  return iniciarTela(raiz, ctx, {
    async carregar() {
      atual = await carregarConfig({ api: ctx.api, admin: ctx.admin, papel, sellerId: ctx.estado.sellerId, item: sel.item });
      return atual;
    },
    desenhar(dados) {
      return conteudoConfig(dados, sel);
    },
    ligar(area, { redesenhar, recarregar }) {
      /** Foco por id (os ids dos perfis vêm da API e não entram em seletor CSS). */
      const focar = (idAlvo) => {
        const alvo = doc.getElementById(idAlvo);
        if (alvo && area.contains(alvo)) {
          alvo.focus();
          return alvo;
        }
        return null;
      };
      /** Redesenha guardando o que o Administrador digitou no formulário de configuração. */
      const redesenharMantendo = () => {
        const form = area.querySelector("#form-config");
        sel.valores = form ? valoresDoFormulario(form, camposAtuais()) : null;
        redesenhar();
        sel.valores = null;
      };
      const recarregarETocar = async (seletor) => {
        sel.valores = null;
        await recarregar();
        if (seletor) focar(seletor);
      };
      /** O Painel relê o contexto da API depois de ligar ou desligar um agente (Req 29.9, 29.10). */
      const atualizarContexto = async () => {
        const c = await ctx.api.obterContexto({ sellerId: ctx.estado.sellerId });
        if (ctx.contexto) {
          ctx.contexto.agentes = Object.fromEntries(c.agentes.map((a) => [a.agente, a.habilitado]));
          ctx.contexto.modoSimulado = c.modo_simulado;
          ctx.contexto.perfilLlm = c.perfil_ativo;
        }
      };
      async function salvarConfig(form) {
        const campos = camposAtuais();
        const { conteudo, erros } = montarConteudo(atual.configs[atual.item].conteudo, campos, valoresDoFormulario(form, campos));
        if (erros.length > 0) return mostrarErrosDoFormulario(doc, form, erros);
        try {
          const r = await ctx.api.atualizarConfigAgente({ papel, id: atual.item, conteudo });
          const igual = r.versao === atual.configs[atual.item].versao;
          await atualizarContexto();
          // Anuncia depois de redesenhar, para a notificação falar do que já está na tela.
          await recarregarETocar("config-salvar");
          notificar(igual ? t.sem_mudanca : t.salva(r.versao), igual ? "info" : "sucesso");
        } catch (erro) {
          if (erroComCampo(erro)) mostrarErrosDoFormulario(doc, form, erro.detalhes);
          else avisarErro(erro);
        }
      }
      async function salvarPerfil(form) {
        const existente = sel.perfil && sel.perfil !== "novo" ? atual.perfis.find((p) => p.id === sel.perfil) : null;
        const entrada = entradaDoPerfil(valoresDoPerfil(form), existente);
        try {
          const r = existente ? await ctx.api.atualizarPerfilLlm({ papel, id: existente.id, perfil: entrada }) : await ctx.api.criarPerfilLlm({ papel, perfil: entrada });
          sel.perfil = null;
          await atualizarPerfis();
          focar(`${idDoPerfil(r.id, "editar")}`) ?? focar("secao-perfis");
          notificar(existente ? t.perfis.salvo(r.id) : t.perfis.criado(r.id));
        } catch (erro) {
          if (erroComCampo(erro)) mostrarErrosDoFormulario(doc, form, erro.detalhes);
          else avisarErro(erro);
        }
      }
      async function atualizarPerfis() {
        const { itens } = await ctx.api.listarPerfisLlm({ papel });
        atual.perfis = itens;
        redesenharMantendo();
      }
      async function acaoDoPerfil(perfilId, acao, botaoId) {
        const perfil = atual.perfis.find((p) => p.id === perfilId);
        if (!perfil) return;
        let aviso;
        try {
          if (acao === "testar") {
            const r = await ctx.api.testarPerfilLlm({ papel, id: perfilId });
            aviso = r.ok ? [t.perfis.testado_ok(perfilId), "sucesso"] : [t.perfis.testado_falhou(perfilId, textoDoMotivoDoTeste(r.motivo)), "erro"];
          } else {
            const ativo = acao === "ativar";
            await ctx.api.atualizarPerfilLlm({ papel, id: perfilId, perfil: entradaParaAtivar(perfil, ativo) });
            aviso = [ativo ? t.perfis.ativado(perfilId) : t.perfis.desativado(perfilId), "sucesso"];
          }
        } catch (erro) {
          aviso = erroComCampo(erro) ? [erro.detalhes.map((d) => mensagemDoMotivo(d.motivo)).join(" "), "erro"] : [mensagemDeErro(erro?.codigo ?? "ERRO_INTERNO", { correlacao: erro?.correlacao }), "erro"];
        }
        await atualizarPerfis().catch(avisarErro);
        focar(`${botaoId}`) ?? focar(`${idDoPerfil(perfilId, acao === "ativar" ? "desativar" : "ativar")}`);
        notificar(...aviso);
      }
      async function alternarModo() {
        const desejado = atual.contexto.modo_simulado !== true;
        try {
          const r = await ctx.api.alternarModoSimulado({ papel, modo_simulado: desejado });
          sel.erroModo = null;
          await atualizarContexto();
          atual.contexto = await ctx.api.obterContexto({ sellerId: ctx.estado.sellerId });
          redesenharMantendo();
          focar("config-modo");
          notificar(t.modo.mudou(r.modo_simulado));
          return;
        } catch (erro) {
          if (erroComCampo(erro)) sel.erroModo = erro.detalhes.map((d) => mensagemDoMotivo(d.motivo)).join(" ");
          else avisarErro(erro);
        }
        redesenharMantendo();
        focar("config-modo");
      }
      async function reverter(versao, botaoEl) {
        const def = CONFIRMACOES.rollback_configuracao;
        const ok = await confirmar(doc, { titulo: def.confirmacao.titulo, texto: t.versao.confirmacao(versao), rotuloConfirmar: def.rotulo, destrutivo: true });
        if (!ok) return;
        try {
          const r = await ctx.api.reverterConfigAgente({ papel, id: atual.item, versao });
          await atualizarContexto();
          await recarregarETocar("secao-versoes");
          notificar(t.versao.revertida(versao, r.versao));
        } catch (erro) {
          avisarErro(erro);
          botaoEl?.focus();
        }
      }
      const aoMudar = async (e) => {
        if (e.target.id !== "config-item") return;
        sel.item = e.target.value;
        sel.perfil = null;
        await recarregarETocar("config-item");
      };
      const aoClicar = (e) => {
        const b = e.target.closest?.("button");
        if (!b || !area.contains(b)) return;
        const m = /^perfil-(.+)-(testar|ativar|desativar|editar)$/.exec(b.id);
        if (b.id === "config-modo") alternarModo();
        else if (b.id === "perfil-novo") {
          sel.perfil = "novo";
          redesenharMantendo();
          focar("perfil-id");
        } else if (b.id === "perfil-cancelar") {
          sel.perfil = null;
          redesenharMantendo();
          focar("perfil-novo");
        } else if (/^reverter-\d+$/.test(b.id)) reverter(Number(b.id.slice("reverter-".length)), b);
        else if (m && m[2] === "editar") {
          sel.perfil = m[1];
          redesenharMantendo();
          focar("titulo-form-perfil");
        } else if (m) acaoDoPerfil(m[1], m[2], b.id);
      };
      const aoEnviar = (e) => {
        // `getAttribute`: o formulário do perfil tem um campo chamado "id", que esconde a propriedade `form.id`.
        const idDoForm = e.target.getAttribute?.("id");
        if (idDoForm === "form-config") {
          e.preventDefault();
          salvarConfig(e.target);
        } else if (idDoForm === "form-perfil") {
          e.preventDefault();
          salvarPerfil(e.target);
        }
      };
      area.addEventListener("change", aoMudar);
      area.addEventListener("click", aoClicar);
      area.addEventListener("submit", aoEnviar);
      return () => {
        area.removeEventListener("change", aoMudar);
        area.removeEventListener("click", aoClicar);
        area.removeEventListener("submit", aoEnviar);
      };
    },
  });
}

/**
 * Servidor simulado do Console_Admin (tarefa principal 22.2; Req 44.1 a 44.8, 29.12, 32.7, 34.9, 34.10, 36.4).
 *
 * Faz, sem rede, o papel das rotas `/v1/admin/...` do contrato 1.13.0 (`contratos/openapi.yaml`, tag
 * Console_Admin) e de `GET /v1/metricas`. `api-simulada.js` junta estas operações às demais. Cada operação
 * devolve o corpo da resposta 200 (ou 201) e os erros rejeitam com `ErroDaApi`, como no resto da simulação.
 *
 * Referência: o back-end da tarefa 22.1 (`src/olist/api/rotas/admin.py`, `nucleo/configuracao/`). Este módulo
 * repete só o necessário para o protótipo mostrar os mesmos resultados:
 *  - versões numeradas para a configuração inteira (com saltos por item), diff campo a campo e rollback como
 *    versão nova; conteúdo igual ao ativo não cria versão (ADM-P15);
 *  - configuração efetiva com a origem de cada valor (herança global → agente → subagente, Req 29.2, 29.8);
 *  - um subconjunto das validações, com os mesmos campos e motivos do servidor (`campo_obrigatorio`,
 *    `fora_do_intervalo`, `perfil_inexistente`, `llm_nao_permitido`, `segredo_em_configuracao`...). No Perfil_LLM
 *    o campo vem no caminho do arquivo, `perfis[i].campo` (ADM-P10). O servidor continua sendo a referência;
 *  - Perfis_LLM com o nome do segredo (`segredo_ref`) e a presença, nunca um valor (Req 32.7). A simulação nem
 *    guarda valor: o "cofre" é só um conjunto de nomes presentes;
 *  - teste de conexão sem rede, como `testar_sem_rede` (ADM-P7): o provedor `simulado` passa com latência 0 e os
 *    demais falham com `teste_indisponivel`. Por isso o Modo_Simulado não desliga (422 `sem_perfil_real_ativo`,
 *    ADM-P2) enquanto nenhum perfil real estiver ativo com segredo presente;
 *  - só o Administrador: papel diferente dá 403 `ACESSO_NEGADO` (Req 44.9, 44.11).
 *
 * Nenhum cálculo usa a data atual: o `ts` das versões e do teste vem do relógio injetado (ADM-P18).
 */

import { configuracaoDeExemplo, RESPONSAVEL_EXEMPLO, SEGREDOS_PRESENTES_EXEMPLO, TS_AJUSTE, TS_CARGA, USO_LLM_EXEMPLO } from "./dados/config-exemplo.js";

export { SEGREDOS_PRESENTES_EXEMPLO };
export const ID_GLOBAL = "global";
export const PROVEDORES = Object.freeze(["openai", "anthropic", "gemini", "azure_openai", "bedrock", "ollama", "openai_compativel", "simulado"]);
const PROVEDORES_NUVEM = Object.freeze(["openai", "anthropic", "gemini", "azure_openai", "bedrock"]);
const PROVEDORES_COM_ENDPOINT = Object.freeze(["ollama", "openai_compativel", "azure_openai"]);
/** Tabela de regiões do Brasil (ADM-P12, `REGIOES_BRASIL` do back-end). */
const REGIOES_BRASIL = Object.freeze(["br", "sa-east-1", "brazilsouth", "southamerica-east1"]);
const CHAVES_DE_ESTRUTURA = Object.freeze(["versao_esquema", "agente", "tipo", "subagentes"]);
const CHAVES_SO_GLOBAIS = Object.freeze(["ia_habilitada", "modo_simulado", "retencao_dias", "rate_limit", "limites_requisicao", "reversao"]);
const CHAVES_DE_LLM = Object.freeze(["llm", "prompt", "guardrails", "orcamento_llm", "max_contexto_tokens", "texto_padrao", "subagentes"]);
const TIPOS_SEM_LLM = Object.freeze(["subagente_sql", "subagente_regra"]);
const CAMPOS_ENTRADA_PERFIL = Object.freeze(["id", "provedor", "modelo", "endpoint", "segredo_ref", "local", "regiao_processamento", "parametros", "ativo"]);
const IDENTIFICADOR = /^[a-z][a-z0-9_-]{0,63}$/;
const NOME_SEGREDO = /^[A-Z][A-Z0-9_]{1,63}$/;
const NOME_COM_CARA_DE_CHAVE = /^((AKIA|ASIA)[A-Z0-9]{16}|[A-Z0-9]{32,})$/;
const MODELO = /^[^<>\s]{1,128}$/;
const REGIAO = /^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$/;
const LOOPBACK = /^https?:\/\/(localhost|127\.\d{1,3}\.\d{1,3}\.\d{1,3}|\[::1\])(:\d{1,5})?(\/|$)/;
/** Subconjunto de `sem_chave_em_claro` (contratos/configuracao/comum.json): sk-, AWS, Google, GitHub, Slack, Bearer, JWT e PEM. */
const CHAVE_DE_API = /(sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}|gh[pousr]_[A-Za-z0-9]{36,}|xox[abprs]-[A-Za-z0-9-]{10,}|Bearer\s+[A-Za-z0-9._~+/-]{20,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)/;
/** Campos exigidos na Configuracao_Global (Req 28.3, 28.4). */
const OBRIGATORIOS_GLOBAL = Object.freeze(["llm.perfil", "llm.temperatura", "llm.max_tokens", "llm.timeout_ms", "llm.retentativas", "limites.amostra_minima", "limites.max_frases"]);

const clonar = (o) => structuredClone(o);
const ehMapa = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const ehInteiro = (v) => Number.isInteger(v);
const juntar = (base, chave) => (base ? `${base}.${chave}` : String(chave));

/** JSON canônico (chaves ordenadas), para comparar conteúdos e calcular a impressão da versão. */
export function canonico(valor) {
  if (Array.isArray(valor)) return `[${valor.map(canonico).join(",")}]`;
  if (ehMapa(valor)) return `{${Object.keys(valor).sort().map((k) => `${JSON.stringify(k)}:${canonico(valor[k])}`).join(",")}}`;
  return JSON.stringify(valor ?? null);
}
/**
 * Impressão do conteúdo. O servidor usa SHA-256 (ADM-P17). A simulação usa FNV-1a de 32 bits, que é síncrono e
 * basta para o Painel comparar versões. O Painel não interpreta o valor.
 */
export function impressao(valor) {
  let h = 0x811c9dc5;
  for (const ch of canonico(valor)) {
    h ^= ch.codePointAt(0);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return `sim-${h.toString(16).padStart(8, "0")}`;
}

/** Diferenças campo a campo, ordenadas pelo caminho (como `diferencas` de `versoes.py`). Listas são valor inteiro. */
export function diferencas(anterior, novo, caminho = "") {
  const blocos = (anterior === undefined || anterior === null || ehMapa(anterior)) && (novo === undefined || novo === null || ehMapa(novo));
  if (blocos && (ehMapa(anterior) || ehMapa(novo))) {
    const a = anterior ?? {};
    const n = novo ?? {};
    return [...new Set([...Object.keys(a), ...Object.keys(n)])].sort().flatMap((k) => diferencas(a[k], n[k], juntar(caminho, k)));
  }
  const antes = anterior === undefined ? null : anterior;
  const depois = novo === undefined ? null : novo;
  return canonico(antes) === canonico(depois) ? [] : [{ caminho: caminho || "(raiz)", anterior: clonar(antes), novo: clonar(depois) }];
}

export const AGENTES_DA_CONFIG = Object.freeze(["amigao", "reviews_alertas", "mercado", "reativacao"]);

// ---- Herança e configuração efetiva (como `heranca.py`) ----

function combinar(niveis, prefixo, campos) {
  const chaves = [];
  for (const [, doc] of niveis) for (const k of Object.keys(doc)) if (!chaves.includes(k)) chaves.push(k);
  for (const chave of chaves) {
    const presentes = niveis.filter(([, d]) => Object.hasOwn(d, chave)).map(([o, d]) => [o, d[chave]]);
    const [origem, topo] = presentes.at(-1);
    const caminho = juntar(prefixo, chave);
    if (ehMapa(topo)) {
      const blocos = [];
      for (const [o, v] of [...presentes].reverse()) {
        if (!ehMapa(v)) break;
        blocos.unshift([o, v]);
      }
      const antes = campos.length;
      combinar(blocos, caminho, campos);
      if (campos.length === antes) campos.push({ caminho, valor: {}, origem });
    } else campos.push({ caminho, valor: clonar(topo), origem });
  }
}
/** Campos efetivos `[{caminho, valor, origem}]` de `global`, de um agente ou de um subagente, ordenados pelo caminho. */
export function camposEfetivos(conjunto, id) {
  let niveis;
  let usaLlm = true;
  const semEstrutura = (doc) => Object.fromEntries(Object.entries(doc).filter(([k]) => !CHAVES_DE_ESTRUTURA.includes(k)));
  const semGlobais = (doc) => Object.fromEntries(Object.entries(doc).filter(([k]) => !CHAVES_SO_GLOBAIS.includes(k)));
  if (id === ID_GLOBAL) niveis = [["global", semEstrutura(conjunto.global)]];
  else if (AGENTES_DA_CONFIG.includes(id)) niveis = [["global", semGlobais(semEstrutura(conjunto.global))], ["agente", semEstrutura(conjunto[id])]];
  else {
    const agente = AGENTES_DA_CONFIG.find((a) => Object.hasOwn(conjunto[a]?.subagentes ?? {}, id));
    if (!agente) return null;
    const sub = conjunto[agente].subagentes[id];
    usaLlm = !TIPOS_SEM_LLM.includes(sub.tipo);
    niveis = [["global", semGlobais(semEstrutura(conjunto.global))], ["agente", semEstrutura(conjunto[agente])], ["subagente", Object.fromEntries(Object.entries(sub).filter(([k]) => k !== "tipo"))]];
  }
  if (!usaLlm) niveis = niveis.map(([o, d]) => [o, Object.fromEntries(Object.entries(d).filter(([k]) => !CHAVES_DE_LLM.includes(k)))]);
  const campos = [];
  combinar(niveis, "", campos);
  return campos.sort((a, b) => (a.caminho < b.caminho ? -1 : a.caminho > b.caminho ? 1 : 0));
}
const valorEfetivo = (campos, caminho) => campos?.find((c) => c.caminho === caminho)?.valor;

// ---- Validação (subconjunto do Serviço de Configuração) ----

function procurarChaves(valor, caminho, achados) {
  if (typeof valor === "string") {
    if (CHAVE_DE_API.test(valor)) achados.push({ campo: caminho || "(raiz)", motivo: "segredo_em_configuracao" });
  } else if (Array.isArray(valor)) valor.forEach((v, i) => procurarChaves(v, `${caminho}[${i}]`, achados));
  else if (ehMapa(valor)) for (const [k, v] of Object.entries(valor)) procurarChaves(v, juntar(caminho, k), achados);
}
function validarNivel(doc, prefixo, achados) {
  const add = (campo, motivo) => achados.push({ campo: `${prefixo}${campo}`, motivo });
  const llm = doc.llm;
  if (llm !== undefined && !ehMapa(llm)) add("llm", "tipo_invalido");
  if (ehMapa(llm)) {
    if (llm.perfil !== undefined && (typeof llm.perfil !== "string" || !IDENTIFICADOR.test(llm.perfil))) add("llm.perfil", typeof llm.perfil === "string" ? "formato_invalido" : "tipo_invalido");
    if (llm.fallback !== undefined) {
      if (!Array.isArray(llm.fallback) || llm.fallback.some((p) => typeof p !== "string")) add("llm.fallback", "tipo_invalido");
      else if (new Set(llm.fallback).size !== llm.fallback.length) add("llm.fallback", "itens_repetidos");
    }
    if (llm.temperatura !== undefined) {
      if (typeof llm.temperatura !== "number" || !Number.isFinite(llm.temperatura)) add("llm.temperatura", "tipo_invalido");
      else if (llm.temperatura < 0 || llm.temperatura > 2) add("llm.temperatura", "fora_do_intervalo");
    }
    for (const c of ["max_tokens", "timeout_ms", "timeout_total_ms"]) {
      if (llm[c] === undefined) continue;
      if (!ehInteiro(llm[c])) add(`llm.${c}`, "tipo_invalido");
      else if (llm[c] < 1) add(`llm.${c}`, "fora_do_intervalo");
    }
  }
  const limites = doc.limites;
  if (limites !== undefined && !ehMapa(limites)) add("limites", "tipo_invalido");
  if (ehMapa(limites)) {
    if (limites.amostra_minima !== undefined) {
      if (!ehInteiro(limites.amostra_minima)) add("limites.amostra_minima", "tipo_invalido");
      else if (limites.amostra_minima < 1) add("limites.amostra_minima", "limiar_invalido");
    }
    if (limites.max_frases !== undefined) {
      if (!ehInteiro(limites.max_frases)) add("limites.max_frases", "tipo_invalido");
      else if (limites.max_frases < 1) add("limites.max_frases", "fora_do_intervalo");
    }
  }
}
const semRepetir = (achados) => [...new Map(achados.map((a) => [`${a.campo}|${a.motivo}`, a])).values()];
/** Violações `[{campo, motivo}]` do conteúdo novo de `id`, no conjunto candidato. Vazio quando passa. */
export function validarConfiguracao(id, conteudo, candidato) {
  const achados = [];
  const add = (campo, motivo) => achados.push({ campo, motivo });
  if (!ehMapa(conteudo)) return [{ campo: "(raiz)", motivo: "tipo_invalido" }];
  procurarChaves(conteudo, "", achados);
  for (const c of ["habilitado", "ia_habilitada", "modo_simulado"]) if (conteudo[c] !== undefined && typeof conteudo[c] !== "boolean") add(c, "tipo_invalido");
  if (id !== ID_GLOBAL) for (const c of CHAVES_SO_GLOBAIS) if (Object.hasOwn(conteudo, c)) add(c, "campo_desconhecido");
  validarNivel(conteudo, "", achados);
  if (id === ID_GLOBAL) {
    for (const caminho of OBRIGATORIOS_GLOBAL) {
      const [bloco, campo] = caminho.split(".");
      if (!ehMapa(conteudo[bloco]) || conteudo[bloco][campo] === undefined) add(caminho, "campo_obrigatorio");
    }
  } else {
    if (conteudo.agente !== id) add("agente", "valor_invalido");
    const subs = conteudo.subagentes ?? {};
    if (!ehMapa(subs)) add("subagentes", "tipo_invalido");
    else
      for (const [nome, sub] of Object.entries(subs)) {
        const base = `subagentes.${nome}`;
        if (!ehMapa(sub)) {
          add(base, "tipo_invalido");
          continue;
        }
        if (TIPOS_SEM_LLM.includes(sub.tipo)) for (const c of CHAVES_DE_LLM) if (Object.hasOwn(sub, c)) add(`${base}.${c}`, "llm_nao_permitido");
        validarNivel(sub, `${base}.`, achados);
      }
  }
  if (achados.length > 0) return semRepetir(achados);
  // Regras cruzadas sobre o valor herdado: cada perfil da cadeia existe, o ativo não se repete e fluxo dado_sensivel só usa perfil local.
  const perfis = new Map((candidato.perfis?.perfis ?? []).map((p) => [p.id, p]));
  // Como o `validar_completo` do servidor, confere o conjunto inteiro: a Global muda o valor herdado por todos.
  const alvos = [[ID_GLOBAL, ""]];
  for (const a of AGENTES_DA_CONFIG) {
    if (!candidato[a]) continue;
    alvos.push([a, ""]);
    for (const [n, s] of Object.entries(candidato[a].subagentes ?? {})) if (s?.tipo === "subagente_ia") alvos.push([n, `subagentes.${n}.`]);
  }
  for (const [alvo, prefixo] of alvos) {
    const campos = camposEfetivos(candidato, alvo);
    const ativo = valorEfetivo(campos, "llm.perfil");
    const fallback = valorEfetivo(campos, "llm.fallback") ?? [];
    const sensivel = valorEfetivo(campos, "llm.classificacao_dado") === "dado_sensivel";
    const cadeia = [...(typeof ativo === "string" ? [[`${prefixo}llm.perfil`, ativo]] : []), ...fallback.map((p, i) => [`${prefixo}llm.fallback[${i}]`, p])];
    for (const [campo, pid] of cadeia) {
      const perfil = perfis.get(pid);
      if (!perfil) add(campo, "perfil_inexistente");
      else if (sensivel && perfil.local !== true) add(campo, "perfil_externo_nao_permitido");
    }
    if (typeof ativo === "string" && fallback.includes(ativo)) add(`${prefixo}llm.fallback[${fallback.indexOf(ativo)}]`, "perfil_repetido_na_cadeia");
  }
  return semRepetir(achados);
}

/** Violações de um Perfil_LLM no caminho do arquivo (`perfis[i].campo`, ADM-P10). */
export function validarPerfil(perfil, indice) {
  const achados = [];
  const add = (campo, motivo) => achados.push({ campo: `perfis[${indice}].${campo}`, motivo });
  const nuvem = PROVEDORES_NUVEM.includes(perfil.provedor);
  const chaves = [];
  procurarChaves(perfil, "", chaves);
  for (const c of chaves) add(c.campo, "segredo_em_configuracao");
  if (!IDENTIFICADOR.test(perfil.id)) add("id", "formato_invalido");
  if (!PROVEDORES.includes(perfil.provedor)) {
    add("provedor", "provedor_nao_suportado");
    return achados;
  }
  if (perfil.modelo !== undefined && !MODELO.test(perfil.modelo)) add("modelo", "formato_invalido");
  if (perfil.segredo_ref !== undefined) {
    if (NOME_COM_CARA_DE_CHAVE.test(perfil.segredo_ref)) add("segredo_ref", "segredo_em_configuracao");
    else if (!NOME_SEGREDO.test(perfil.segredo_ref)) add("segredo_ref", "formato_invalido");
  }
  if (perfil.regiao_processamento !== undefined && !REGIAO.test(perfil.regiao_processamento)) add("regiao_processamento", "formato_invalido");
  if (nuvem && perfil.segredo_ref === undefined) add("segredo_ref", "campo_obrigatorio");
  if (nuvem && perfil.local !== false) add("local", "valor_invalido");
  if (perfil.local === false) {
    if (perfil.regiao_processamento === undefined) add("regiao_processamento", "campo_obrigatorio");
    if (perfil.endpoint !== undefined && !/^https:\/\//.test(perfil.endpoint)) add("endpoint", "formato_invalido");
  }
  if (perfil.local === true && perfil.endpoint !== undefined && !LOOPBACK.test(perfil.endpoint)) add("endpoint", "formato_invalido");
  if (perfil.provedor === "simulado") {
    if (perfil.local !== true) add("local", "valor_invalido");
    if (perfil.segredo_ref !== undefined) add("segredo_ref", "tipo_invalido");
    if (perfil.endpoint !== undefined) add("endpoint", "campo_nao_permitido");
    if (perfil.modelo !== undefined) add("modelo", "campo_nao_permitido");
  } else if (perfil.modelo === undefined) add("modelo", "campo_obrigatorio");
  if (PROVEDORES_COM_ENDPOINT.includes(perfil.provedor) && perfil.endpoint === undefined) add("endpoint", "campo_obrigatorio");
  return semRepetir(achados);
}

/** Testador sem rede (ADM-P7): o simulado passa; os demais falham fechado até a tarefa 23.2. */
export const testarSemRede = (perfil) => (perfil.provedor === "simulado" ? { ok: true, latencia_ms: 0, motivo: null } : { ok: false, latencia_ms: null, motivo: "teste_indisponivel" });

/**
 * Cria o servidor simulado do Console_Admin.
 *
 * @param {object} o
 * @param {(codigo:string, mensagem:string, detalhes?:Array)=>Error} o.erro fábrica de `ErroDaApi`
 * @param {()=>string} o.agora relógio injetado (ISO 8601 com fuso)
 * @param {(fn:Function)=>Promise} o.ler envelope de leitura e escrita da simulação (atraso, cenário "erro", cópia)
 * @param {boolean} [o.modoSimulado] estado inicial do Modo_Simulado
 * @param {Iterable<string>} [o.segredosPresentes] nomes presentes no cofre simulado
 * @param {(perfil:object)=>{ok:boolean,latencia_ms:number|null,motivo:string|null}} [o.testarConexao]
 * @param {(agente:string, habilitado:boolean)=>void} [o.aoMudarHabilitado] avisa o resto da simulação (Req 29.9)
 * @param {(c:{modoSimulado:boolean, perfilAtivo:string})=>void} [o.aoMudarContexto] Modo_Simulado e perfil da Global, para o contexto (Req 36.7)
 */
export function criarAdminSimulado({ erro, agora, ler, modoSimulado = true, segredosPresentes = SEGREDOS_PRESENTES_EXEMPLO, testarConexao = testarSemRede, aoMudarHabilitado = () => {}, aoMudarContexto = () => {} }) {
  const cofre = new Set(segredosPresentes);
  /** Linhas de versão: `{item, versao, ts, responsavel, conteudo, hash}`, na ordem de gravação. */
  const linhas = [];
  let versaoAtual = 0;
  const vigente = {};
  /** Estado em memória dos perfis (ADM-P4): `ativo` e `ultimo_teste`. */
  const estadoPerfis = new Map();

  function gravar(itens, responsavel, ts = agora()) {
    versaoAtual += 1;
    for (const [item, conteudo] of Object.entries(itens)) {
      vigente[item] = clonar(conteudo);
      linhas.push({ item, versao: versaoAtual, ts, responsavel, conteudo: clonar(conteudo), hash: impressao(conteudo) });
    }
    if (itens.global) aoMudarContexto({ modoSimulado: vigente.global.modo_simulado !== false, perfilAtivo: vigente.global.llm?.perfil ?? null });
    return versaoAtual;
  }
  const exemplo = configuracaoDeExemplo({ modoSimulado });
  gravar(exemplo, RESPONSAVEL_EXEMPLO, TS_CARGA);
  // Ajuste do PDCA de exemplo: o limiar do frete do Amigão passa de 25% para 20% (o valor de config/agentes/amigao.yaml).
  gravar({ amigao: { ...clonar(exemplo.amigao), frete: { sinal_pesa_pct: 20 } } }, RESPONSAVEL_EXEMPLO, TS_AJUSTE);

  const linhasDo = (item) => linhas.filter((l) => l.item === item);
  const linhaAtiva = (item) => linhasDo(item).at(-1);
  const exigirAdmin = (papel) => {
    if (papel !== "administrador") throw erro("ACESSO_NEGADO", "Seu perfil não tem acesso a este recurso.");
  };
  const itemDaConfig = (id) => {
    if (id !== ID_GLOBAL && !AGENTES_DA_CONFIG.includes(id)) throw erro("RECURSO_NAO_ENCONTRADO", "Configuração não encontrada.");
    return id;
  };
  const configVersao = (l) => ({ agente_id: l.item, versao: l.versao, ts: l.ts, responsavel: l.responsavel, conteudo: clonar(l.conteudo) });
  const recusar = (achados) => {
    const llm = achados.some((a) => a.motivo === "llm_nao_permitido");
    return erro(llm ? "LLM_NAO_PERMITIDO" : "CONFIG_INVALIDA", "Configuração rejeitada. A versão ativa foi mantida.", achados);
  };
  const avisarHabilitados = () => {
    for (const a of AGENTES_DA_CONFIG) aoMudarHabilitado(a, valorEfetivo(camposEfetivos(vigente, a), "habilitado") !== false);
  };
  /** Valida e grava o conteúdo novo do item. Igual ao ativo: devolve a linha ativa, sem versão (ADM-P15). */
  function aplicar(item, conteudo, responsavel) {
    const ativa = linhaAtiva(item);
    const candidato = { ...vigente, [item]: conteudo };
    const achados = validarConfiguracao(item, conteudo, candidato);
    if (achados.length > 0) throw recusar(achados);
    if (impressao(conteudo) === ativa.hash) return ativa;
    gravar({ [item]: conteudo }, responsavel);
    avisarHabilitados();
    return linhaAtiva(item);
  }

  // ---- Perfis_LLM ----
  const perfisVigentes = () => vigente.perfis.perfis;
  const presente = (p) => typeof p.segredo_ref !== "string" || cofre.has(p.segredo_ref);
  const estadoDe = (p) => {
    if (!estadoPerfis.has(p.id)) estadoPerfis.set(p.id, { ativo: p.provedor === "simulado", ultimo_teste: null });
    return estadoPerfis.get(p.id);
  };
  const visao = (p) => {
    const e = estadoDe(p);
    return {
      id: p.id,
      provedor: p.provedor,
      modelo: p.modelo ?? null,
      endpoint: p.endpoint ?? null,
      segredo_ref: typeof p.segredo_ref === "string" ? p.segredo_ref : null,
      segredo_presente: presente(p),
      local: p.local === true,
      regiao_processamento: p.regiao_processamento ?? null,
      transferencia_internacional: p.local !== true && !REGIOES_BRASIL.includes(p.regiao_processamento),
      parametros: ehMapa(p.parametros) ? clonar(p.parametros) : {},
      ativo: e.ativo,
      disponibilidade: presente(p) ? "disponivel" : "indisponivel",
      ultimo_teste: e.ultimo_teste ? clonar(e.ultimo_teste) : null,
    };
  };
  const testar = (p) => {
    const ts = agora();
    if (!presente(p)) return { ok: false, latencia_ms: null, motivo: "segredo_ausente", ts };
    const r = testarConexao(clonar(p));
    return { ok: r.ok === true, latencia_ms: r.latencia_ms ?? null, motivo: r.ok ? null : (r.motivo ?? "falha_desconhecida"), ts };
  };
  /** Forma do `PerfilLlmEntrada` (o pydantic do servidor): campo extra ou tipo errado é 400, sem eco do valor (ADM-P10). */
  function documentoDaEntrada(entrada) {
    const invalida = () => erro("REQUISICAO_INVALIDA", "Requisição inválida.");
    if (!ehMapa(entrada)) throw invalida();
    if (Object.keys(entrada).some((k) => !CAMPOS_ENTRADA_PERFIL.includes(k))) throw invalida();
    if (typeof entrada.id !== "string" || entrada.id === "" || typeof entrada.provedor !== "string" || entrada.provedor === "") throw invalida();
    if (typeof entrada.local !== "boolean" || (entrada.ativo !== undefined && typeof entrada.ativo !== "boolean")) throw invalida();
    for (const c of ["modelo", "endpoint", "segredo_ref", "regiao_processamento"]) if (entrada[c] !== undefined && entrada[c] !== null && typeof entrada[c] !== "string") throw invalida();
    if (entrada.parametros !== undefined && entrada.parametros !== null && !ehMapa(entrada.parametros)) throw invalida();
    // Nulo vale o mesmo que ausente e `ativo` é estado, não configuração (ADM-P8, ADM-P9).
    return Object.fromEntries(Object.entries(clonar(entrada)).filter(([k, v]) => k !== "ativo" && v !== null));
  }
  function gravarPerfil(perfilId, doc, novos, ativar, responsavel) {
    const gravado = perfisVigentes().find((p) => p.id === perfilId) ?? null;
    const mudou = gravado === null || canonico(gravado) !== canonico(doc);
    const achados = novos.flatMap((p, i) => validarPerfil(p, i));
    if (achados.length > 0) throw recusar(achados);
    const e = estadoDe(doc);
    let teste = null;
    if (ativar && (mudou || !e.ativo)) {
      if (!presente(doc)) throw erro("PERFIL_INDISPONIVEL", `O perfil está indisponível porque o segredo ${doc.segredo_ref} não foi encontrado.`, [{ campo: "segredo_ref", motivo: "segredo_ausente" }]);
      teste = testar(doc);
      if (!teste.ok) {
        if (!mudou) e.ultimo_teste = teste;
        throw erro("CONFIG_INVALIDA", "Configuração rejeitada. A versão ativa foi mantida.", [{ campo: "ativo", motivo: "teste_conexao_falhou" }]);
      }
    }
    if (mudou) {
      gravar({ perfis: { perfis: novos } }, responsavel);
      e.ultimo_teste = null;
    }
    if (teste) e.ultimo_teste = teste;
    e.ativo = ativar;
    return visao(doc);
  }
  const perfilExistente = (id) => {
    const p = perfisVigentes().find((x) => x.id === id);
    if (!p) throw erro("RECURSO_NAO_ENCONTRADO", "Perfil de LLM não encontrado.");
    return p;
  };
  const haPerfilRealAtivo = () => perfisVigentes().some((p) => p.provedor !== "simulado" && estadoDe(p).ativo && presente(p));
  const RESPONSAVEL = "admin:demo";

  return {
    operacoes: {
      /** `GET /v1/admin/agentes/{id}/config` (`obter_config_agente`). */
      obterConfigAgente: ({ papel, id } = {}) =>
        ler(() => {
          exigirAdmin(papel);
          return configVersao(linhaAtiva(itemDaConfig(id)));
        }),
      /** `PUT /v1/admin/agentes/{id}/config` (`atualizar_config_agente`). */
      atualizarConfigAgente: ({ papel, id, conteudo } = {}) =>
        ler(() => {
          exigirAdmin(papel);
          return configVersao(aplicar(itemDaConfig(id), clonar(conteudo), RESPONSAVEL));
        }),
      /** `GET /v1/admin/agentes/{id}/config/efetiva` (`obter_config_efetiva`). Aceita também o id de subagente (ADM-P14). */
      obterConfigEfetiva: ({ papel, id } = {}) =>
        ler(() => {
          exigirAdmin(papel);
          const campos = typeof id === "string" ? camposEfetivos(vigente, id) : null;
          if (!campos) throw erro("RECURSO_NAO_ENCONTRADO", "Configuração não encontrada.");
          return { agente_id: id, versao: versaoAtual, campos };
        }),
      /** `GET /v1/admin/agentes/{id}/versoes` (`listar_versoes_config`): da mais recente para a mais antiga, com o diff. */
      listarVersoesConfig: ({ papel, id } = {}) =>
        ler(() => {
          exigirAdmin(papel);
          let anterior = {};
          const versoes = linhasDo(itemDaConfig(id)).map((l) => {
            const v = { versao: l.versao, ts: l.ts, responsavel: l.responsavel, hash: l.hash, diff: diferencas(anterior, l.conteudo) };
            anterior = l.conteudo;
            return v;
          });
          return { agente_id: id, versoes: versoes.reverse() };
        }),
      /** `POST /v1/admin/agentes/{id}/rollback` (`reverter_config_agente`). A confirmação é do Painel, antes da chamada. */
      reverterConfigAgente: ({ papel, id, versao } = {}) =>
        ler(() => {
          exigirAdmin(papel);
          const item = itemDaConfig(id);
          if (!ehInteiro(versao) || versao < 1) throw erro("REQUISICAO_INVALIDA", "Requisição inválida.");
          const alvo = linhasDo(item).find((l) => l.versao === versao);
          if (!alvo) throw erro("RECURSO_NAO_ENCONTRADO", "Versão de configuração não encontrada.");
          return configVersao(aplicar(item, clonar(alvo.conteudo), RESPONSAVEL));
        }),
      /** `GET /v1/admin/perfis-llm` (`listar_perfis_llm`). */
      listarPerfisLlm: ({ papel } = {}) =>
        ler(() => {
          exigirAdmin(papel);
          return { itens: perfisVigentes().map(visao) };
        }),
      /** `POST /v1/admin/perfis-llm` (`criar_perfil_llm`, 201). Mesmo id e mesmo conteúdo devolve o existente (ADM-P15). */
      criarPerfilLlm: ({ papel, perfil } = {}) =>
        ler(() => {
          exigirAdmin(papel);
          const doc = documentoDaEntrada(perfil);
          const existente = perfisVigentes().find((p) => p.id === doc.id);
          if (existente && canonico(existente) !== canonico(doc)) throw erro("CONFIG_INVALIDA", "Configuração rejeitada. A versão ativa foi mantida.", [{ campo: "id", motivo: "perfil_duplicado" }]);
          const novos = existente ? perfisVigentes() : [...perfisVigentes(), doc];
          return gravarPerfil(doc.id, doc, clonar(novos), perfil.ativo === true, RESPONSAVEL);
        }),
      /** `PUT /v1/admin/perfis-llm/{id}` (`atualizar_perfil_llm`). O corpo é o perfil inteiro: `ativo` ausente vale falso (ADM-P8). */
      atualizarPerfilLlm: ({ papel, id, perfil } = {}) =>
        ler(() => {
          exigirAdmin(papel);
          perfilExistente(id);
          const doc = documentoDaEntrada(perfil);
          if (doc.id !== id) throw erro("CONFIG_INVALIDA", "Configuração rejeitada. A versão ativa foi mantida.", [{ campo: "id", motivo: "id_divergente" }]);
          const novos = perfisVigentes().map((p) => (p.id === id ? doc : p));
          return gravarPerfil(id, doc, clonar(novos), perfil.ativo === true, RESPONSAVEL);
        }),
      /** `POST /v1/admin/perfis-llm/{id}/testar` (`testar_perfil_llm`). Teste que falha volta em 200 com `ok = false`. */
      testarPerfilLlm: ({ papel, id } = {}) =>
        ler(() => {
          exigirAdmin(papel);
          const p = perfilExistente(id);
          const r = testar(p);
          estadoDe(p).ultimo_teste = r;
          return r;
        }),
      /** `PUT /v1/admin/modo-simulado` (`alternar_modo_simulado`). Desligar sem perfil real ativo dá 422 (ADM-P2). */
      alternarModoSimulado: ({ papel, modo_simulado: valor } = {}) =>
        ler(() => {
          exigirAdmin(papel);
          if (typeof valor !== "boolean") throw erro("REQUISICAO_INVALIDA", "Requisição inválida.");
          if ((vigente.global.modo_simulado !== false) === valor) return { modo_simulado: valor };
          if (!valor && !haPerfilRealAtivo()) throw erro("CONFIG_INVALIDA", "Configuração rejeitada. A versão ativa foi mantida.", [{ campo: "modo_simulado", motivo: "sem_perfil_real_ativo" }]);
          gravar({ global: { ...clonar(vigente.global), modo_simulado: valor } }, RESPONSAVEL);
          return { modo_simulado: valor };
        }),
      /** `GET /v1/admin/orcamento-llm` (`consultar_orcamento_llm`): consumo do período e alerta a partir de `alerta_pct` (Req 34.4). */
      consultarOrcamentoLlm: ({ papel } = {}) =>
        ler(() => {
          exigirAdmin(papel);
          const o = vigente.global.orcamento_llm;
          const consumo = Object.values(USO_LLM_EXEMPLO).flat().reduce((s, u) => s + (o.unidade === "custo" ? u.custo_estimado : u.tokens), 0);
          const pct = o.limite > 0 ? Math.round((consumo / o.limite) * 1000) / 10 : null;
          return { unidade: o.unidade, limite: o.limite, periodo: o.periodo, consumo, consumo_pct: pct, alerta_pct: o.alerta_pct, alerta: pct !== null && pct >= o.alerta_pct };
        }),
    },
    /** Uso de IA por agente e por perfil (`MetricasAgente.llm`), para `consultarMetricas`. */
    usoLlm: (agente) => clonar(USO_LLM_EXEMPLO[agente] ?? []),
  };
}

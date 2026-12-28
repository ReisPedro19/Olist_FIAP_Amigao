// Testes da tarefa principal 22.2 (Req 44.1 a 44.8, 29.10, 29.12, 32.7, 34.9, 34.10, 36.4; ID-20 da fe 5.5): tela
// Configurações (Console_Admin) e o servidor simulado da API administrativa, fiel ao contrato 1.13.0.
// O comportamento em navegador real (foco, modal, teclado, larguras e axe) está em axe/config-navegador.mjs.
//
// Feature: olist-ai-agents-marketplace, Property 34: Validação da configuração (lado do Painel e da simulação: todo detalhe do 422 aparece, com campo e motivo).
// Feature: olist-ai-agents-marketplace, Property 35: Herança de configuração (a efetiva simulada segue o nível mais específico e a tela mostra a origem recebida).
// Feature: olist-ai-agents-marketplace, Property 36: Versionamento, rollback e falha de validação (simulação; e o formulário sem mudança não pede versão nova).
// Feature: olist-ai-agents-marketplace, Property 44: Segredos nunca vazam (lado do Painel: a tela de perfis só mostra o nome e a presença do segredo).
// Feature: olist-frontend-identidade-visual, Property F13: Nenhuma saída com valor técnico (texto dos valores de configuração).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { OPERACOES } from "../../Prototipo/api.js";
import { camposEfetivos, diferencas, validarConfiguracao } from "../../Prototipo/api-admin-simulada.js";
import { criarApiSimulada } from "../../Prototipo/api-simulada.js";
import { ERROS } from "../../Prototipo/i18n/pt-BR.js";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { TEXTOS } from "../../Prototipo/views/_textos.js";
import {
  HERDAR,
  ITENS_CONFIG,
  camposDaEdicao,
  carregarConfig,
  conteudoConfig,
  entradaDoPerfil,
  entradaParaAtivar,
  historicoDeVersoes,
  mensagemDoMotivo,
  montarConteudo,
  nomeDoControle,
  separarErros,
  tabelaDePerfis,
  tabelaEfetiva,
  textoDaTaxa,
  textoDoValor,
  valoresIniciais,
} from "../../Prototipo/views/config.js";

const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const OPENAPI = readFileSync(new URL("../../contratos/openapi.yaml", import.meta.url), "utf8").split("\n");
const SELLER = DADOS.personas[0].seller_id;
const ADM = { papel: "administrador" };
const t = TEXTOS.config;
const RUNS = { numRuns: 120 };
const novaApi = (o = {}) => criarApiSimulada({ dados: structuredClone(DADOS), ...o });
const htmlDe = (nos) => [nos].flat().filter(Boolean).map((n) => paraHtml(n)).join("");
const erroDe = async (promessa) => {
  try {
    await promessa;
  } catch (e) {
    return e;
  }
  assert.fail("esperava erro");
};
/** `required` do esquema `nome` em `components.schemas` do contrato (lido do próprio arquivo, sem dependência de YAML). */
function requiredDe(nome) {
  const i = OPENAPI.indexOf(`    ${nome}:`);
  assert.ok(i > 0, `esquema ${nome} no contrato`);
  for (let j = i + 1; j < OPENAPI.length && !/^ {4}\S/.test(OPENAPI[j]); j++) {
    const m = /^ {6}required: \[(.+)\]/.exec(OPENAPI[j]);
    if (m) return m[1].split(",").map((s) => s.trim()).sort();
  }
  return assert.fail(`required de ${nome}`);
}
const chaves = (o) => Object.keys(o).sort();
const tela = async (api = novaApi(), item) => {
  const dados = await carregarConfig({ api, admin: true, sellerId: SELLER, item });
  return { dados, html: htmlDe(conteudoConfig(dados, {})) };
};

// ---- Contrato 1.13.0 ----

test("api.js: o contrato inclui as operações do Console_Admin e a simulada tem todas", () => {
  const api = novaApi();
  for (const op of ["obterConfigAgente", "atualizarConfigAgente", "obterConfigEfetiva", "listarVersoesConfig", "reverterConfigAgente", "listarPerfisLlm", "criarPerfilLlm", "atualizarPerfilLlm", "testarPerfilLlm", "alternarModoSimulado", "consultarOrcamentoLlm", "consultarMetricas"]) {
    assert.ok(OPERACOES.includes(op), op);
    assert.equal(typeof api[op], "function", op);
  }
});

test("respostas da simulação têm exatamente os campos dos esquemas do contrato 1.13.0", async () => {
  const api = novaApi();
  const cfg = await api.obterConfigAgente({ ...ADM, id: "amigao" });
  assert.deepEqual(chaves(cfg), requiredDe("ConfigVersao"));
  const ef = await api.obterConfigEfetiva({ ...ADM, id: "amigao" });
  assert.deepEqual(chaves(ef), requiredDe("ConfigEfetiva"));
  for (const c of ef.campos) assert.deepEqual(chaves(c), ["caminho", "origem", "valor"]);
  const { versoes } = await api.listarVersoesConfig({ ...ADM, id: "amigao" });
  for (const v of versoes) assert.deepEqual(chaves(v), requiredDe("VersaoConfig"));
  const { itens } = await api.listarPerfisLlm(ADM);
  for (const p of itens) assert.deepEqual(chaves(p), requiredDe("PerfilLlm"));
  const teste = await api.testarPerfilLlm({ ...ADM, id: "simulado-padrao" });
  assert.deepEqual(chaves(teste), requiredDe("ResultadoTeste"));
  assert.deepEqual(teste, { ok: true, latencia_ms: 0, motivo: null, ts: "2018-10-17T12:00:00+00:00" });
  assert.deepEqual(chaves(await api.consultarOrcamentoLlm(ADM)), requiredDe("OrcamentoLlm"));
  const metricas = await api.consultarMetricas(ADM);
  assert.deepEqual(chaves(metricas), requiredDe("Metricas"));
  for (const a of metricas.agentes) {
    assert.deepEqual(chaves(a), requiredDe("MetricasAgente"));
    for (const l of a.llm) assert.deepEqual(chaves(l), ["custo_estimado", "latencia_media_ms", "perfil", "taxa_fallback", "tokens"]);
  }
  assert.deepEqual(await api.alternarModoSimulado({ ...ADM, modo_simulado: true }), { modo_simulado: true });
});

test("Req 44.9, 44.11: toda operação do Console_Admin recusa quem não é Administrador com 403 ACESSO_NEGADO", async () => {
  const api = novaApi();
  const chamadas = [
    () => api.obterConfigAgente({ papel: "seller", id: "amigao" }),
    () => api.atualizarConfigAgente({ papel: "seller", id: "amigao", conteudo: {} }),
    () => api.obterConfigEfetiva({ papel: "seller", id: "amigao" }),
    () => api.listarVersoesConfig({ papel: "seller", id: "amigao" }),
    () => api.reverterConfigAgente({ papel: "seller", id: "amigao", versao: 1 }),
    () => api.listarPerfisLlm({ papel: "seller" }),
    () => api.criarPerfilLlm({ papel: "seller", perfil: { id: "x", provedor: "simulado", local: true } }),
    () => api.atualizarPerfilLlm({ papel: "seller", id: "simulado-padrao", perfil: {} }),
    () => api.testarPerfilLlm({ papel: "seller", id: "simulado-padrao" }),
    () => api.alternarModoSimulado({ modo_simulado: false }),
    () => api.consultarOrcamentoLlm({}),
    () => api.consultarMetricas({ papel: "seller" }),
  ];
  for (const c of chamadas) {
    const e = await erroDe(c());
    assert.equal(e.status, 403);
    assert.equal(e.codigo, "ACESSO_NEGADO");
  }
});

test("seller na tela: nenhuma chamada administrativa e o estado de acesso negado", async () => {
  const chamadas = [];
  const espiao = new Proxy(novaApi(), { get: (alvo, nome) => (typeof alvo[nome] === "function" ? (...a) => (chamadas.push(nome), alvo[nome](...a)) : alvo[nome]) });
  const dados = await carregarConfig({ api: espiao, admin: false, sellerId: SELLER });
  assert.deepEqual(chamadas, []);
  const html = htmlDe(conteudoConfig(dados));
  assert.match(html, /data-estado-tela="acesso-negado"/);
  assert.ok(html.includes(t.acesso_negado));
});

// ---- Tela: estrutura, ID-20, segredos, orçamento e uso ----

test("ID-20: Modo simulado mostra 'ligado' com o selo, e a legenda da tabela não repete o título", async () => {
  const { html } = await tela();
  assert.match(html, /<dd data-modo-simulado="ligado">ligado <span class="selo/);
  assert.ok(html.includes(`<h2 id="secao-agentes">${t.agentes}</h2>`));
  assert.ok(html.includes(`<caption class="tabela__legenda">${t.legenda_agentes}</caption>`));
  assert.notEqual(t.legenda_agentes, t.agentes);
  assert.equal(t.somente_leitura, undefined, "o aviso de somente leitura saiu: a tela edita");
});

test("Req 34.9: o aviso de 80% aparece só com `alerta = true`, com o percentual recebido", async () => {
  const { html } = await tela();
  assert.ok(html.includes('data-aviso="orcamento"'));
  assert.ok(html.includes(t.orcamento.alerta("82,5%", "mensal")));
  assert.ok(html.includes(t.orcamento.consumo("165.000", "200.000", "tokens")));
  const api = novaApi();
  const original = api.consultarOrcamentoLlm;
  api.consultarOrcamentoLlm = async (o) => ({ ...(await original(o)), alerta: false });
  assert.ok(!(await tela(api)).html.includes('data-aviso="orcamento"'));
});

test("Req 34.10: uso por agente e modelo com tokens, custo, reserva e latência como a API manda", async () => {
  const { html } = await tela();
  assert.ok(html.includes('id="tabela-uso"'));
  for (const trecho of ["61.000", "R$ 0,00", "3,0%", "120 ms", t.uso.sem_base]) assert.ok(html.includes(trecho), trecho);
  assert.equal(textoDaTaxa({ valor: null, motivo: "sem_base" }), t.uso.sem_base);
  assert.equal(textoDaTaxa({ valor: 0.125, motivo: null }), "12,5%");
});

test("Req 32.7: perfis com nome do segredo, presença, ausência e transferência internacional; nenhum campo de chave", async () => {
  const { html } = await tela();
  for (const trecho of ["OPENAI_API_KEY", t.perfis.ausente, "AWS_BEDROCK_CREDENCIAL", t.perfis.presente, t.perfis.transferencia, t.perfis.indisponivel, t.perfis.sem_segredo]) assert.ok(html.includes(trecho), trecho);
  const formulario = paraHtml(conteudoConfig((await tela()).dados, { perfil: "novo" }).find((n) => htmlDe(n).includes('id="form-perfil"')));
  assert.ok(!/type="password"|name="(api_key|chave|valor_segredo)"/.test(formulario));
  assert.match(formulario, /name="segredo_ref"/);
});

test("Req 29.12: a configuração efetiva mostra caminho, valor e origem na ordem recebida", () => {
  const efetiva = { agente_id: "amigao", versao: 3, campos: [{ caminho: "llm.temperatura", valor: 0.2, origem: "global" }, { caminho: "limites.amostra_minima", valor: 30, origem: "agente" }, { caminho: "llm.perfil", valor: "simulado-reserva", origem: "subagente" }] };
  const h = paraHtml(tabelaEfetiva({ idTabela: "x", legenda: "x", efetiva }));
  const linhas = [...h.matchAll(/<tr role="row" data-linha="([^"]+)">(.*?)<\/tr>/g)].map((m) => [m[1], m[2].replace(/<[^>]+>/g, "|").split("|").filter(Boolean)]);
  assert.deepEqual(linhas, [
    ["llm.temperatura", ["llm.temperatura", "0,2", "Global"]],
    ["limites.amostra_minima", ["limites.amostra_minima", "30", "agente"]],
    ["llm.perfil", ["llm.perfil", "simulado-reserva", "subagente"]],
  ]);
});

test("Req 44.6, 44.7: versões com data, responsável, impressão e diff; restaurar só nas que não são a ativa", async () => {
  const { html } = await tela();
  assert.ok(html.includes(t.versao.meta("15/10/2018 12:00", "admin:demo")));
  assert.match(html, /<tr role="row" data-linha="frete\.sinal_pesa_pct"><th[^>]*>frete\.sinal_pesa_pct<\/th><td[^>]*>25<\/td><td[^>]*>20<\/td><\/tr>/);
  assert.ok(!html.includes('id="reverter-2"') && html.includes('id="reverter-1"'));
  assert.ok(html.includes(t.versao.restaurar(1)));
});

test("Subagente_IA ganha modelo de IA e reserva próprios no formulário (Req 44.2); SQL e REGRA não", async () => {
  const { html } = await tela(novaApi(), "reviews_alertas");
  assert.ok(html.includes('data-subagente="classificador"') && html.includes('data-subagente="redator_review"'));
  assert.ok(html.includes('name="subagentes.classificador.llm.perfil"'));
  assert.ok(!html.includes('data-subagente="detector_atraso"') && !html.includes('data-subagente="mascarador_pii"'));
});

// ---- Formulário: corpo do PUT ----

test("formulário: desligar o agente grava `habilitado = false`; vazio herda e sai do nível (Req 29.3, 44.4)", async () => {
  const { dados } = await tela();
  const conteudo = dados.configs.amigao.conteudo;
  const campos = camposDaEdicao({ item: "amigao", conteudo, efetivaGlobal: dados.efetivas.global, efetivaAgente: dados.efetivas.amigao });
  const v = valoresIniciais(campos);
  assert.equal(v["llm.perfil"], HERDAR);
  assert.equal(v["llm.temperatura"], "");
  const desligado = montarConteudo(conteudo, campos, { ...v, habilitado: false });
  assert.equal(desligado.conteudo.habilitado, false);
  const trocado = montarConteudo(conteudo, campos, { ...v, "llm.perfil": "simulado-reserva", "llm.temperatura": "0,3", "subagentes.explicador_amigao.llm.perfil": "ollama-local" });
  assert.deepEqual(trocado.conteudo.llm, { perfil: "simulado-reserva", temperatura: 0.3 });
  assert.deepEqual(trocado.conteudo.subagentes.explicador_amigao, { tipo: "subagente_ia", llm: { perfil: "ollama-local" } });
  const campos2 = camposDaEdicao({ item: "amigao", conteudo: trocado.conteudo, efetivaGlobal: dados.efetivas.global, efetivaAgente: dados.efetivas.amigao });
  const volta = montarConteudo(trocado.conteudo, campos2, { ...valoresIniciais(campos2), "llm.perfil": HERDAR, "llm.temperatura": "", "subagentes.explicador_amigao.llm.perfil": HERDAR });
  assert.equal(volta.conteudo.llm, undefined, "bloco vazio sai");
  assert.deepEqual(volta.conteudo.subagentes.explicador_amigao, { tipo: "subagente_ia" }, "o bloco do subagente fica com o tipo");
  assert.deepEqual(montarConteudo(conteudo, campos, { ...v, "llm.temperatura": "abc" }).erros, [{ campo: "llm.temperatura", motivo: "numero_invalido" }]);
});

test("Feature: olist-ai-agents-marketplace, Property 36: o formulário sem mudança devolve o mesmo conteúdo (sem versão nova) (100+ execuções)", () => {
  const efetivaGlobal = { campos: [{ caminho: "habilitado", valor: true, origem: "global" }, { caminho: "llm.perfil", valor: "simulado-padrao", origem: "global" }, { caminho: "llm.fallback", valor: ["simulado-reserva"], origem: "global" }, { caminho: "llm.temperatura", valor: 0.2, origem: "global" }] };
  const opcional = (arb) => fc.option(arb, { nil: undefined });
  const perfil = fc.constantFrom("simulado-padrao", "simulado-reserva", "ollama-local");
  fc.assert(
    fc.property(
      opcional(fc.boolean()),
      opcional(perfil),
      opcional(fc.uniqueArray(perfil, { maxLength: 3 })),
      opcional(fc.double({ min: 0, max: 2, noNaN: true })),
      opcional(fc.integer({ min: 1, max: 100000 })),
      opcional(fc.integer({ min: 1, max: 500 })),
      opcional(perfil),
      (habilitado, p, fallback, temperatura, maxTokens, amostra, perfilSub) => {
        const conteudo = { versao_esquema: 1, agente: "amigao", tipo: "agente", frete: { sinal_pesa_pct: 20 }, subagentes: { normalizador: { tipo: "subagente_regra" }, explicador_amigao: { tipo: "subagente_ia", ...(perfilSub ? { llm: { perfil: perfilSub } } : {}) } } };
        if (habilitado !== undefined) conteudo.habilitado = habilitado;
        const llm = { ...(p ? { perfil: p } : {}), ...(fallback ? { fallback } : {}), ...(temperatura !== undefined ? { temperatura } : {}), ...(maxTokens ? { max_tokens: maxTokens } : {}) };
        if (Object.keys(llm).length) conteudo.llm = llm;
        if (amostra) conteudo.limites = { amostra_minima: amostra };
        const efetivaAgente = { campos: camposEfetivos({ global: { llm: { perfil: "simulado-padrao", fallback: ["simulado-reserva"] } }, amigao: conteudo }, "amigao") };
        const campos = camposDaEdicao({ item: "amigao", conteudo, efetivaGlobal, efetivaAgente });
        const r = montarConteudo(conteudo, campos, valoresIniciais(campos));
        assert.deepEqual(r.erros, []);
        assert.deepEqual(r.conteudo, conteudo);
      },
    ),
    RUNS,
  );
});

test("Perfil_LLM: corpo do cadastro e da edição sem nulos inventados; edição mantém `ativo` e `parametros` (ADM-P8)", () => {
  assert.deepEqual(entradaDoPerfil({ id: " novo ", provedor: "ollama", modelo: "llama3", endpoint: "", segredo_ref: "", local: true, regiao_processamento: "" }), { id: "novo", provedor: "ollama", modelo: "llama3", endpoint: null, segredo_ref: null, local: true, regiao_processamento: null, parametros: null, ativo: false });
  const existente = { id: "simulado-padrao", provedor: "simulado", parametros: { temperatura: 0.1 }, ativo: true };
  assert.deepEqual(entradaDoPerfil({ id: "outro", provedor: "simulado", local: true }, existente).id, "simulado-padrao", "o id do perfil editado não muda");
  assert.equal(entradaDoPerfil({ provedor: "simulado", local: true }, existente).ativo, true);
  const visto = { id: "x", provedor: "simulado", modelo: null, endpoint: null, segredo_ref: null, segredo_presente: true, local: true, regiao_processamento: null, transferencia_internacional: false, parametros: {}, ativo: false, disponibilidade: "disponivel", ultimo_teste: null };
  assert.deepEqual(chaves(entradaParaAtivar(visto, true)), ["ativo", "endpoint", "id", "local", "modelo", "parametros", "provedor", "regiao_processamento", "segredo_ref"]);
});

// ---- 422: campo e motivo (Req 44.8) ----

test("nome do controle: `perfis[i].campo` e `llm.fallback[i]` viram o name do formulário (ADM-P10)", () => {
  assert.equal(nomeDoControle("perfis[5].segredo_ref"), "segredo_ref");
  assert.equal(nomeDoControle("perfis[12].modelo"), "modelo");
  assert.equal(nomeDoControle("llm.fallback[0]"), "llm.fallback");
  assert.equal(nomeDoControle("subagentes.redator_review.llm.perfil"), "subagentes.redator_review.llm.perfil");
  assert.equal(mensagemDoMotivo("motivo_que_nao_existe"), ERROS.CONFIG_INVALIDA);
});

test("Feature: olist-ai-agents-marketplace, Property 34: configuração inválida dá 422 com campo e motivo, e a tela mostra todo detalhe (100+ execuções)", async () => {
  const api = novaApi();
  const base = (await api.obterConfigAgente({ ...ADM, id: "amigao" })).conteudo;
  const invalidas = fc.oneof(
    fc.double({ min: 2.0001, max: 1e6, noNaN: true }).map((v) => [{ llm: { temperatura: v } }, "llm.temperatura", "fora_do_intervalo"]),
    fc.integer({ min: -1000, max: 0 }).map((v) => [{ limites: { amostra_minima: v } }, "limites.amostra_minima", "limiar_invalido"]),
    fc.constantFrom("normalizador", "benchmark_preco", "estimador_frete").map((n) => [{ subagentes: { ...base.subagentes, [n]: { tipo: base.subagentes[n].tipo, llm: { perfil: "simulado-padrao" } } } }, `subagentes.${n}.llm`, "llm_nao_permitido"]),
    fc.stringMatching(/^[A-Za-z0-9]{24,30}$/).map((s) => [{ frete: { sinal_pesa_pct: 20, nota: `sk-${s}` } }, "frete.nota", "segredo_em_configuracao"]),
    fc.constantFrom("nao-existe", "perfil-x").map((p) => [{ llm: { perfil: p } }, "llm.perfil", "perfil_inexistente"]),
  );
  const ativa = (await api.obterConfigAgente({ ...ADM, id: "amigao" })).versao;
  await fc.assert(
    fc.asyncProperty(invalidas, async ([mudanca, campo, motivo]) => {
      const e = await erroDe(api.atualizarConfigAgente({ ...ADM, id: "amigao", conteudo: { ...structuredClone(base), ...mudanca } }));
      assert.equal(e.status, 422);
      assert.equal(e.codigo, motivo === "llm_nao_permitido" ? "LLM_NAO_PERMITIDO" : "CONFIG_INVALIDA");
      assert.ok(e.detalhes.some((d) => d.campo === campo && d.motivo === motivo), JSON.stringify(e.detalhes));
      const { doCampo, gerais } = separarErros(e.detalhes, ["llm.temperatura", "limites.amostra_minima", "llm.perfil"]);
      assert.equal(doCampo.length + gerais.length, e.detalhes.length, "nenhum detalhe some");
      for (const x of [...doCampo, ...gerais]) assert.ok(x.mensagem.length > 0);
      assert.equal((await api.obterConfigAgente({ ...ADM, id: "amigao" })).versao, ativa, "a versão ativa se mantém");
    }),
    RUNS,
  );
});

test("422 do perfil no caminho do arquivo: provedor fora da lista, campos obrigatórios, chave no nome e duplicado", async () => {
  const api = novaApi();
  let e = await erroDe(api.criarPerfilLlm({ ...ADM, perfil: { id: "x", provedor: "outro", local: false, regiao_processamento: "br" } }));
  assert.deepEqual([e.status, e.codigo, e.detalhes], [422, "CONFIG_INVALIDA", [{ campo: "perfis[5].provedor", motivo: "provedor_nao_suportado" }]]);
  e = await erroDe(api.criarPerfilLlm({ ...ADM, perfil: { id: "y", provedor: "openai", local: false } }));
  assert.deepEqual(e.detalhes.map((d) => d.campo).sort(), ["perfis[5].modelo", "perfis[5].regiao_processamento", "perfis[5].segredo_ref"]);
  e = await erroDe(api.criarPerfilLlm({ ...ADM, perfil: { id: "z", provedor: "openai", modelo: "m", local: false, regiao_processamento: "br", segredo_ref: "AKIAABCDEFGHIJKLMNOP" } }));
  assert.ok(e.detalhes.some((d) => d.campo === "perfis[5].segredo_ref" && d.motivo === "segredo_em_configuracao"));
  e = await erroDe(api.criarPerfilLlm({ ...ADM, perfil: { id: "simulado-padrao", provedor: "simulado", local: true, regiao_processamento: "br" } }));
  assert.deepEqual(e.detalhes, [{ campo: "id", motivo: "perfil_duplicado" }]);
  e = await erroDe(api.criarPerfilLlm({ ...ADM, perfil: { id: "w", provedor: "simulado", local: true, api_key: "qualquer" } }));
  assert.deepEqual([e.status, e.codigo], [400, "REQUISICAO_INVALIDA"], "campo extra é erro de forma");
  assert.ok(!JSON.stringify(e).includes("qualquer"), "sem eco do valor");
  const igual = await api.criarPerfilLlm({ ...ADM, perfil: { id: "simulado-padrao", provedor: "simulado", local: true } });
  assert.equal(igual.id, "simulado-padrao", "mesmo id e mesmo conteúdo devolve o existente (ADM-P15)");
  e = await erroDe(api.atualizarPerfilLlm({ ...ADM, id: "simulado-padrao", perfil: { id: "outro", provedor: "simulado", local: true } }));
  assert.deepEqual(e.detalhes, [{ campo: "id", motivo: "id_divergente" }]);
});

// ---- Perfis: ativação, teste e Modo_Simulado ----

test("Req 34.6, 32.6: ativação impedida por segredo ausente e por teste falho; a falha fica no último teste", async () => {
  const api = novaApi();
  const perfis = async () => Object.fromEntries((await api.listarPerfisLlm(ADM)).itens.map((p) => [p.id, p]));
  let e = await erroDe(api.atualizarPerfilLlm({ ...ADM, id: "openai-gpt", perfil: entradaParaAtivar((await perfis())["openai-gpt"], true) }));
  assert.deepEqual([e.codigo, e.detalhes], ["PERFIL_INDISPONIVEL", [{ campo: "segredo_ref", motivo: "segredo_ausente" }]]);
  e = await erroDe(api.atualizarPerfilLlm({ ...ADM, id: "bedrock-claude", perfil: entradaParaAtivar((await perfis())["bedrock-claude"], true) }));
  assert.deepEqual([e.codigo, e.detalhes], ["CONFIG_INVALIDA", [{ campo: "ativo", motivo: "teste_conexao_falhou" }]]);
  const depois = (await perfis())["bedrock-claude"];
  assert.equal(depois.ativo, false);
  assert.deepEqual(depois.ultimo_teste, { ok: false, latencia_ms: null, motivo: "teste_indisponivel", ts: "2018-10-17T12:00:00+00:00" });
  const teste = await api.testarPerfilLlm({ ...ADM, id: "openai-gpt" });
  assert.deepEqual([teste.ok, teste.motivo], [false, "segredo_ausente"]);
});

test("Req 36.4, 44.5: Modo_Simulado não desliga sem perfil real ativo (422) e desliga com um, mudando o contexto", async () => {
  const api = novaApi();
  const e = await erroDe(api.alternarModoSimulado({ ...ADM, modo_simulado: false }));
  assert.deepEqual([e.status, e.codigo, e.detalhes], [422, "CONFIG_INVALIDA", [{ campo: "modo_simulado", motivo: "sem_perfil_real_ativo" }]]);
  assert.equal((await api.obterContexto({ sellerId: SELLER })).modo_simulado, true);
  assert.equal(mensagemDoMotivo("sem_perfil_real_ativo"), t.modo.sem_perfil_real);
  // Com um teste aprovado injetado (o real é a tarefa 23.2), o perfil ativa e o modo desliga.
  const comTeste = novaApi({ testarConexao: () => ({ ok: true, latencia_ms: 42, motivo: null }) });
  const bedrock = (await comTeste.listarPerfisLlm(ADM)).itens.find((p) => p.id === "bedrock-claude");
  const ativado = await comTeste.atualizarPerfilLlm({ ...ADM, id: "bedrock-claude", perfil: entradaParaAtivar(bedrock, true) });
  assert.deepEqual([ativado.ativo, ativado.ultimo_teste.latencia_ms], [true, 42]);
  assert.deepEqual(await comTeste.alternarModoSimulado({ ...ADM, modo_simulado: false }), { modo_simulado: false });
  assert.equal((await comTeste.obterContexto({ sellerId: SELLER })).modo_simulado, false);
  const { html } = await tela(comTeste);
  assert.match(html, /<dd data-modo-simulado="desligado">desligado<\/dd>/);
  assert.ok(html.includes(t.modo.ligar));
  const e2 = await erroDe(comTeste.alternarModoSimulado({ ...ADM, modo_simulado: "false" }));
  assert.equal(e2.codigo, "REQUISICAO_INVALIDA");
});

test("Req 29.9, 29.10: desligar um agente no Console muda o contexto e o Início que as telas recebem", async () => {
  const api = novaApi();
  const conteudo = { ...(await api.obterConfigAgente({ ...ADM, id: "mercado" })).conteudo, habilitado: false };
  const r = await api.atualizarConfigAgente({ ...ADM, id: "mercado", conteudo });
  assert.equal(r.versao, 3);
  const ctx = await api.obterContexto({ sellerId: SELLER });
  assert.equal(ctx.agentes.find((a) => a.agente === "mercado").habilitado, false);
  const { html } = await tela(api);
  assert.match(html, /<tr role="row" data-linha="mercado">.*?desligado/);
});

test("rollback: versão nova com o conteúdo escolhido, idempotente quando já é o ativo, 404 para versão que o item não teve", async () => {
  const api = novaApi();
  const r = await api.reverterConfigAgente({ ...ADM, id: "amigao", versao: 1 });
  assert.equal(r.versao, 3);
  assert.deepEqual(r.conteudo.frete, { sinal_pesa_pct: 25 });
  assert.equal((await api.reverterConfigAgente({ ...ADM, id: "amigao", versao: 1 })).versao, 3, "idempotente");
  assert.equal((await erroDe(api.reverterConfigAgente({ ...ADM, id: "mercado", versao: 2 }))).status, 404, "o Mercado não teve a versão 2");
  assert.equal((await erroDe(api.reverterConfigAgente({ ...ADM, id: "amigao", versao: "1" }))).codigo, "REQUISICAO_INVALIDA");
  assert.equal((await erroDe(api.obterConfigAgente({ ...ADM, id: "explicador_amigao" }))).status, 404, "subagente não tem rota de config (ADM-P14)");
  assert.equal((await api.obterConfigEfetiva({ ...ADM, id: "explicador_amigao" })).agente_id, "explicador_amigao");
});

test("Feature: olist-ai-agents-marketplace, Property 36: sequência de alterações, rollbacks e submissões inválidas (simulação, 100+ execuções)", async () => {
  const passo = fc.oneof(
    fc.double({ min: 0, max: 2, noNaN: true }).map((v) => ({ tipo: "edita", v: Math.round(v * 100) / 100 })),
    fc.double({ min: 2.5, max: 10, noNaN: true }).map((v) => ({ tipo: "invalida", v })),
    fc.nat({ max: 20 }).map((i) => ({ tipo: "rollback", i })),
  );
  await fc.assert(
    fc.asyncProperty(fc.array(passo, { maxLength: 8 }), async (passos) => {
      const api = novaApi();
      const ativa = async () => api.obterConfigAgente({ ...ADM, id: "amigao" });
      for (const p of passos) {
        const antes = await ativa();
        const { versoes } = await api.listarVersoesConfig({ ...ADM, id: "amigao" });
        const maior = Math.max(...versoes.map((v) => v.versao));
        if (p.tipo === "invalida") {
          await erroDe(api.atualizarConfigAgente({ ...ADM, id: "amigao", conteudo: { ...antes.conteudo, llm: { temperatura: p.v } } }));
          assert.equal((await ativa()).versao, antes.versao);
        } else if (p.tipo === "edita") {
          const conteudo = { ...antes.conteudo, llm: { temperatura: p.v } };
          const r = await api.atualizarConfigAgente({ ...ADM, id: "amigao", conteudo });
          const mudou = JSON.stringify(antes.conteudo.llm ?? null) !== JSON.stringify(conteudo.llm);
          assert.equal(r.versao, mudou ? maior + 1 : antes.versao);
        } else {
          const alvo = versoes[p.i % versoes.length];
          const doAlvo = (await api.listarVersoesConfig({ ...ADM, id: "amigao" })).versoes.find((v) => v.versao === alvo.versao);
          const r = await api.reverterConfigAgente({ ...ADM, id: "amigao", versao: alvo.versao });
          assert.equal(r.versao, doAlvo.hash === versoes[0].hash ? antes.versao : maior + 1);
          const { versoes: depois } = await api.listarVersoesConfig({ ...ADM, id: "amigao" });
          assert.equal(depois[0].hash, doAlvo.hash, "o conteúdo ativo é o da versão escolhida");
        }
      }
      const { versoes } = await api.listarVersoesConfig({ ...ADM, id: "amigao" });
      const numeros = versoes.map((v) => v.versao);
      assert.deepEqual(numeros, [...numeros].sort((a, b) => b - a), "da mais recente para a mais antiga");
      assert.equal(new Set(numeros).size, numeros.length);
    }),
    RUNS,
  );
});

test("diff campo a campo, ordenado, com campo novo e removido como nulo", () => {
  assert.deepEqual(diferencas({ a: 1, b: { c: 2 } }, { b: { c: 3, d: [1] } }), [
    { caminho: "a", anterior: 1, novo: null },
    { caminho: "b.c", anterior: 2, novo: 3 },
    { caminho: "b.d", anterior: null, novo: [1] },
  ]);
});

test("Feature: olist-ai-agents-marketplace, Property 35: valor do nível mais específico e origem informada (simulação e tela, 100+ execuções)", () => {
  const folha = fc.oneof(fc.integer({ min: 0, max: 100 }), fc.boolean(), fc.constantFrom("a", "b"));
  const nivel = fc.record({ temperatura: fc.option(folha, { nil: undefined }), max_tokens: fc.option(folha, { nil: undefined }), amostra: fc.option(folha, { nil: undefined }) });
  const doc = (n) => {
    const llm = Object.fromEntries(Object.entries({ temperatura: n.temperatura, max_tokens: n.max_tokens }).filter(([, v]) => v !== undefined));
    return { ...(Object.keys(llm).length ? { llm } : {}), ...(n.amostra !== undefined ? { limites: { amostra_minima: n.amostra } } : {}) };
  };
  fc.assert(
    fc.property(nivel, nivel, nivel, (g, a, s) => {
      const conjunto = { global: { ...doc(g), ia_habilitada: true }, amigao: { agente: "amigao", tipo: "agente", ...doc(a), subagentes: { explicador_amigao: { tipo: "subagente_ia", ...doc(s) } } } };
      const campos = camposEfetivos(conjunto, "explicador_amigao");
      for (const [caminho, chave] of [["llm.temperatura", "temperatura"], ["llm.max_tokens", "max_tokens"], ["limites.amostra_minima", "amostra"]]) {
        const esperado = s[chave] !== undefined ? ["subagente", s[chave]] : a[chave] !== undefined ? ["agente", a[chave]] : g[chave] !== undefined ? ["global", g[chave]] : null;
        const achado = campos.find((c) => c.caminho === caminho);
        assert.deepEqual(achado ? [achado.origem, achado.valor] : null, esperado, caminho);
      }
      assert.ok(!campos.some((c) => c.caminho === "ia_habilitada"), "ia_habilitada não desce da Global");
      const h = paraHtml(tabelaEfetiva({ idTabela: "x", legenda: "x", efetiva: { campos } }));
      for (const c of campos) assert.ok(h.includes(`data-linha="${c.caminho}"`) && h.includes(`>${t.origem[c.origem]}</td>`));
    }),
    RUNS,
  );
});

test("subagente SQL ou REGRA não recebe bloco de IA na efetiva (Req 29.4)", () => {
  const conjunto = { global: { llm: { perfil: "simulado-padrao" }, limites: { amostra_minima: 30 } }, amigao: { agente: "amigao", tipo: "agente", subagentes: { benchmark_preco: { tipo: "subagente_sql" } } } };
  const campos = camposEfetivos(conjunto, "benchmark_preco");
  assert.ok(!campos.some((c) => c.caminho.startsWith("llm.")));
  assert.ok(campos.some((c) => c.caminho === "limites.amostra_minima"));
  assert.deepEqual(validarConfiguracao("amigao", { ...conjunto.amigao, subagentes: { benchmark_preco: { tipo: "subagente_sql", prompt: { id: "x" } } } }, conjunto), [{ campo: "subagentes.benchmark_preco.prompt", motivo: "llm_nao_permitido" }]);
});

// ---- Segredos e texto da API ----

test("Feature: olist-ai-agents-marketplace, Property 44: a tabela de perfis mostra só o nome e a presença do segredo, nunca outro campo recebido (100+ execuções)", () => {
  const segredo = fc.stringMatching(/^[A-Za-z0-9]{16,40}$/).map((s) => `valor-secreto-${s}`);
  const nome = fc.stringMatching(/^[A-Z][A-Z0-9_]{1,20}$/);
  fc.assert(
    fc.property(segredo, fc.option(nome, { nil: null }), fc.boolean(), fc.constantFrom("api_key", "token", "chave", "senha", "credencial"), (valor, ref, presente, campoExtra) => {
      const perfil = { id: "perfil-x", provedor: "openai", modelo: "m", endpoint: null, segredo_ref: ref, segredo_presente: ref === null ? true : presente, local: false, regiao_processamento: "br", transferencia_internacional: false, parametros: { [campoExtra]: valor }, ativo: false, disponibilidade: presente ? "disponivel" : "indisponivel", ultimo_teste: null, [campoExtra]: valor };
      const h = paraHtml(tabelaDePerfis({ perfis: [perfil] }));
      assert.ok(!h.includes(valor), "o valor nunca aparece");
      if (ref) {
        assert.ok(h.includes(`<code>${ref}</code>`));
        assert.ok(h.includes(presente ? t.perfis.presente : t.perfis.ausente));
      } else assert.ok(h.includes(t.perfis.sem_segredo));
    }),
    RUNS,
  );
});

test("tarefa 22.2 (propriedade do Painel, sem número na spec): texto da API na tela vira texto, nunca marcação (100+ execuções)", () => {
  fc.assert(
    fc.property(fc.string({ maxLength: 40 }), fc.string({ maxLength: 40 }), (a, b) => {
      const versoes = [
        { versao: 2, ts: "2018-10-15T12:00:00+00:00", responsavel: `<b>${a}</b>`, hash: b, diff: [{ caminho: `<i>${a}</i>`, anterior: `<script>${b}</script>`, novo: null }] },
        { versao: 1, ts: "2018-10-01T12:00:00+00:00", responsavel: "admin:demo", hash: "h", diff: [] },
      ];
      const efetiva = { campos: [{ caminho: `<img src=x>${a}`, valor: `<b>${b}</b>`, origem: "global" }] };
      const h = htmlDe([historicoDeVersoes({ versoes, versaoAtiva: 2 }), tabelaEfetiva({ idTabela: "x", legenda: "x", efetiva })]);
      assert.ok(!/<(b|i|script|img)[\s>]/.test(h), "nenhuma marcação vinda da API");
      assert.ok(h.includes("&lt;script&gt;"));
    }),
    RUNS,
  );
});

test("Feature: olist-frontend-identidade-visual, Property F13: valor de configuração nunca vira texto técnico (100+ execuções)", () => {
  const valor = fc.anything({ maxDepth: 2, key: fc.constantFrom("a", "b", "perfil"), values: [fc.double(), fc.integer(), fc.boolean(), fc.constant(null), fc.constant(undefined), fc.constantFrom("simulado-padrao", "pt-BR")] });
  fc.assert(
    fc.property(valor, (v) => {
      const s = textoDoValor(v);
      assert.equal(typeof s, "string");
      assert.ok(!/NaN|undefined|Infinity|\[object|Invalid/.test(s), s);
    }),
    RUNS,
  );
  assert.equal(textoDoValor(0.675), "0,675");
  assert.equal(textoDoValor(200000), "200.000");
  assert.equal(textoDoValor([]), t.lista_vazia);
  assert.equal(textoDoValor(true), t.sim);
});

test("itens da configuração: Global e os quatro agentes, com os nomes fixos (FE Req 22.1)", async () => {
  assert.deepEqual([...ITENS_CONFIG], ["global", "amigao", "reviews_alertas", "mercado", "reativacao"]);
  const { html } = await tela();
  for (const nome of ["Global", "Amigão", "Reviews + Alertas", "Olist Plus · Mercado", "Olist Plus · Reativação"]) assert.ok(html.includes(`>${nome}</option>`), nome);
});

test("cenário erro: a tela falha com 500 e mostra o estado de erro (a leitura do Console falha)", async () => {
  const api = novaApi({ cenario: "erro" });
  const e = await erroDe(carregarConfig({ api, admin: true, sellerId: SELLER }));
  assert.equal(e.codigo, "ERRO_INTERNO");
});

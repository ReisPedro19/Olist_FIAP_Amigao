// Testes da tarefa principal 23.3 (Req 45.9, 46.11, 46.12, 46.14; ADR-002 emenda de 2026-12-02; ADR-004).
// `api-real.js` contra servidores HTTP falsos em 127.0.0.1 (porta livre, sem rede externa e sem credenciais).
// Paridade: a mesma API simulada responde direto e atrás das rotas do contrato, e as duas leituras têm de ser iguais.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { OPERACOES, conferirContrato, modoDaPagina } from "../../Prototipo/api.js";
import { CODIGOS_DO_CONTRATO, EVENTOS_DO_STREAM, criarApiReal, lerQuadroSse } from "../../Prototipo/api-real.js";
import { ErroDaApi, criarApiSimulada } from "../../Prototipo/api-simulada.js";
import { prepararApiReal } from "../../Prototipo/app.js";
import { criarControladorDeAcoes } from "../../Prototipo/components/acoes.js";
import { ERROS } from "../../Prototipo/i18n/pt-BR.js";
import { criarEstado } from "../../Prototipo/state.js";
import { abrirSse, iniciarServidorHttp, json, quadroSse, rotasDaSimulada, rotasDoContrato } from "./api-falsa-http.mjs";

const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const CONTRATO = rotasDoContrato(readFileSync(new URL("../../contratos/openapi.yaml", import.meta.url), "utf8"));
const SELLER = DADOS.personas.find((p) => p.assinante_olist_plus).seller_id;
const RELOGIO = () => `${DADOS.meta.data_referencia}T12:00:00+00:00`;
const semEspera = () => Promise.resolve();
const novaSimulada = () => {
  let seq = 0;
  return criarApiSimulada({ dados: DADOS, relogio: RELOGIO, gerarCorrelacao: () => `c-par-${++seq}`, agendaChat: semEspera });
};
const RUNS = { numRuns: 100 };
const esperarAte = async (condicao, ms = 2000) => {
  const fim = Date.now() + ms;
  while (!condicao()) {
    if (Date.now() > fim) throw new Error("tempo de espera do teste esgotado");
    await new Promise((r) => setTimeout(r, 2));
  }
};

/** Resultado normalizado de uma chamada: o valor, ou os campos do erro padronizado. */
async function resultado(fn) {
  try {
    return { ok: await fn() };
  } catch (e) {
    return { erro: { classe: e?.constructor?.name, status: e?.status, codigo: e?.codigo, mensagem: e?.message, correlacao: e?.correlacao, detalhes: e?.detalhes } };
  }
}

/**
 * Roteiro que passa por todas as operações, com sucesso e com erro. `api` é a simulada direta ou a real. Os argumentos
 * são os mesmos nos dois casos; o `papel` só vale para a simulada direta, a real o descarta.
 */
async function roteiro(api, papel) {
  const saida = [];
  const passo = async (rotulo, fn) => {
    const r = await resultado(fn);
    saida.push([rotulo, r]);
    return r.ok;
  };
  await passo("sellers", () => api.listarSellers());
  await passo("sessao", () => api.obterSessao({ papel, sellerId: SELLER }));
  await passo("contexto", () => api.obterContexto({ sellerId: SELLER }));
  await passo("contexto 404", () => api.obterContexto({ sellerId: "seller_999" }));
  await passo("inicio", () => api.obterInicio({ sellerId: SELLER }));
  const categorias = await passo("categorias", () => api.listarCategorias());
  const formulario = { id_formulario: "0b6c4c3e-1d2a-4f8b-9c3d-5e6f7a8b9c0d", seller_id: SELLER, categoria: categorias.itens[0].valor, preco: 95, peso_g: 1200, altura_cm: 10, largura_cm: 30, comprimento_cm: 40, uf_vendedor: "SP", rascunho_cadastro_id: null };
  await passo("amigao", () => api.gerarAnaliseAmigao(formulario));
  await passo("amigao invalido", () => api.gerarAnaliseAmigao({ ...formulario, preco: -1, uf_vendedor: "XX" }));
  await passo("amigao 400", () => api.gerarAnaliseAmigao({}));
  const cards = await passo("cards", () => api.listarCards({ sellerId: SELLER }));
  await passo("cards amigao", () => api.listarCards({ sellerId: SELLER, agente: "amigao" }));
  const alvo = cards.itens.find((c) => c.acoes_permitidas.includes("ignorar_recomendacao")) ?? cards.itens.find((c) => c.acoes_permitidas.includes("ignorar"));
  await passo("card", () => api.obterCard(alvo.card_id));
  await passo("card 404", () => api.obterCard("card-que-nao-existe"));
  // Na página do Administrador, quem age é o Administrador, e o servidor recusa (ADR-004, seção 4; Req 2.5, 23.5).
  const ator = papel === "administrador" ? { usuario_id: "admin-demo", papel: "administrador" } : { usuario_id: `seller:${SELLER}`, papel: "seller" };
  const tipo = alvo.acoes_permitidas.includes("ignorar_recomendacao") ? "ignorar_recomendacao" : "ignorar";
  const pedido = { id_acao: "11111111-1111-4111-8111-111111111111", tipo, card_id: alvo.card_id, versao_card: alvo.versao_card, payload: { texto_editado: null, preco: null }, ator };
  const acao = await passo("acao", () => api.enviarAcao(pedido));
  await passo("acao repetida", () => api.enviarAcao(pedido));
  await passo("acao 409", () => api.enviarAcao({ ...pedido, id_acao: "22222222-2222-4222-8222-222222222222", versao_card: alvo.versao_card }));
  await passo("acao 403", () => api.enviarAcao({ ...pedido, id_acao: "33333333-3333-4333-8333-333333333333", ator: undefined }));
  await passo("reversao", () => api.reverterAcao(pedido.id_acao, { id_acao: "44444444-4444-4444-8444-444444444444", versao_card: acao?.card.versao_card ?? alvo.versao_card, ator }));
  const casos = await passo("casos", () => api.listarCasosReviews({ sellerId: SELLER }));
  await passo("casos alta", () => api.listarCasosReviews({ sellerId: SELLER, severidade: "alta" }));
  await passo("caso", () => api.obterCaso(casos.itens[0]?.corpo.caso_id ?? "x"));
  await passo("caso 404", () => api.obterCaso("caso-inexistente"));
  await passo("mercado", () => api.listarOportunidadesMercado({ sellerId: SELLER }));
  await passo("relatorio", () => api.obterRelatorioSemanal({ sellerId: SELLER }));
  const fila = await passo("fila", () => api.listarFilaReativacao({ sellerId: SELLER }));
  const pagina1 = await passo("fila excluidos p1", () => api.listarFilaReativacao({ sellerId: SELLER, status: "excluido", limite: 1 }));
  if (pagina1?.proximo_cursor) await passo("fila excluidos p2", () => api.listarFilaReativacao({ sellerId: SELLER, status: "excluido", limite: 1, cursor: pagina1.proximo_cursor }));
  await passo("fila 400", () => api.listarFilaReativacao({ sellerId: SELLER, limite: 0 }));
  await passo("resumo", () => api.obterResumoReativacao({ sellerId: SELLER }));
  const comCard = fila.itens.find((i) => i.card_id);
  if (comCard) await passo("mensagem", () => api.obterMensagemReativacao({ sellerId: SELLER, clientePseudo: comCard.cliente_pseudo }));
  await passo("mensagem 404", () => api.obterMensagemReativacao({ sellerId: SELLER, clientePseudo: "cp1_00000000000000000000000000000000" }));
  await passo("analise", () => api.listarAnaliseHumana({ papel }));
  await passo("analise pendente", () => api.listarAnaliseHumana({ papel, status: "pendente" }));
  await passo("decisao", () => api.decidirAnaliseHumana({ papel, id: "ah-001", decisao: "sem_acao" }));
  await passo("decisao repetida", () => api.decidirAnaliseHumana({ papel, id: "ah-001", decisao: "sem_acao" }));
  await passo("log", () => api.consultarLog({ papel, sellerId: SELLER }));
  await passo("log amigao", () => api.consultarLog({ papel, sellerId: SELLER, agente: "amigao", tipoEvento: "card.criado" }));
  const log1 = await passo("log p1", () => api.consultarLog({ papel, sellerId: SELLER, limite: 2 }));
  if (log1?.proximo_cursor) await passo("log p2", () => api.consultarLog({ papel, sellerId: SELLER, limite: 2, cursor: log1.proximo_cursor }));
  await passo("log periodo", () => api.consultarLog({ papel, sellerId: SELLER, periodo: DADOS.meta.data_referencia.slice(0, 7) }));
  await passo("log 400", () => api.consultarLog({ papel, sellerId: SELLER, periodo: "2018-13" }));
  // O Administrador sem `seller_id` lê o log de todos (contrato 1.16.0).
  if (papel === "administrador") await passo("log todos", () => api.consultarLog({ papel, limite: 100 }));
  await passo("metricas", () => api.consultarMetricas({ papel }));
  await passo("metricas 400", () => api.consultarMetricas({ papel, periodo: "2018-13" }));
  await passo("indicadores", () => api.consultarIndicadores({ papel }));
  await passo("indicadores mes", () => api.consultarIndicadores({ papel, periodo: DADOS.meta.data_referencia.slice(0, 7) }));
  await passo("indicadores 400", () => api.consultarIndicadores({ papel, periodo: "2018-13" }));
  await passo("pdca", () => api.listarPdca({ papel }));
  const config = await passo("config", () => api.obterConfigAgente({ papel, id: "amigao" }));
  await passo("config 404", () => api.obterConfigAgente({ papel, id: "inexistente" }));
  await passo("efetiva", () => api.obterConfigEfetiva({ papel, id: "amigao" }));
  await passo("versoes", () => api.listarVersoesConfig({ papel, id: "amigao" }));
  // Como seller, `config` é 403 e as chamadas seguintes também têm de ser 403 nos dois lados.
  const conteudo = config?.conteudo ?? {};
  await passo("config igual", () => api.atualizarConfigAgente({ papel, id: "amigao", conteudo }));
  await passo("config 422", () => api.atualizarConfigAgente({ papel, id: "amigao", conteudo: { ...conteudo, llm: { temperatura: 9 } } }));
  await passo("rollback", () => api.reverterConfigAgente({ papel, id: "amigao", versao: 1 }));
  const perfis = await passo("perfis", () => api.listarPerfisLlm({ papel }));
  await passo("perfil 400", () => api.criarPerfilLlm({ papel, perfil: {} }));
  await passo("perfil novo", () => api.criarPerfilLlm({ papel, perfil: { id: "local-teste", provedor: "simulado", local: true } }));
  const perfil = perfis?.itens.find((p) => p.provedor === "simulado") ?? { id: "simulado-padrao", provedor: "simulado", ativo: true };
  await passo("perfil teste", () => api.testarPerfilLlm({ papel, id: perfil.id }));
  await passo("perfil igual", () => api.atualizarPerfilLlm({ papel, id: perfil.id, perfil: { id: perfil.id, provedor: perfil.provedor, local: true, ativo: perfil.ativo } }));
  await passo("perfil 404", () => api.testarPerfilLlm({ papel, id: "inexistente" }));
  await passo("modo simulado", () => api.alternarModoSimulado({ papel, modo_simulado: true }));
  await passo("modo simulado 422", () => api.alternarModoSimulado({ papel, modo_simulado: false }));
  await passo("orcamento", () => api.consultarOrcamentoLlm({ papel }));
  for (const [agente, mensagem] of [["amigao", "mostre a análise"], ["reviews", "Como respondo?"], ["mercado", ""], ["inexistente", "oi"]]) {
    const eventos = [];
    const r = await resultado(() => api.conversarComAgente({ agente, sellerId: SELLER, mensagem }, { aoEvento: (e) => eventos.push(e) }));
    saida.push([`chat ${agente}`, { ...r, eventos }]);
  }
  return saida;
}

/** Sobe o servidor falso com uma simulada nova e devolve a real apontada para ele. */
async function montarReal(identidade, opcoes = {}) {
  const registro = [];
  const sim = novaSimulada();
  const srv = await iniciarServidorHttp(rotasDaSimulada(sim, { registro, ...opcoes }));
  const real = criarApiReal({ base: srv.origem, identidade: () => identidade, retryMinimoMs: 0, ...opcoes.real });
  return { sim, srv, real, registro };
}

test("as duas implementações têm exatamente as operações de OPERACOES (Req 45.9, 46.11)", () => {
  const real = conferirContrato(criarApiReal({ fetchImpl: async () => Promise.reject(new TypeError("sem rede")) }));
  const sim = conferirContrato(novaSimulada());
  const funcoes = (o) => Object.keys(o).filter((k) => typeof o[k] === "function").sort();
  assert.deepEqual(funcoes(real), [...OPERACOES].sort());
  for (const op of OPERACOES) assert.ok(funcoes(sim).includes(op), op);
});

/** O que atravessa a rede é JSON: campos `undefined` somem nos dois lados da comparação. */
const comoJson = (v) => (v === undefined ? v : JSON.parse(JSON.stringify(v)));

for (const [rotulo, administrador, papel] of [
  ["Administrador", true, "administrador"],
  ["seller", false, "seller"],
]) {
  test(`paridade como ${rotulo}: mesmas respostas, mesmos erros e mesmos eventos de chat que a simulada (Req 45.9, 46.11)`, async () => {
    const direta = await roteiro(novaSimulada(), papel);
    const { srv, real, registro } = await montarReal({ sellerId: SELLER, administrador });
    try {
      const chamadas = new Set();
      const espiao = new Proxy(real, { get: (alvo, nome) => (chamadas.add(nome), alvo[nome]) });
      const pelaRede = await roteiro(espiao, papel);
      assert.deepEqual(pelaRede.map(([r]) => r), direta.map(([r]) => r));
      for (let i = 0; i < direta.length; i++) {
        const [r, esperado] = direta[i];
        const obtido = pelaRede[i][1];
        assert.deepEqual(comoJson(obtido), comoJson(esperado), r);
      }
      assert.ok(direta.some(([, r]) => r.erro) && direta.some(([, r]) => r.ok), "o roteiro cobre sucesso e erro");
      for (const op of OPERACOES.filter((o) => o !== "assinarEventos")) assert.ok(chamadas.has(op), `roteiro sem ${op}`);
      // Toda requisição é uma rota do contrato 1.16.0, com uma identidade só por página e sem papel vindo do cliente
      // (ADR-004, seção 4): a página do Administrador manda `admin-demo` em tudo, inclusive em `POST /v1/acoes`.
      for (const req of registro) {
        assert.ok(CONTRATO.some((c) => c.metodo === req.metodo && c.padrao.test(req.caminho)), `${req.metodo} ${req.caminho} fora do contrato`);
        assert.equal(req.cabecalhos["x-demo-usuario"], administrador ? "admin-demo" : `seller:${SELLER}`, req.caminho);
        assert.ok(!("papel" in req.consulta), req.caminho);
        assert.ok(!(req.corpo && typeof req.corpo === "object" && "papel" in req.corpo), req.caminho);
        assert.equal(req.cabecalhos.authorization, undefined);
        assert.equal(req.cabecalhos.cookie, undefined);
      }
      // Listas paginadas: a real seguiu o cursor até o fim (limite 100, o máximo do contrato).
      assert.ok(registro.filter((r) => r.caminho === "/v1/cards").every((r) => r.consulta.limite === "100"));
      // O Administrador não age em nome do seller: toda ação e reversão dele é recusada com 403 (Req 2.5, 23.5).
      if (administrador) {
        const acoes = pelaRede.filter(([r]) => r.startsWith("acao") || r === "reversao");
        assert.ok(acoes.length > 0 && acoes.every(([, r]) => r.erro?.status === 403 && r.erro.codigo === "ACESSO_NEGADO"));
      }
    } finally {
      await srv.fechar();
    }
  });
}

test("listas longas: a real junta todas as páginas e para em cursor repetido; o log vem por página (FE Req 11.7, 22.15)", async () => {
  let paginas = 0;
  const srv = await iniciarServidorHttp((req, res) => {
    const u = new URL(req.url, "http://x");
    paginas++;
    const c = Number(u.searchParams.get("cursor") ?? 0);
    if (u.pathname === "/v1/log") return json(res, 200, { itens: [{ id: `log-${u.searchParams.get("cursor") ?? "inicio"}`, consulta: Object.fromEntries(u.searchParams) }], total: 9, proximo_cursor: "seguinte" });
    return json(res, 200, { itens: [{ card_id: `c${c}`, versao_card: 1 }], total: 3, proximo_cursor: c < 2 ? String(c + 1) : null });
  });
  try {
    const real = criarApiReal({ base: srv.origem, identidade: () => ({ sellerId: SELLER }) });
    assert.deepEqual(await real.listarCards({ sellerId: SELLER }), { itens: [{ card_id: "c0", versao_card: 1 }, { card_id: "c1", versao_card: 1 }, { card_id: "c2", versao_card: 1 }], total: 3 });
    assert.equal(paginas, 3);
    paginas = 0;
    const consulta = { seller_id: SELLER, periodo: "2018-09", limite: "5", cursor: "abc" };
    assert.deepEqual(await real.consultarLog({ sellerId: SELLER, periodo: "2018-09", limite: 5, cursor: "abc", papel: "seller" }), { itens: [{ id: "log-abc", consulta }], total: 9, proximo_cursor: "seguinte" });
    assert.equal(paginas, 1, "consultarLog não segue o cursor sozinho: a tela pede a próxima página");
  } finally {
    await srv.fechar();
  }
});

// ---- Erros padronizados ----

const OPERACOES_JSON = [
  ["obterCard", (api) => api.obterCard("card-1")],
  ["listarCards", (api) => api.listarCards({ sellerId: SELLER })],
  ["enviarAcao", (api) => api.enviarAcao({ id_acao: "x" })],
  ["obterConfigAgente", (api) => api.obterConfigAgente({ id: "amigao" })],
  ["listarFilaReativacao", (api) => api.listarFilaReativacao({ sellerId: SELLER })],
  ["conversarComAgente", (api) => api.conversarComAgente({ agente: "amigao", sellerId: SELLER, mensagem: "oi" })],
];
// 407 fica de fora: o `fetch` (navegador e undici) trata a autenticação de proxy antes do Painel e rejeita sem resposta.
const statusDeErro = fc.integer({ min: 400, max: 599 }).filter((s) => s !== 407);
const corpoDeErro = fc.oneof(
  fc.record({ tipo: fc.constant("contrato"), codigo: fc.constantFrom(...CODIGOS_DO_CONTRATO), mensagem: fc.string({ maxLength: 40 }), correlacao: fc.stringMatching(/^[A-Za-z0-9._:-]{1,16}$/), detalhes: fc.array(fc.record({ campo: fc.string({ maxLength: 10 }), motivo: fc.string({ maxLength: 10 }) }), { maxLength: 3 }) }),
  fc.record({ tipo: fc.constant("codigo_estranho"), codigo: fc.string({ maxLength: 12 }).filter((c) => !CODIGOS_DO_CONTRATO.includes(c)), correlacao: fc.constant("c-x") }),
  fc.record({ tipo: fc.constant("html") }),
  fc.record({ tipo: fc.constant("vazio") }),
);

test("Feature: olist-ai-agents-marketplace, Property 45: Esquema_Card e erros padronizados — todo erro da API vira ErroDaApi com código, mensagem, correlação e detalhes do contrato", async () => {
  let roteirizado = null;
  const srv = await iniciarServidorHttp((_req, res) => {
    const { status, corpo, retryAfter } = roteirizado;
    const extras = retryAfter !== undefined ? { "retry-after": String(retryAfter) } : {};
    if (corpo.tipo === "html") return res.writeHead(status, { "content-type": "text/html", ...extras }).end("<html>erro</html>");
    if (corpo.tipo === "vazio") return res.writeHead(status, extras).end();
    const { tipo: _t, ...resto } = corpo;
    return json(res, status, resto, extras);
  });
  try {
    const real = criarApiReal({ base: srv.origem, identidade: () => ({ sellerId: SELLER, administrador: true }) });
    await fc.assert(
      fc.asyncProperty(statusDeErro, corpoDeErro, fc.constantFrom(...OPERACOES_JSON), fc.option(fc.nat({ max: 120 }), { nil: undefined }), async (status, corpo, [, chamar], retryAfter) => {
        roteirizado = { status, corpo, retryAfter };
        const e = await chamar(real).then(
          () => assert.fail("devia rejeitar"),
          (x) => x,
        );
        assert.ok(e instanceof ErroDaApi);
        assert.equal(e.status, status);
        const porStatus = { 400: "REQUISICAO_INVALIDA", 401: "NAO_AUTENTICADO", 403: "ACESSO_NEGADO", 404: "RECURSO_NAO_ENCONTRADO", 429: "LIMITE_EXCEDIDO" }[status] ?? "ERRO_INTERNO";
        if (corpo.tipo === "contrato") {
          assert.equal(e.codigo, corpo.codigo);
          assert.equal(e.correlacao, corpo.correlacao);
          assert.deepEqual(e.detalhes, JSON.parse(JSON.stringify(corpo.detalhes)));
          assert.equal(e.message, corpo.mensagem);
        } else {
          assert.equal(e.codigo, porStatus);
          assert.deepEqual(e.detalhes, []);
        }
        assert.ok(CODIGOS_DO_CONTRATO.includes(e.codigo));
        if (status === 429) assert.equal(e.tentarAposS, retryAfter ?? null);
      }),
      RUNS,
    );
  } finally {
    await srv.fechar();
  }
});

// Contraexemplo da Property 45 (seed -925895575): 429 sem `Retry-After` dava `tentarAposS` 0 em vez de null.
test("429 sem Retry-After (ou com valor inválido) deixa tentarAposS nulo; com Retry-After, usa os segundos", async () => {
  let cabecalho;
  const srv = await iniciarServidorHttp((_req, res) => res.writeHead(429, cabecalho === undefined ? {} : { "retry-after": cabecalho }).end());
  try {
    const real = criarApiReal({ base: srv.origem, identidade: () => ({ sellerId: SELLER }) });
    for (const [valor, esperado] of [[undefined, null], ["", null], ["abc", null], ["-1", null], ["0", 0], ["7", 7]]) {
      cabecalho = valor;
      const e = await real.obterCard("card-1").then(() => assert.fail("devia rejeitar"), (x) => x);
      assert.equal(e.codigo, "LIMITE_EXCEDIDO");
      assert.equal(e.tentarAposS, esperado, `Retry-After ${JSON.stringify(valor)}`);
    }
  } finally {
    await srv.fechar();
  }
});
test("rede fora do ar vira SEM_CONEXAO e demora vira TEMPO_ESGOTADO, os dois com status 0 (transitórios para `acoes`)", async () => {
  const srv = await iniciarServidorHttp(() => {}); // nunca responde
  try {
    const lenta = criarApiReal({ base: srv.origem, identidade: () => ({ sellerId: SELLER }), tempoLimiteMs: 40 });
    await assert.rejects(lenta.obterCard("c"), (e) => e instanceof ErroDaApi && e.status === 0 && e.codigo === "TEMPO_ESGOTADO");
    await assert.rejects(lenta.conversarComAgente({ agente: "amigao", sellerId: SELLER, mensagem: "oi" }), (e) => e.codigo === "TEMPO_ESGOTADO");
  } finally {
    await srv.fechar();
  }
  const fechado = criarApiReal({ base: srv.origem, identidade: () => ({ sellerId: SELLER }) });
  await assert.rejects(fechado.listarSellers(), (e) => e instanceof ErroDaApi && e.status === 0 && e.codigo === "SEM_CONEXAO");
  const ilegivel = await iniciarServidorHttp((_q, res) => res.writeHead(200, { "content-type": "application/json" }).end("{quebrado"));
  try {
    await assert.rejects(criarApiReal({ base: ilegivel.origem }).listarSellers(), (e) => e.status === 200 && e.codigo === "ERRO_INTERNO");
  } finally {
    await ilegivel.fechar();
  }
});

// ---- Corpo das respostas ----

test("Feature: olist-ai-agents-marketplace, Property 29: Round-trip de JSON — o corpo 200 chega à tela igual ao que o servidor serializou", async () => {
  let corpo = null;
  const srv = await iniciarServidorHttp((_req, res) => json(res, 200, corpo));
  try {
    const real = criarApiReal({ base: srv.origem, identidade: () => ({ sellerId: SELLER, administrador: true }) });
    const ops = [(a) => a.obterCard("c"), (a) => a.obterContexto({ sellerId: SELLER }), (a) => a.obterConfigEfetiva({ id: "global" }), (a) => a.enviarAcao({}), (a) => a.listarFilaReativacao({ sellerId: SELLER })];
    await fc.assert(
      fc.asyncProperty(fc.dictionary(fc.string({ maxLength: 8 }), fc.jsonValue({ maxDepth: 3 }), { maxKeys: 6 }), fc.constantFrom(...ops), async (valor, chamar) => {
        corpo = valor;
        assert.deepEqual(await chamar(real), JSON.parse(JSON.stringify(valor)));
      }),
      RUNS,
    );
  } finally {
    await srv.fechar();
  }
});

// ---- Identidade ----

const sellerIds = fc.stringMatching(/^[a-z0-9_]{1,20}$/);
test("Feature: olist-ai-agents-marketplace, Property 44: Segredos nunca vazam — o cliente só envia X-Demo-Usuario, nunca papel, token, cookie ou segredo (ADR-004)", async () => {
  const vistos = [];
  const srv = await iniciarServidorHttp((req, res, texto) => {
    vistos.push({ url: new URL(req.url, "http://x"), cabecalhos: req.headers, texto });
    return json(res, 200, { itens: [], proximo_cursor: null });
  });
  try {
    const chamadas = [
      (a, s) => a.listarCards({ sellerId: s }),
      (a) => a.obterCard("c"),
      (a, s) => a.enviarAcao({ id_acao: "i", ator: { usuario_id: `seller:${s}`, papel: "seller" } }),
      (a, s) => a.reverterAcao("i", { id_acao: "j", ator: { usuario_id: `seller:${s}`, papel: "seller" } }),
      (a, s) => a.consultarLog({ papel: "administrador", sellerId: s }),
      (a) => a.listarPerfisLlm({ papel: "administrador" }),
      (a) => a.consultarMetricas({ papel: "administrador" }),
      (a) => a.consultarIndicadores({ papel: "administrador" }),
      (a) => a.listarPdca({ papel: "administrador" }),
      (a) => a.decidirAnaliseHumana({ papel: "administrador", id: "ah-1", decisao: "sem_acao" }),
      (a) => a.obterSessao({ papel: "administrador" }),
    ];
    await fc.assert(
      fc.asyncProperty(fc.option(sellerIds, { nil: null }), fc.boolean(), fc.constantFrom(...chamadas), async (sellerId, administrador, chamar) => {
        vistos.length = 0;
        const real = criarApiReal({ base: srv.origem, identidade: () => ({ sellerId, administrador }) });
        await chamar(real, sellerId ?? undefined);
        const { url, cabecalhos, texto } = vistos[0];
        // Uma identidade por página (ADR-004, seção 4): a rota e o `seller_id` da chamada não mudam quem pede.
        const esperado = administrador ? "admin-demo" : sellerId ? `seller:${sellerId}` : undefined;
        assert.equal(cabecalhos["x-demo-usuario"], esperado);
        for (const proibido of ["authorization", "cookie", "x-api-key", "papel"]) assert.equal(cabecalhos[proibido], undefined, proibido);
        assert.ok(!url.searchParams.has("papel"));
        const corpo = texto ? JSON.parse(texto) : {};
        assert.ok(!("papel" in corpo));
      }),
      RUNS,
    );
  } finally {
    await srv.fechar();
  }
});

test("RBAC vem da sessão: Configurações só aparece com papel administrador de GET /v1/sessao (Req 37.10, ADR-004)", async () => {
  for (const [pedidoAdmin, papelDaSessao, esperado] of [
    [true, "administrador", true],
    [true, "seller", false],
    [false, "seller", false],
  ]) {
    const vistos = [];
    const falsa = {
      obterSessao: async () => (vistos.push("sessao"), { usuario_id: papelDaSessao === "administrador" ? "admin-demo" : `seller:${SELLER}`, papel: papelDaSessao, seller_id: papelDaSessao === "seller" ? SELLER : null, modo_autenticacao: "simulado" }),
      listarSellers: async () => ({ itens: DADOS.personas }),
      obterContexto: async ({ sellerId }) => ({ seller_id: sellerId, data_referencia: "2018-10-17", perfil_ativo: "p", modo_simulado: true, modo_autenticacao: "simulado", agentes: [] }),
    };
    let identidade = null;
    const estado = criarEstado();
    const { admin, contexto } = await prepararApiReal({ estado, pedidoAdmin, persona: pedidoAdmin ? null : SELLER, criar: async ({ modo, identidade: id }) => ((identidade = id), assert.equal(modo, "real"), falsa) });
    assert.equal(admin, esperado);
    assert.equal(identidade().administrador, esperado, "a identidade segue a sessão depois da consulta");
    // Como seller, a persona vem de `?persona=` ou da sessão. Como Administrador, `iniciarApp` escolhe a primeira.
    assert.equal(estado.sellerId, papelDaSessao === "seller" ? SELLER : null);
    assert.equal(contexto.dataReferencia, "2018-10-17");
    assert.deepEqual(vistos, ["sessao"]);
  }
});

test("modo da página: ?api= ou data-api, e o padrão é a simulada", () => {
  assert.equal(modoDaPagina({}), "simulada");
  assert.equal(modoDaPagina({ busca: "?api=real" }), "real");
  assert.equal(modoDaPagina({ busca: "?api=simulada", atributo: "real" }), "simulada");
  assert.equal(modoDaPagina({ atributo: "real" }), "real");
  assert.equal(modoDaPagina({ busca: "?api=outra" }), "simulada");
});

// ---- Chat por fetch com stream ----

test("Feature: olist-frontend-identidade-visual, Property F7: Streaming só com frases validadas — a real entrega as frases em ordem e o `chat.fim` com `substituido`, qualquer que seja o corte dos bytes", async () => {
  let plano = null;
  const srv = await iniciarServidorHttp(async (_req, res) => {
    abrirSse(res);
    const texto = plano.quadros.join("");
    const bytes = Buffer.from(texto, "utf8");
    let i = 0;
    for (const corte of [...plano.cortes.filter((c) => c < bytes.length).sort((a, b) => a - b), bytes.length]) {
      if (corte > i) res.write(bytes.subarray(i, corte));
      i = corte;
      await new Promise((r) => setImmediate(r));
    }
    res.end();
  });
  try {
    const real = criarApiReal({ base: srv.origem, identidade: () => ({ sellerId: SELLER }) });
    await fc.assert(
      fc.asyncProperty(fc.array(fc.string({ minLength: 1, maxLength: 30 }), { maxLength: 5 }), fc.boolean(), fc.array(fc.nat({ max: 600 }), { maxLength: 8 }), fc.boolean(), async (frases, substituido, cortes, completo) => {
        const deltas = substituido ? [] : frases.map((t) => ({ correlacao: "c-1", texto: `${t} é.` }));
        const fim = { correlacao: "c-1", texto_final: substituido ? "Texto padrão." : deltas.map((d) => d.texto).join(" "), substituido, cards: [], perfil: "p", fallback: substituido };
        plano = { cortes, quadros: ["retry: 3000\n\n", ": keepalive\n\n", ...deltas.flatMap((d) => [quadroSse("chat.delta", d), ": keepalive\r\n\r\n"]), ...(completo ? [quadroSse("chat.fim", fim)] : [])] };
        const eventos = [];
        await real.conversarComAgente({ agente: "reviews", sellerId: SELLER, mensagem: "oi" }, { aoEvento: (e) => eventos.push(e) });
        assert.deepEqual(
          eventos.filter((e) => e.tipo === "chat.delta").map((e) => e.dado),
          deltas,
        );
        if (completo) assert.deepEqual(eventos.at(-1), { tipo: "chat.fim", dado: fim });
        else assert.deepEqual(eventos.at(-1), { tipo: "erro", dado: null }, "corpo cortado vira erro");
        if (substituido) assert.equal(eventos.filter((e) => e.tipo === "chat.delta").length, 0);
      }),
      RUNS,
    );
  } finally {
    await srv.fechar();
  }
});

test("chat: rota do agente técnico, silêncio vira erro e o sinal interrompe sem erro", async () => {
  const caminhos = [];
  let modo = "silencio";
  const srv = await iniciarServidorHttp((req, res) => {
    caminhos.push(new URL(req.url, "http://x").pathname);
    abrirSse(res);
    if (modo === "silencio") return res.write("retry: 3000\n\n");
    res.write(quadroSse("chat.delta", { correlacao: "c", texto: "A." }));
  });
  try {
    const real = criarApiReal({ base: srv.origem, identidade: () => ({ sellerId: SELLER }), silencioMaximoMs: 40 });
    const eventos = [];
    await real.conversarComAgente({ agente: "reviews", sellerId: SELLER, mensagem: "oi" }, { aoEvento: (e) => eventos.push(e) });
    assert.deepEqual(eventos, [{ tipo: "erro", dado: null }]);
    assert.equal(caminhos[0], "/v1/agentes/reviews_alertas/chat");
    modo = "aberto";
    const c = new AbortController();
    const recebidos = [];
    const fim = real.conversarComAgente({ agente: "amigao", sellerId: SELLER, mensagem: "oi" }, { aoEvento: (e) => (recebidos.push(e), c.abort()), sinal: c.signal });
    await fim;
    assert.deepEqual(recebidos.map((e) => e.tipo), ["chat.delta"]);
  } finally {
    await srv.fechar();
  }
});

// ---- Eventos: SSE por fetch, reconexão e Last-Event-ID ----

test("lerQuadroSse lê id, retry, event e data, e ignora comentário", () => {
  assert.deepEqual(lerQuadroSse(": keepalive"), { evento: "message", dado: null, id: undefined, retry: undefined });
  assert.deepEqual(lerQuadroSse("retry: 3000"), { evento: "message", dado: null, id: undefined, retry: 3000 });
  assert.deepEqual(lerQuadroSse("id: ev-1\nevent: card.atualizado\ndata: {\"a\":1}"), { evento: "card.atualizado", dado: '{"a":1}', id: "ev-1", retry: undefined });
  assert.equal(lerQuadroSse("retry: 3s").retry, undefined);
});

test("Feature: olist-frontend-identidade-visual, Property F4: Concorrência de versão — depois de cada queda o stream volta com Last-Event-ID, nenhum evento recebido se perde ou se repete e a tela é avisada para reconciliar (FE Req 25.7)", async () => {
  let plano = null;
  const conexoes = [];
  const srv = await iniciarServidorHttp((req, res) => {
    const k = conexoes.length;
    conexoes.push({ ultimo: req.headers["last-event-id"] ?? null, cabecalho: req.headers["x-demo-usuario"], seller: new URL(req.url, "http://x").searchParams.get("seller_id") });
    abrirSse(res);
    res.write("retry: 1\n\n");
    if (k >= plano.length) return; // última conexão fica aberta, até o teste cancelar
    for (const ev of plano[k]) res.write(quadroSse(ev.tipo, ev.dado, ev.id) + (ev.ruido ? ": keepalive\n\nevent: desconhecido\ndata: {}\n\nevent: card.atualizado\ndata: {quebrado\n\n" : ""));
    res.end();
  });
  try {
    let seq = 0;
    const evento = fc.record({ tipo: fc.constantFrom("card.atualizado", "caso.novo", "fallback.ocorrido", "config.versao_mudou", "analise_humana.nova"), versao: fc.integer({ min: 1, max: 9 }), ruido: fc.boolean(), comId: fc.boolean() });
    await fc.assert(
      fc.asyncProperty(fc.array(fc.array(evento, { maxLength: 4 }), { minLength: 1, maxLength: 4 }), fc.boolean(), async (segmentos, administrador) => {
        conexoes.length = 0;
        plano = segmentos.map((s) => s.map((e) => ({ tipo: e.tipo, dado: { card: { card_id: "c1", versao_card: e.versao } }, id: e.comId ? `ev-${++seq}` : undefined, ruido: e.ruido })));
        const recebidos = [];
        let reconexoes = 0;
        const real = criarApiReal({ base: srv.origem, identidade: () => ({ sellerId: SELLER, administrador }), retryMinimoMs: 0 });
        const cancelar = real.assinarEventos({ sellerId: SELLER, aoEvento: (e) => recebidos.push(e), aoReconectar: () => reconexoes++ });
        await esperarAte(() => conexoes.length === plano.length + 1 && reconexoes === plano.length);
        cancelar();
        assert.deepEqual(recebidos, plano.flat().map((e) => ({ tipo: e.tipo, dado: e.dado })));
        let ultimo = null;
        for (let k = 0; k < conexoes.length; k++) {
          assert.equal(conexoes[k].ultimo, ultimo, `Last-Event-ID da conexão ${k}`);
          assert.equal(conexoes[k].cabecalho, administrador ? "admin-demo" : `seller:${SELLER}`);
          assert.equal(conexoes[k].seller, SELLER);
          for (const e of plano[k] ?? []) if (e.id) ultimo = e.id;
        }
      }),
      RUNS,
    );
  } finally {
    await srv.fechar();
  }
});

test("eventos: 401 e 403 param as tentativas, 5xx e silêncio reconectam, cancelar fecha o stream", async () => {
  const respostas = [];
  let conexoes = 0;
  const srv = await iniciarServidorHttp((_req, res) => {
    conexoes++;
    const r = respostas.shift() ?? "aberto";
    if (r === "aberto") return abrirSse(res), res.write("retry: 1\n\n");
    if (r === "silencio") return abrirSse(res);
    return json(res, r, { codigo: r === 401 ? "NAO_AUTENTICADO" : r === 403 ? "ACESSO_NEGADO" : "ERRO_INTERNO", mensagem: "x", correlacao: "c-9", detalhes: [] });
  });
  try {
    for (const status of [401, 403]) {
      conexoes = 0;
      respostas.push(status);
      const eventos = [];
      criarApiReal({ base: srv.origem, identidade: () => ({ sellerId: SELLER }), retryMinimoMs: 0 }).assinarEventos({ sellerId: SELLER, aoEvento: (e) => eventos.push(e) });
      await esperarAte(() => eventos.length === 1);
      await new Promise((r) => setTimeout(r, 30));
      assert.equal(conexoes, 1, "não tenta de novo");
      assert.equal(eventos[0].tipo, "erro");
      assert.equal(eventos[0].dado.correlacao, "c-9");
    }
    conexoes = 0;
    respostas.push(500, 503, "silencio");
    let reconexoes = 0;
    const cancelar = criarApiReal({ base: srv.origem, identidade: () => ({ sellerId: SELLER }), retryMinimoMs: 0, retryInicialMs: 1, silencioMaximoMs: 30 }).assinarEventos({ sellerId: SELLER, aoEvento: () => {}, aoReconectar: () => reconexoes++ });
    await esperarAte(() => conexoes === 4 && reconexoes === 1);
    cancelar();
    await new Promise((r) => setTimeout(r, 30));
    assert.equal(conexoes, 4, "cancelado não reconecta");
  } finally {
    await srv.fechar();
  }
});

test("eventos de ponta a ponta: ação na real chega como card.atualizado e config.versao_mudou só é tratado se vier (Req 46.3)", async () => {
  const { srv, real } = await montarReal({ sellerId: SELLER, administrador: false });
  try {
    const recebidos = [];
    const cancelar = real.assinarEventos({ sellerId: SELLER, aoEvento: (e) => recebidos.push(e) });
    await new Promise((r) => setTimeout(r, 30));
    const { itens } = await real.listarCards({ sellerId: SELLER, agente: "amigao" });
    const card = itens.find((c) => c.acoes_permitidas.includes("ignorar_recomendacao"));
    await real.enviarAcao({ id_acao: "55555555-5555-4555-8555-555555555555", tipo: "ignorar_recomendacao", card_id: card.card_id, versao_card: card.versao_card, payload: { texto_editado: null, preco: null }, ator: { usuario_id: `seller:${SELLER}`, papel: "seller" } });
    await esperarAte(() => recebidos.length === 1);
    cancelar();
    assert.equal(recebidos[0].tipo, "card.atualizado");
    assert.equal(recebidos[0].dado.card.versao_card, card.versao_card + 1);
    assert.ok(EVENTOS_DO_STREAM.includes("config.versao_mudou"));
  } finally {
    await srv.fechar();
  }
});
test("página do Administrador: a ação vai como admin-demo, o servidor recusa e o componente `acoes` avisa sem perder o texto editado (ADR-004 seção 4; Req 2.5, 23.5)", async () => {
  const { srv, real, registro } = await montarReal({ sellerId: SELLER, administrador: true });
  try {
    const estado = criarEstado();
    estado.trocarPersona(SELLER);
    const { itens } = await real.listarCards({ sellerId: SELLER });
    for (const c of itens) estado.aplicarCard(c);
    const card = itens.find((c) => c.acoes_permitidas.includes("editar")) ?? itens.find((c) => c.acoes_permitidas.length > 0);
    const acao = card.acoes_permitidas.includes("editar") ? "editar" : card.acoes_permitidas[0];
    const avisos = [];
    const controlador = criarControladorDeAcoes({ api: real, estado, confirmar: async () => true, notificar: (n) => avisos.push(n), ator: () => ({ usuario_id: `seller:${SELLER}`, papel: "seller" }) });
    const logAntes = (await real.consultarLog({ sellerId: SELLER, tipoEvento: "acao.humana", limite: 100 })).total;
    const r = await controlador.executar({ card, acao, payload: { texto_editado: "Texto que o seller não perde.", preco: null } });
    assert.deepEqual([r.resultado, r.codigo], ["erro", "ACESSO_NEGADO"]);
    assert.equal(avisos.at(-1).tipo, "erro");
    assert.ok(avisos.at(-1).texto.startsWith(ERROS.ACESSO_NEGADO), avisos.at(-1).texto);
    assert.equal(estado.textoEditado(card.card_id), "Texto que o seller não perde.");
    assert.equal(estado.card(card.card_id).versao_card, card.versao_card);
    const enviadas = registro.filter((q) => q.caminho === "/v1/acoes");
    assert.equal(enviadas.length, 1, "403 não é transitório: sem nova tentativa");
    assert.equal(enviadas[0].cabecalhos["x-demo-usuario"], "admin-demo");
    assert.equal((await real.consultarLog({ sellerId: SELLER, tipoEvento: "acao.humana", limite: 100 })).total, logAntes, "o log não registra o seller como autor");
  } finally {
    await srv.fechar();
  }
});

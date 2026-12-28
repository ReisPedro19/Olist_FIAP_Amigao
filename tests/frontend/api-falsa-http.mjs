// Servidor HTTP falso da API_Painel para os testes da tarefa 23.3 (Req 45.9, 46.11). Roda em 127.0.0.1, porta livre,
// sem rede externa. `rotasDaSimulada` põe a API simulada atrás das rotas do contrato (`contratos/openapi.yaml`), como
// faria o back-end: lê a identidade de `X-Demo-Usuario` (ADR-004), responde 401 sem ela, pagina por `limite` e
// `cursor`, devolve os erros no corpo padronizado e serve o chat e os eventos em `text/event-stream`.
import { createServer } from "node:http";

/** Sobe um servidor que entrega cada requisição a `tratar(req, res, corpoTexto)`. */
export async function iniciarServidorHttp(tratar) {
  const conexoes = new Set();
  const servidor = createServer((req, res) => {
    const partes = [];
    req.on("data", (p) => partes.push(p));
    req.on("end", () => {
      Promise.resolve(tratar(req, res, Buffer.concat(partes).toString("utf8"))).catch((e) => {
        if (!res.headersSent) res.writeHead(500, { "content-type": "text/plain" });
        res.end(String(e?.message ?? e));
      });
    });
  });
  servidor.on("connection", (s) => {
    conexoes.add(s);
    s.on("close", () => conexoes.delete(s));
  });
  await new Promise((ok) => servidor.listen(0, "127.0.0.1", ok));
  return {
    servidor,
    origem: `http://127.0.0.1:${servidor.address().port}`,
    fechar: () =>
      new Promise((ok) => {
        for (const s of conexoes) s.destroy();
        servidor.close(() => ok());
      }),
  };
}

export const json = (res, status, corpo, extras = {}) => {
  res.writeHead(status, { "content-type": "application/json", ...extras });
  res.end(JSON.stringify(corpo));
};
// `flushHeaders`: sem ele, o Node segura os cabeçalhos até o primeiro byte e um stream mudo nem chega a abrir.
export const abrirSse = (res) => {
  res.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-cache" });
  res.flushHeaders();
  return res;
};
export const quadroSse = (evento, dado, id) => `${id ? `id: ${id}\n` : ""}event: ${evento}\ndata: ${JSON.stringify(dado)}\n\n`;

/** Caminhos e métodos de `contratos/openapi.yaml`, lidos sem dependência de YAML: `[{metodo, padrao, caminho}]`. */
export function rotasDoContrato(yaml) {
  const rotas = [];
  let caminho = null;
  for (const linha of yaml.split("\n")) {
    const p = /^ {2}(\/v1\S*):\s*$/.exec(linha);
    if (p) {
      caminho = p[1];
      continue;
    }
    if (/^\S/.test(linha)) caminho = null;
    const m = /^ {4}(get|post|put|delete|patch):\s*$/.exec(linha);
    if (caminho && m) rotas.push({ metodo: m[1].toUpperCase(), caminho, padrao: new RegExp(`^${caminho.replace(/\{[^}]+\}/g, "[^/]+")}$`) });
  }
  return rotas;
}

const PAPEIS = (valor) => {
  if (valor === "admin-demo") return { papel: "administrador", sellerId: null };
  if (typeof valor === "string" && valor.startsWith("seller:")) return { papel: "seller", sellerId: valor.slice(7) };
  return null;
};

const comoAtor = (corpo, quem) => (quem.papel === "administrador" && corpo && typeof corpo === "object" ? { ...corpo, ator: { usuario_id: "admin-demo", papel: "administrador" } } : corpo);
function erroPadrao(res, e) {
  if (e && typeof e.status === "number" && typeof e.codigo === "string") {
    return json(res, e.status, { codigo: e.codigo, mensagem: e.message, correlacao: e.correlacao ?? "c-falso", detalhes: e.detalhes ?? [] });
  }
  return json(res, 500, { codigo: "ERRO_INTERNO", mensagem: "Erro do servidor falso.", correlacao: "c-falso", detalhes: [] });
}

/** Fatia `itens` pela página pedida. O cursor é o deslocamento em texto (opaco para o Painel). */
function paginar(itens, consulta) {
  const limite = Number(consulta.get("limite") ?? 20);
  const inicio = consulta.has("cursor") ? Number(consulta.get("cursor")) : 0;
  const fatia = itens.slice(inicio, inicio + limite);
  return { itens: fatia, total: itens.length, proximo_cursor: inicio + limite < itens.length ? String(inicio + limite) : null };
}

/**
 * Tratador de requisições que serve a API `sim` (criada por `criarApiSimulada`). `registro` recebe cada requisição
 * como `{metodo, caminho, consulta, cabecalhos, corpo}`. `eventos.idInicial` numera os `id:` do stream.
 * `aoAssinar(res, req)` permite ao teste derrubar ou observar cada conexão do stream.
 */
export function rotasDaSimulada(sim, { registro = [], aoAssinar = () => {}, retryMs = 3000 } = {}) {
  let seqId = 0;
  const rotas = [
    ["GET", /^\/v1\/sellers$/, () => sim.listarSellers()],
    ["GET", /^\/v1\/sessao$/, ({ quem }) => sim.obterSessao({ papel: quem.papel, sellerId: quem.sellerId ?? undefined })],
    ["GET", /^\/v1\/contexto$/, ({ q }) => sim.obterContexto({ sellerId: q.get("seller_id") })],
    ["GET", /^\/v1\/inicio$/, ({ q }) => sim.obterInicio({ sellerId: q.get("seller_id") })],
    ["GET", /^\/v1\/categorias$/, () => sim.listarCategorias()],
    ["POST", /^\/v1\/agentes\/amigao\/analises$/, ({ corpo }) => sim.gerarAnaliseAmigao(corpo)],
    ["GET", /^\/v1\/cards$/, async ({ q }) => paginar((await sim.listarCards({ sellerId: q.get("seller_id"), agente: q.get("agente") ?? undefined })).itens, q)],
    ["GET", /^\/v1\/cards\/([^/]+)$/, ({ m }) => sim.obterCard(m[1])],
    // ADR-004, seção 4: o Administrador não age em nome do seller. Como no servidor, quem age é a identidade, e o
    // `ator` do corpo do Administrador vira o dele, que a simulada recusa com 403 `ACESSO_NEGADO`.
    ["POST", /^\/v1\/acoes$/, ({ corpo, quem }) => sim.enviarAcao(comoAtor(corpo, quem))],
    ["POST", /^\/v1\/acoes\/([^/]+)\/reversao$/, ({ m, corpo, quem }) => sim.reverterAcao(m[1], comoAtor(corpo, quem))],
    ["GET", /^\/v1\/reviews\/casos$/, async ({ q }) => paginar((await sim.listarCasosReviews({ sellerId: q.get("seller_id"), tipo: q.get("tipo") ?? undefined, severidade: q.get("severidade") ?? undefined, status: q.get("status") ?? undefined })).itens, q)],
    ["GET", /^\/v1\/reviews\/casos\/([^/]+)$/, ({ m }) => sim.obterCaso(m[1])],
    ["GET", /^\/v1\/mercado\/oportunidades$/, ({ q }) => sim.listarOportunidadesMercado({ sellerId: q.get("seller_id") })],
    ["GET", /^\/v1\/mercado\/relatorio-semanal$/, ({ q }) => sim.obterRelatorioSemanal({ sellerId: q.get("seller_id") })],
    ["GET", /^\/v1\/reativacao\/fila$/, ({ q }) => sim.listarFilaReativacao({ sellerId: q.get("seller_id"), status: q.get("status") ?? undefined, limite: q.has("limite") ? Number(q.get("limite")) : undefined, cursor: q.get("cursor") ?? undefined })],
    ["GET", /^\/v1\/reativacao\/resumo$/, ({ q }) => sim.obterResumoReativacao({ sellerId: q.get("seller_id") })],
    ["GET", /^\/v1\/reativacao\/mensagens\/([^/]+)$/, ({ m, q }) => sim.obterMensagemReativacao({ sellerId: q.get("seller_id"), clientePseudo: m[1] })],
    ["GET", /^\/v1\/analise-humana$/, ({ q, quem }) => sim.listarAnaliseHumana({ papel: quem.papel, status: q.get("status") ?? undefined })],
    ["POST", /^\/v1\/analise-humana\/([^/]+)\/decisao$/, ({ m, corpo, quem }) => sim.decidirAnaliseHumana({ papel: quem.papel, id: m[1], decisao: corpo?.decisao })],
    ["GET", /^\/v1\/log$/, ({ q, quem }) => sim.consultarLog({ papel: quem.papel, sellerId: q.get("seller_id") ?? quem.sellerId ?? undefined, agente: q.get("agente") ?? undefined, periodo: q.get("periodo") ?? undefined, tipoEvento: q.get("tipo_evento") ?? undefined, correlacao: q.get("correlacao") ?? undefined, limite: q.has("limite") ? Number(q.get("limite")) : undefined, cursor: q.get("cursor") ?? undefined })],
    ["GET", /^\/v1\/indicadores$/, ({ q, quem }) => sim.consultarIndicadores({ papel: quem.papel, periodo: q.get("periodo") ?? undefined })],
    ["GET", /^\/v1\/admin\/pdca$/, ({ quem }) => sim.listarPdca({ papel: quem.papel })],
    ["GET", /^\/v1\/metricas$/, ({ q, quem }) => sim.consultarMetricas({ papel: quem.papel, agente: q.get("agente") ?? undefined, periodo: q.get("periodo") ?? undefined })],
    ["GET", /^\/v1\/admin\/agentes\/([^/]+)\/config$/, ({ m, quem }) => sim.obterConfigAgente({ papel: quem.papel, id: m[1] })],
    ["PUT", /^\/v1\/admin\/agentes\/([^/]+)\/config$/, ({ m, quem, corpo }) => sim.atualizarConfigAgente({ papel: quem.papel, id: m[1], conteudo: corpo })],
    ["GET", /^\/v1\/admin\/agentes\/([^/]+)\/config\/efetiva$/, ({ m, quem }) => sim.obterConfigEfetiva({ papel: quem.papel, id: m[1] })],
    ["GET", /^\/v1\/admin\/agentes\/([^/]+)\/versoes$/, ({ m, quem }) => sim.listarVersoesConfig({ papel: quem.papel, id: m[1] })],
    ["POST", /^\/v1\/admin\/agentes\/([^/]+)\/rollback$/, ({ m, quem, corpo }) => sim.reverterConfigAgente({ papel: quem.papel, id: m[1], versao: corpo?.versao })],
    ["GET", /^\/v1\/admin\/perfis-llm$/, ({ quem }) => sim.listarPerfisLlm({ papel: quem.papel })],
    ["POST", /^\/v1\/admin\/perfis-llm$/, ({ quem, corpo }) => sim.criarPerfilLlm({ papel: quem.papel, perfil: corpo }), 201],
    ["PUT", /^\/v1\/admin\/perfis-llm\/([^/]+)$/, ({ m, quem, corpo }) => sim.atualizarPerfilLlm({ papel: quem.papel, id: m[1], perfil: corpo })],
    ["POST", /^\/v1\/admin\/perfis-llm\/([^/]+)\/testar$/, ({ m, quem }) => sim.testarPerfilLlm({ papel: quem.papel, id: m[1] })],
    ["PUT", /^\/v1\/admin\/modo-simulado$/, ({ quem, corpo }) => sim.alternarModoSimulado({ papel: quem.papel, modo_simulado: corpo?.modo_simulado })],
    ["GET", /^\/v1\/admin\/orcamento-llm$/, ({ quem }) => sim.consultarOrcamentoLlm({ papel: quem.papel })],
  ];

  return async function tratar(req, res, texto) {
    const u = new URL(req.url, "http://falso");
    const caminho = decodeURIComponent(u.pathname);
    const cabecalhos = Object.fromEntries(Object.entries(req.headers));
    let corpo;
    try {
      corpo = texto ? JSON.parse(texto) : undefined;
    } catch {
      return json(res, 400, { codigo: "REQUISICAO_INVALIDA", mensagem: "JSON malformado.", correlacao: "c-falso", detalhes: [] });
    }
    registro.push({ metodo: req.method, caminho: u.pathname, consulta: Object.fromEntries(u.searchParams), cabecalhos, corpo });
    const quem = PAPEIS(req.headers["x-demo-usuario"]);
    if (!quem) return json(res, 401, { codigo: "NAO_AUTENTICADO", mensagem: "Identificação do usuário ausente ou inválida.", correlacao: "c-falso", detalhes: [] });

    if (req.method === "POST" && /^\/v1\/agentes\/[^/]+\/chat$/.test(caminho)) {
      const agente = caminho.split("/")[3];
      let aberto = false;
      try {
        await sim.conversarComAgente(
          { agente, sellerId: corpo?.seller_id, mensagem: corpo?.mensagem },
          {
            aoEvento: ({ tipo, dado }) => {
              if (!aberto) {
                abrirSse(res);
                res.write(`retry: ${retryMs}\n\n: keepalive\n\n`);
                aberto = true;
              }
              res.write(quadroSse(tipo, dado));
            },
          },
        );
        if (!aberto) abrirSse(res);
        return res.end();
      } catch (e) {
        if (aberto) return res.end();
        return erroPadrao(res, e);
      }
    }
    if (req.method === "GET" && caminho === "/v1/stream/eventos") {
      const sellerId = u.searchParams.get("seller_id") ?? quem.sellerId;
      abrirSse(res);
      res.write(`retry: ${retryMs}\n\n`);
      const cancelar = sim.assinarEventos({ sellerId, aoEvento: ({ tipo, dado }) => res.write(quadroSse(tipo, dado, `ev-${++seqId}`)) });
      res.on("close", cancelar);
      return aoAssinar(res, req);
    }
    for (const [metodo, padrao, fn, statusOk = 200] of rotas) {
      const m = padrao.exec(caminho);
      if (!m || metodo !== req.method) continue;
      try {
        return json(res, statusOk, await fn({ m, q: u.searchParams, corpo, quem }));
      } catch (e) {
        return erroPadrao(res, e);
      }
    }
    return json(res, 404, { codigo: "RECURSO_NAO_ENCONTRADO", mensagem: "Rota inexistente.", correlacao: "c-falso", detalhes: [] });
  };
}

// Painel com a API real em navegador (tarefa principal 23.3; Req 37.10, 45.9, 46.11; ADR-004).
// Abre `index.html?api=real` no Chromium. As chamadas `/v1/*` da página vão, pelo `page.route`, ao servidor HTTP falso
// de `api-falsa-http.mjs` (a simulada atrás das rotas do contrato, em 127.0.0.1). O stream de eventos é servido aqui,
// com um `config.versao_mudou` na primeira conexão. Confere: o papel vem de `GET /v1/sessao`, o cabeçalho segue o
// evento, o selo "dados de exemplo" some no modo real e o axe não acha violação crítica ou grave.
// Requer: npm ci e npx playwright install chromium. Uso: node tests/frontend/axe/api-real-navegador.mjs
import { readFileSync } from "node:fs";
import { chromium } from "playwright";
import { AxeBuilder } from "@axe-core/playwright";
import { iniciarServidor } from "./servidor.mjs";
import { iniciarServidorHttp, rotasDaSimulada } from "../api-falsa-http.mjs";
import { criarApiSimulada } from "../../../Prototipo/api-simulada.js";

const DADOS = JSON.parse(readFileSync(new URL("../../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const SELLER = DADOS.personas[0].seller_id;
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];
const PERFIL_NOVO = "perfil-trocado-no-console";
let falhas = 0;
const ok = (condicao, texto) => {
  console.log(`${condicao ? "ok  " : "FALHA"} ${texto}`);
  if (!condicao) falhas++;
};

const { servidor, origem } = await iniciarServidor();
const api = await iniciarServidorHttp(rotasDaSimulada(criarApiSimulada({ dados: DADOS, relogio: () => `${DADOS.meta.data_referencia}T12:00:00+00:00` })));
const navegador = await chromium.launch();

/**
 * Abre o Painel em modo real. `sessao` troca a resposta de `GET /v1/sessao` (o servidor decide o papel). Depois do
 * `config.versao_mudou`, `GET /v1/contexto` devolve o Perfil_LLM novo.
 */
async function abrir(caminho, { sessao = null, largura = 1280 } = {}) {
  const ctx = await navegador.newContext({ viewport: { width: largura, height: 900 } });
  const p = await ctx.newPage();
  p.erros = [];
  p.cabecalhos = [];
  p.on("pageerror", (e) => p.erros.push(e.message));
  let conexoesDoStream = 0;
  let configMudou = false;
  await p.route("**/v1/**", async (route) => {
    const u = new URL(route.request().url());
    p.cabecalhos.push({ caminho: u.pathname, consulta: u.searchParams, cabecalhos: route.request().headers() });
    if (u.pathname === "/v1/stream/eventos") {
      conexoesDoStream++;
      const primeiro = conexoesDoStream === 1;
      if (primeiro) configMudou = true;
      const corpo = `retry: 200\n\n${primeiro ? `id: ev-1\nevent: config.versao_mudou\ndata: ${JSON.stringify({ id: "global", versao: 2 })}\n\n` : ""}`;
      return route.fulfill({ status: 200, headers: { "content-type": "text/event-stream" }, body: corpo });
    }
    if (u.pathname === "/v1/sessao" && sessao) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(sessao) });
    const resposta = await route.fetch({ url: `${api.origem}${u.pathname}${u.search}` });
    if (u.pathname === "/v1/contexto" && configMudou && resposta.ok()) {
      const corpo = await resposta.json();
      return route.fulfill({ response: resposta, body: JSON.stringify({ ...corpo, perfil_ativo: PERFIL_NOVO }) });
    }
    return route.fulfill({ response: resposta });
  });
  await p.goto(`${origem}${caminho}`, { waitUntil: "load" });
  await p.waitForFunction(() => window.painel && document.querySelector("main h1") && !document.querySelector('[data-estado-tela="carregando"]'));
  return p;
}

try {
  // Administrador pedido e confirmado pela sessão.
  const adm = await abrir("/index.html?api=real#/inicio");
  ok((await adm.locator(".nav-item[data-tela='config']").count()) === 1, "sessão administrador: item Configurações visível");
  ok((await adm.locator("[data-aviso='dados_de_exemplo']").count()) === 0, "modo real: sem o selo 'dados de exemplo'");
  await adm.waitForFunction((perfil) => document.querySelector(".cabecalho__contexto")?.textContent.includes(perfil), PERFIL_NOVO, { timeout: 5000 }).then(
    () => ok(true, "config.versao_mudou: o cabeçalho mostra o Perfil_LLM novo sem recarregar a tela"),
    () => ok(false, "config.versao_mudou: o cabeçalho mostra o Perfil_LLM novo sem recarregar a tela"),
  );
  // Uma identidade por página (ADR-004, seção 4): a página do Administrador manda `admin-demo` em toda requisição.
  ok(adm.cabecalhos.length > 0 && adm.cabecalhos.every((c) => c.cabecalhos["x-demo-usuario"] === "admin-demo"), "Administrador: toda requisição vai como admin-demo");
  ok(adm.cabecalhos.some((c) => c.caminho === "/v1/inicio" && c.consulta.has("seller_id")), "Administrador: leitura do seller (GET /v1/inicio) também vai como admin-demo, com seller_id na consulta");
  ok(adm.cabecalhos.every((c) => !c.cabecalhos.authorization && !("papel" in c.cabecalhos)), "nenhum Authorization nem papel nos cabeçalhos");
  await adm.goto(`${origem}/index.html?api=real#/config`, { waitUntil: "load" });
  await adm.waitForSelector("main section[data-view='config'] [data-conteudo] > *", { timeout: 10_000 }).then(
    () => ok(true, "Configurações abre e carrega pela API real"),
    () => ok(false, "Configurações abre e carrega pela API real"),
  );
  const r = await new AxeBuilder({ page: adm }).withTags(TAGS).analyze();
  const graves = r.violations.filter((v) => ["critical", "serious"].includes(v.impact));
  ok(graves.length === 0, `axe em Configurações (modo real): ${graves.length} crítica(s) ou grave(s)${graves.map((v) => ` ${v.id}`).join(";")}`);
  ok(adm.erros.length === 0, `sem erro de página${adm.erros.length ? `: ${adm.erros.join(" | ")}` : ""}`);
  await adm.context().close();

  // Administrador pedido, mas a sessão diz seller: o papel vem do servidor.
  const negado = await abrir("/index.html?api=real#/config", { sessao: { usuario_id: `seller:${SELLER}`, papel: "seller", seller_id: SELLER, modo_autenticacao: "simulado" } });
  ok((await negado.locator(".nav-item[data-tela='config']").count()) === 0, "sessão seller: Configurações oculta mesmo com a página pedida como Administrador");
  ok(negado.url().endsWith("#/inicio"), "sessão seller: #/config volta ao início");
  await negado.context().close();

  // Seller pela página (`?papel=seller&persona=`), em 360 px.
  const seller = await abrir(`/index.html?api=real&papel=seller&persona=${SELLER}#/inicio`, { largura: 360 });
  ok((await seller.locator(".nav-item[data-tela='config']").count()) === 0, "seller: Configurações oculta");
  ok(seller.cabecalhos.every((c) => c.cabecalhos["x-demo-usuario"] === `seller:${SELLER}`), "seller: toda requisição vai como seller:<persona>");
  ok(await seller.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), "seller: sem rolagem horizontal em 360 px");
  await seller.context().close();
} finally {
  await navegador.close();
  await api.fechar();
  servidor.close();
}
console.log(falhas === 0 ? "Todas as verificações passaram." : `${falhas} verificação(ões) falharam.`);
process.exitCode = falhas === 0 ? 0 : 1;

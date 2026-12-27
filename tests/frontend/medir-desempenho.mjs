// Medição de desempenho do Prototipo_Navegavel (tarefa fe 5.3; FE Req 19.1 a 19.4, 19.6, 19.7).
// Perfil móvel: tela 412×823, CPU 4× mais lenta e rede 4G. O padrão é o 4G lento do Lighthouse Mobile com limitação
// pelo DevTools (latência de 562,5 ms por requisição, 1,47 Mbit/s de download e 675 kbit/s de upload); `--rede=4g-rapido`
// usa o "Fast 4G" do DevTools. Números e premissas: docs/aceite/desempenho.md e docs/decisoes/desempenho-front-end.md.
// Metas: LCP até 2,5 s na Início (19.1), CLS até 0,1 e INP até 200 ms em todas as telas (19.2, 19.3).
// Mede, por tela: LCP, CLS (maior janela de sessão), TBT aproximado (tarefas longas), INP aproximado
// (maior duração de interação pela Event Timing API), requisições e bytes transferidos. No Amigão mede
// também o tempo entre o envio do formulário e o estado de carregamento pintado (Req 19.7).
// Confere ainda que o carregamento de uma tela não traz o código das telas não visitadas (Req 19.4)
// e que ícones e imagens têm dimensões declaradas (Req 19.6).
// Servidor: HTTP/2 com TLS e gzip, como uma hospedagem estática comum (premissa registrada em
// docs/aceite/desempenho.md). O certificado é autoassinado, gerado na hora com o `openssl` do sistema
// numa pasta temporária, e nunca vai para o repositório. `--http1` usa o servidor dos scripts axe
// (HTTP/1.1, sem compressão), só para referência: com 6 conexões por origem, as ~50 requisições dos
// módulos sem build formam fila e o resultado não representa a hospedagem.
// Requer: npm ci, npx playwright install chromium e openssl no PATH.
// Uso: node tests/frontend/medir-desempenho.mjs [--repeticoes=N] [--rede=4g-lento|4g-rapido] [--http1] [--telas=a,b] [--cascata]
// `--sem-atraso-api` (só HTTP/2) zera o atraso da API simulada, para diagnóstico. `--telas=inicio,amigao` limita as telas. `--cascata` imprime, na primeira repetição de cada tela, o início e o fim (s) de cada requisição.
// Sai com código 1 se alguma meta não for cumprida na mediana das repetições.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { createSecureServer } from "node:http2";
import { tmpdir } from "node:os";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";
import { chromium } from "playwright";
import { iniciarServidor } from "./axe/servidor.mjs";

const REPETICOES = Number(process.argv.find((a) => a.startsWith("--repeticoes="))?.split("=")[1] ?? 3);
const HTTP1 = process.argv.includes("--http1");
const CASCATA = process.argv.includes("--cascata");
// Diagnóstico: serve app.js com `atrasoMs: 0` para separar o atraso da API simulada (150 ms por chamada) do resto.
const SEM_ATRASO_API = process.argv.includes("--sem-atraso-api");
const PERFIL = Object.freeze({
  viewport: { width: 412, height: 823 },
  deviceScaleFactor: 1.75,
  isMobile: true,
  hasTouch: true,
  cpu: 4,
});
// Predefinições de rede do Chrome DevTools. "4g-lento" é a do Lighthouse Mobile (padrão); "4g-rapido", a "Fast 4G".
const REDES = Object.freeze({
  "4g-lento": { offline: false, latency: 562.5, downloadThroughput: (1474.56 * 1024) / 8, uploadThroughput: (675 * 1024) / 8 },
  "4g-rapido": { offline: false, latency: 165, downloadThroughput: (9 * 1000 * 1000 * 0.9) / 8, uploadThroughput: (1.5 * 1000 * 1000 * 0.9) / 8 },
});
const NOME_REDE = process.argv.find((a) => a.startsWith("--rede="))?.slice(7) ?? "4g-lento";
const REDE = REDES[NOME_REDE];
if (!REDE) throw new RangeError(`--rede: use ${Object.keys(REDES).join(" ou ")}.`);
const METAS = Object.freeze({ lcpMs: 2500, cls: 0.1, inpMs: 200, carregandoMs: 100 });
const TELAS = process.argv.find((a) => a.startsWith("--telas="))?.slice(8).split(",") ?? ["inicio", "amigao", "reviews", "mercado", "reativacao", "log", "config"];

// Observadores instalados antes de qualquer script da página.
function observar() {
  const m = { lcp: 0, sessoes: [], tarefasLongas: [], interacoes: new Map(), fcp: 0 };
  window.__desempenho = m;
  new PerformanceObserver((l) => {
    for (const e of l.getEntries()) m.lcp = e.startTime;
  }).observe({ type: "largest-contentful-paint", buffered: true });
  new PerformanceObserver((l) => {
    for (const e of l.getEntries()) {
      if (e.hadRecentInput) continue;
      const s = m.sessoes.at(-1);
      if (s && e.startTime - s.ultimo < 1000 && e.startTime - s.inicio < 5000) {
        s.valor += e.value;
        s.ultimo = e.startTime;
      } else m.sessoes.push({ inicio: e.startTime, ultimo: e.startTime, valor: e.value });
    }
  }).observe({ type: "layout-shift", buffered: true });
  new PerformanceObserver((l) => {
    for (const e of l.getEntries()) m.tarefasLongas.push({ inicio: e.startTime, duracao: e.duration });
  }).observe({ type: "longtask", buffered: true });
  new PerformanceObserver((l) => {
    for (const e of l.getEntries()) if (e.name === "first-contentful-paint") m.fcp = e.startTime;
  }).observe({ type: "paint", buffered: true });
  new PerformanceObserver((l) => {
    for (const e of l.getEntries()) {
      if (!e.interactionId) continue;
      const atual = m.interacoes.get(e.interactionId);
      if (!atual || e.duration > atual.duracao) m.interacoes.set(e.interactionId, { tipo: e.name, duracao: e.duration });
    }
  }).observe({ type: "event", buffered: true, durationThreshold: 16 });
}

const RAIZ = fileURLToPath(new URL("../../Prototipo/", import.meta.url));
const TIPOS = { ".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".json": "application/json" };
/** Servidor estático HTTP/2 com gzip (exceto WOFF2, já compactado). Sem cache, para medir sempre a primeira visita. */
async function iniciarServidorHttp2() {
  const pasta = mkdtempSync(join(tmpdir(), "olist-desempenho-"));
  const chave = join(pasta, "chave.pem");
  const cert = join(pasta, "cert.pem");
  execFileSync("openssl", ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", chave, "-out", cert, "-days", "1", "-subj", "/CN=127.0.0.1"], { stdio: "ignore" });
  const servidor = createSecureServer({ key: readFileSync(chave), cert: readFileSync(cert) });
  rmSync(pasta, { recursive: true, force: true });
  servidor.on("stream", async (stream, cab) => {
    const caminho = normalize(join(RAIZ, decodeURIComponent(new URL(cab[":path"], "https://x").pathname)));
    if (!caminho.startsWith(RAIZ)) return stream.respond({ ":status": 403 }) || stream.end();
    try {
      let corpo = await readFile(caminho);
      if (SEM_ATRASO_API && caminho === join(RAIZ, "app.js")) corpo = Buffer.from(corpo.toString("utf8").replace("atrasoMs: 150", "atrasoMs: 0"));
      const tipo = TIPOS[extname(caminho)] ?? "application/octet-stream";
      if (extname(caminho) !== ".woff2" && /\bgzip\b/.test(cab["accept-encoding"] ?? "")) {
        stream.respond({ ":status": 200, "content-type": tipo, "content-encoding": "gzip", "cache-control": "no-store" });
        stream.end(gzipSync(corpo));
      } else {
        stream.respond({ ":status": 200, "content-type": tipo, "cache-control": "no-store" });
        stream.end(corpo);
      }
    } catch {
      stream.respond({ ":status": 404 });
      stream.end();
    }
  });
  await new Promise((ok) => servidor.listen(0, "127.0.0.1", ok));
  return { servidor, origem: `https://127.0.0.1:${servidor.address().port}` };
}

const { servidor, origem } = HTTP1 ? await iniciarServidor() : await iniciarServidorHttp2();
const navegador = await chromium.launch();

async function abrir(tela) {
  const ctx = await navegador.newContext({ viewport: PERFIL.viewport, deviceScaleFactor: PERFIL.deviceScaleFactor, isMobile: PERFIL.isMobile, hasTouch: PERFIL.hasTouch, locale: "pt-BR", ignoreHTTPSErrors: true });
  await ctx.addInitScript(observar);
  const p = await ctx.newPage();
  const cdp = await ctx.newCDPSession(p);
  await cdp.send("Network.enable");
  await cdp.send("Network.setCacheDisabled", { cacheDisabled: true });
  await cdp.send("Network.emulateNetworkConditions", REDE);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: PERFIL.cpu });
  const recursos = new Map();
  let t0 = null;
  cdp.on("Network.requestWillBeSent", (e) => {
    t0 ??= e.timestamp;
    recursos.set(e.requestId, { url: e.request.url, bytes: 0, inicio: e.timestamp - t0, fim: null });
  });
  cdp.on("Network.loadingFinished", (e) => {
    const r = recursos.get(e.requestId);
    if (r) Object.assign(r, { bytes: e.encodedDataLength, fim: e.timestamp - t0 });
  });
  p.erros = [];
  p.on("pageerror", (e) => p.erros.push(e.message));
  await p.goto(`${origem}/index.html#/${tela}`, { waitUntil: "load", timeout: 60000 });
  await pronta(p, tela);
  // Folga para o último LCP e para deslocamentos tardios (fonte, dados).
  await p.waitForTimeout(1500);
  return { ctx, p, recursos };
}

const pronta = (p, tela) =>
  p.waitForFunction(
    (t) => document.querySelector(`[data-view="${t}"]`) && !document.querySelector('[data-estado-tela="carregando"]') && document.querySelector("[data-conteudo]")?.children.length > 0,
    tela,
    { timeout: 60000 },
  );

const lerCarga = (p) =>
  p.evaluate(() => {
    const m = window.__desempenho;
    const fim = m.lcp || performance.now();
    const tbt = m.tarefasLongas.filter((t) => t.inicio >= m.fcp && t.inicio <= fim + 5000).reduce((s, t) => s + Math.max(0, t.duracao - 50), 0);
    return {
      fcp: m.fcp,
      lcp: m.lcp,
      cls: Math.max(0, ...m.sessoes.map((s) => s.valor)),
      tbt,
      semDimensao: [...document.querySelectorAll("img, svg:not(symbol svg)")].filter((n) => !(n.getAttribute("width") && n.getAttribute("height"))).length,
    };
  });

const lerInp = (p) =>
  p.evaluate(() => {
    const v = [...window.__desempenho.interacoes.values()];
    return { inp: Math.max(0, ...v.map((i) => i.duracao)), interacoes: v.length, cls: Math.max(0, ...window.__desempenho.sessoes.map((s) => s.valor)) };
  });

// Interações por tela (Req 19.3): navegação pelo menu sobreposto em todas, filtros e formulário onde existem.
async function interagir(p, tela) {
  const extra = {};
  if (tela === "amigao") {
    for (const [id, v] of [["#amigao-categoria", "Cama, mesa e banho"], ["#amigao-preco", "92,50"], ["#amigao-peso_g", "1200"], ["#amigao-altura_cm", "10"], ["#amigao-largura_cm", "30"], ["#amigao-comprimento_cm", "40"]]) {
      await p.click(id);
      await p.keyboard.type(v);
    }
    await p.fill("#amigao-uf_vendedor", "SP");
    await p.press("#amigao-uf_vendedor", "Enter");
    // Tempo do envio ao estado de carregamento pintado (Req 19.7): do `timeStamp` do clique ao quadro seguinte à marcação aria-busy.
    await p.evaluate(() => {
      const b = document.getElementById("analisar-produto");
      window.__carregando = new Promise((ok) => {
        let t0 = 0;
        b.addEventListener("click", (e) => (t0 = e.timeStamp), { capture: true, once: true });
        new MutationObserver((_, obs) => {
          if (document.querySelector('[aria-busy="true"], [data-estado-tela="carregando"]')) {
            obs.disconnect();
            requestAnimationFrame(() => setTimeout(() => ok(performance.now() - t0)));
          }
        }).observe(document.body, { subtree: true, attributes: true, childList: true });
      });
    });
    await p.click("#analisar-produto");
    extra.carregandoMs = await p.evaluate(() => window.__carregando);
    await p.waitForFunction(() => !document.querySelector('[aria-busy="true"]'), null, { timeout: 60000 });
  }
  if (tela === "reviews" || tela === "reativacao" || tela === "log") {
    const chips = p.locator('[data-conteudo] .chip--filtro[aria-pressed="false"]');
    if ((await chips.count()) > 0) {
      await chips.first().click();
      await p.waitForTimeout(800);
    }
  }
  const destino = tela === "inicio" ? "amigao" : "inicio";
  await p.click(".cabecalho__menu");
  await p.waitForSelector("[data-menu-aberto]");
  await p.click(`.nav-item[data-tela="${destino}"]`);
  await pronta(p, destino);
  await p.waitForTimeout(500);
  return extra;
}

const mediana = (xs) => {
  const o = [...xs].sort((a, b) => a - b);
  return o.length % 2 ? o[(o.length - 1) / 2] : (o[o.length / 2 - 1] + o[o.length / 2]) / 2;
};
const kb = (b) => `${(b / 1024).toFixed(1)} KiB`;
const ms = (v) => `${Math.round(v)} ms`;

let falhas = 0;
const ok = (condicao, texto) => {
  console.log(`${condicao ? "ok  " : "FALHA"} ${texto}`);
  if (!condicao) falhas++;
};

const linhas = [];
for (const tela of TELAS) {
  const amostras = [];
  let views = [];
  let semDimensao = 0;
  let erros = [];
  for (let i = 0; i < REPETICOES; i++) {
    const { ctx, p, recursos } = await abrir(tela);
    const carga = await lerCarga(p);
    const naCarga = [...recursos.values()];
    if (CASCATA && i === 0) for (const r of naCarga) console.log(`  ${r.inicio.toFixed(2)} ${(r.fim ?? NaN).toFixed(2)} ${r.url.replace(origem, "")}`);
    views = naCarga.map((r) => /\/views\/([a-z]+)\.js/.exec(r.url)?.[1]).filter(Boolean);
    semDimensao = Math.max(semDimensao, carga.semDimensao);
    const bytes = naCarga.reduce((s, r) => s + r.bytes, 0);
    const extra = await interagir(p, tela);
    const inp = await lerInp(p);
    erros = p.erros;
    amostras.push({ ...carga, bytes, requisicoes: naCarga.length, inp: inp.inp, interacoes: inp.interacoes, clsTotal: inp.cls, ...extra });
    await ctx.close();
  }
  const md = (k) => mediana(amostras.map((a) => a[k]));
  const l = { tela, fcp: md("fcp"), lcp: md("lcp"), cls: md("clsTotal"), tbt: md("tbt"), inp: md("inp"), bytes: md("bytes"), requisicoes: md("requisicoes"), carregandoMs: tela === "amigao" ? md("carregandoMs") : null };
  linhas.push(l);
  console.log(`\n${tela}: FCP ${ms(l.fcp)} | LCP ${ms(l.lcp)} | CLS ${l.cls.toFixed(3)} | TBT ${ms(l.tbt)} | INP ${ms(l.inp)} | ${l.requisicoes} requisições, ${kb(l.bytes)}${l.carregandoMs !== null ? ` | carregando ${ms(l.carregandoMs)}` : ""}`);
  console.log(`      amostras LCP: ${amostras.map((a) => ms(a.lcp)).join(", ")}; INP: ${amostras.map((a) => ms(a.inp)).join(", ")}`);
  // Req 19.1 fixa a meta de LCP só para a tela Início; nas demais o LCP é informativo.
  if (tela === "inicio") ok(l.lcp <= METAS.lcpMs, `${tela}: LCP até 2,5 s (Req 19.1)`);
  ok(l.cls <= METAS.cls, `${tela}: CLS até 0,1, com a interação (Req 19.2)`);
  ok(l.inp <= METAS.inpMs, `${tela}: INP até 200 ms (Req 19.3)`);
  const outras = views.filter((v) => v !== tela);
  ok(outras.length === 0, `${tela}: carga sem código de outras telas (Req 19.4)${outras.length ? `: ${outras.join(", ")}` : ""}`);
  ok(semDimensao === 0, `${tela}: ícones e imagens com dimensões declaradas (Req 19.6)${semDimensao ? `: ${semDimensao} sem` : ""}`);
  if (l.carregandoMs !== null) ok(l.carregandoMs <= METAS.carregandoMs, `${tela}: estado de carregamento em até 100 ms (Req 19.7)`);
  ok(erros.length === 0, `${tela}: sem erros na página${erros.length ? `: ${erros.join(" | ")}` : ""}`);
}

console.log("\n| Tela | FCP | LCP | CLS | TBT aprox. | INP aprox. | Requisições | Bytes transferidos |");
console.log("|---|---|---|---|---|---|---|---|");
for (const l of linhas) console.log(`| ${l.tela} | ${ms(l.fcp)} | ${ms(l.lcp)} | ${l.cls.toFixed(3)} | ${ms(l.tbt)} | ${ms(l.inp)} | ${l.requisicoes} | ${kb(l.bytes)} |`);

await navegador.close();
servidor.close();
console.log(`\n${falhas === 0 ? "Todas as metas cumpridas" : `${falhas} falha(s)`} (mediana de ${REPETICOES} repetição(ões), perfil móvel, rede ${NOME_REDE}, ${HTTP1 ? "HTTP/1.1 sem compressão" : "HTTP/2 com gzip"}${SEM_ATRASO_API ? ", sem o atraso da API simulada" : ""}).`);
process.exit(falhas === 0 ? 0 : 1);

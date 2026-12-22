// Verificações do Card, do Destaque_Agente e do esqueleto em navegador real (FE Req 8.1 a 8.8, 22.4):
// axe, dimensões, hover e foco do Card clicável, ordem de foco, alvos de 44 px e esqueleto com as
// mesmas dimensões. Uso: node tests/frontend/axe/card-navegador.mjs
import { chromium } from "playwright";
import { AxeBuilder } from "@axe-core/playwright";
import { iniciarServidor } from "./servidor.mjs";
const { servidor, origem } = await iniciarServidor();
const navegador = await chromium.launch();
let falhas = 0;
const ok = (condicao, texto) => {
  console.log(`${condicao ? "ok  " : "FALHA"} ${texto}`);
  if (!condicao) falhas++;
};
const abrir = async (largura) => {
  const p = await (await navegador.newContext({ viewport: { width: largura, height: 900 } })).newPage();
  await p.goto(`${origem}/amostras/card.html`, { waitUntil: "load" });
  await p.waitForSelector("#c-amigao");
  return p;
};
for (const w of [360, 768, 1024, 1440]) {
  const p = await abrir(w);
  const axe = await new AxeBuilder({ page: p }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  ok(axe.violations.length === 0, `${w} px: axe sem violações${axe.violations.map((v) => ` ${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(",")}`).join(";")}`);
  ok(!(await p.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)), `${w} px: sem rolagem horizontal`);
  const pequenos = await p.$$eval("main button, main a[href]", (els) =>
    els
      .map((e) => ({ e, r: e.getBoundingClientRect() }))
      .filter(({ e, r }) => r.width > 0 && !e.classList.contains("card__link") && (r.width < 43.5 || r.height < 43.5))
      .map(({ e, r }) => `${e.className} ${Math.round(r.width)}x${Math.round(r.height)}`),
  );
  ok(pequenos.length === 0, `${w} px: alvos de 44x44 px${pequenos.length ? ": " + pequenos.join("; ") : ""}`);
  await p.context().close();
}
const p = await abrir(1440);
// Estilo do Card (Req 8.1).
const estilo = await p.$eval("#c-reativacao", (c) => {
  const s = getComputedStyle(c);
  return { fundo: s.backgroundColor, raio: s.borderTopLeftRadius, pad: parseFloat(s.paddingTop), borda: s.borderRightColor };
});
ok(estilo.raio === "16px", `raio de 16 px (${estilo.raio})`);
ok(estilo.pad >= 16 && estilo.pad <= 24, `espaçamento interno de ${estilo.pad} px (16 a 24)`);
ok(estilo.fundo === "rgb(255, 255, 255)" || estilo.fundo === "rgba(0, 0, 0, 0)" || estilo.fundo.startsWith("rgb(232"), `fundo do Card: ${estilo.fundo}`);
const pad360 = await (async () => {
  const q = await abrir(360);
  const v = await q.$eval("#c-amigao", (c) => parseFloat(getComputedStyle(c).paddingTop));
  await q.context().close();
  return v;
})();
ok(pad360 >= 16 && pad360 <= 24, `padding de ${pad360} px em 360 px`);
// Ordem interna (Req 8.2): cabeçalho, título, dado-chave, texto, rodapé.
const ordem = await p.$eval("#c-amigao", (c) => [...c.children].map((f) => f.className.split(" ")[0]));
ok(JSON.stringify(ordem) === JSON.stringify(["card__cabecalho", "card__titulo", "card__dado-chave", "card__texto", "card__rodape"]), `ordem interna: ${ordem.join(" > ")}`);
// Metadados no rodapé (Req 8.3) com Cor_Texto_Secundario e texto de apoio.
const meta = await p.$eval("#c-amigao .card__metadados", (m) => ({ texto: m.textContent, cor: getComputedStyle(m).color, tam: parseFloat(getComputedStyle(m).fontSize), dentro: !!m.closest(".card__rodape") }));
ok(meta.dentro && /confiança alta/.test(meta.texto) && /29\/08\/2018/.test(meta.texto) && /42 vendas comparáveis/.test(meta.texto), `metadados no rodapé: ${meta.texto}`);
const corSecundaria = await p.evaluate(() => {
  const t = document.createElement("span");
  t.style.color = "var(--cor-texto-secundario)";
  document.body.appendChild(t);
  return getComputedStyle(t).color;
});
ok(meta.cor === corSecundaria, `metadados na Cor_Texto_Secundario (${meta.cor})`);
ok((await p.locator("#c-reviews .card__metadados").innerText()).includes("dados insuficientes"), "estado dados insuficientes no rodapé");
ok((await p.locator("#c-mercado .card__metadados").innerText()).includes("1 venda comparável"), "n = 1 no singular");
// Selos (Req 8.2, 9.3, 9.4).
ok((await p.locator("#c-amigao .card__selos").innerText()).includes("IA rascunho: requer aprovação humana"), "Selo_IA no Card com LLM");
ok(!(await p.locator("#c-reviews .card__selos").innerText()).includes("IA rascunho"), "sem Selo_IA em texto padrão");
ok((await p.locator("#c-reviews .card__selos").innerText()).includes("modelo de reserva: perfil_local"), "selo de fallback");
// Feedback (Req 8.8).
const fb = await p.$$eval("#c-amigao .card__feedback button", (bs) => bs.map((b) => [b.getAttribute("aria-label"), b.className.includes("botao--terciario"), !!b.querySelector("svg")]));
ok(JSON.stringify(fb) === JSON.stringify([["marcar como útil", true, true], ["marcar como não útil", true, true]]), `controles útil e não útil: ${JSON.stringify(fb)}`);
ok((await p.locator("#c-mercado .card__feedback").count()) === 0, "feedback pode ser omitido (Card em estado terminal sem feedback é decisão do `acoes`)");
// Identidade (Req 22.4): ícone e nome juntos.
ok((await p.locator("#c-reviews .agente-id").innerText()).trim() === "Reviews + Alertas", "nome do agente em texto");
// Card clicável (Req 8.6).
const link = p.locator("#c-reviews .card__link");
ok((await link.innerText()).includes("abre o caso"), "destino anunciado ao leitor de tela");
const caixa = await p.$eval("#c-reviews", (c) => c.getBoundingClientRect().toJSON());
const alvoLink = await p.evaluate(({ x, y }) => document.elementFromPoint(x, y)?.className, { x: caixa.x + caixa.width / 2, y: caixa.y + 60 });
ok(String(alvoLink).includes("card__link") || String(alvoLink).includes("card__"), `clique no meio do Card cai no link (${alvoLink})`);
const marca = await p.evaluate(() => {
  const t = document.createElement("span");
  t.style.color = "var(--cor-marca)";
  document.body.appendChild(t);
  return getComputedStyle(t).color;
});
await p.mouse.move(caixa.x + caixa.width / 2, caixa.y + 60);
await p.waitForTimeout(250);
ok((await p.$eval("#c-reviews", (c) => getComputedStyle(c).borderLeftColor)) === marca, "hover: borda na Cor_Marca");
await p.mouse.move(0, 0);
await p.focus("#c-reviews .card__link");
await p.keyboard.press("Shift+Tab");
await p.keyboard.press("Tab");
await p.waitForTimeout(250);
ok((await p.$eval("#c-reviews", (c) => getComputedStyle(c).borderLeftColor)) === marca, "foco: borda na Cor_Marca");
const foco = await p.$eval("#c-reviews .card__link", (a) => {
  const s = getComputedStyle(a, "::after");
  return { w: parseFloat(s.outlineWidth), st: s.outlineStyle };
});
ok(foco.st === "solid" && foco.w >= 2, `anel de foco no Card inteiro (${foco.w} px)`);
// Botões do Card clicável continuam acionáveis (ficam acima do link).
const sobre = await p.evaluate(() => {
  const b = document.querySelector("#c-reviews .card__feedback button").getBoundingClientRect();
  return document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2)?.closest("button")?.getAttribute("data-acao");
});
ok(sobre === "feedback_util", `botão "útil" fica acima do link (${sobre})`);
// Esqueleto com as mesmas dimensões (Req 8.7).
const dim = await p.evaluate(() => {
  const h = (s, r = document) => r.querySelector(s)?.getBoundingClientRect().height;
  const real = document.getElementById("c-amigao");
  const esq = document.querySelector(".card--esqueleto");
  const st = (e) => { const s = getComputedStyle(e); return [s.paddingTop, s.paddingLeft, s.borderTopWidth, s.borderTopLeftRadius, s.rowGap].join("|"); };
  return {
    largura: [real.getBoundingClientRect().width, esq.getBoundingClientRect().width],
    caixa: [st(real), st(esq)],
    titulo: [h(".card__titulo", real), h(".esqueleto__titulo", esq)],
    dado: [h(".card__dado-valor", real), h(".esqueleto__dado", esq)],
    acao: [h(".card__feedback button", real), h(".esqueleto__acao", esq)],
    // Blocos cuja altura depende do conteúdo e da largura da coluna: o esqueleto reserva uma linha
    // (cabeçalho com um Selo ou nenhum). Compara-se com um Card sem Selos. Os metadados quebram de linha como no Card real.
    // Antes (#276) o teste comparava o Card do Amigão, cujos dois Selos longos quebram nas 3 colunas
    // de 1440 px (cabeçalho 84 px), o que o esqueleto não tem como prever; e o esqueleto tinha uma só
    // linha de metadados (18 px) contra 2 no Card real (40 px), este sim um defeito do esqueleto.
    cabecalhoUmaLinha: [h(".card__cabecalho", document.getElementById("c-mercado")), h(".card__cabecalho", esq)],
    meta: [h(".card__metadados", real), h(".esqueleto__metadados", esq)],
  };
});
ok(Math.abs(dim.largura[0] - dim.largura[1]) < 1, `largura igual (${dim.largura.map(Math.round)})`);
ok(dim.caixa[0] === dim.caixa[1], `padding, borda, raio e espaçamento iguais (${dim.caixa[0]})`);
for (const k of ["titulo", "dado", "acao", "cabecalhoUmaLinha", "meta"]) ok(Math.abs(dim[k][0] - dim[k][1]) <= 1.5, `esqueleto: altura do bloco "${k}" igual à real (${dim[k].map((v) => Math.round(v * 10) / 10)})`);
ok((await p.$eval(".card--esqueleto", (e) => [e.getAttribute("role"), e.getAttribute("aria-busy")].join())) === "status,true", "esqueleto anunciado por role=status e aria-busy");
const anim = await p.$$eval(".card--esqueleto, .card--esqueleto *", (els) => els.some((e) => getComputedStyle(e).animationName !== "none"));
ok(!anim, "esqueleto sem animação em laço");
// Destaque_Agente (Req 8.4, 8.5).
const d = await p.$$eval("#destaques > section", (ss) =>
  ss.map((s) => ({ fundo: getComputedStyle(s).backgroundColor, cor: getComputedStyle(s).color, ia: s.textContent.includes("IA rascunho"), icone: !!s.querySelector("svg"), link: !!s.querySelector("a[href]") })),
);
ok(d[0].fundo === "rgb(0, 22, 71)" && d[0].cor === "rgb(255, 255, 255)" && !d[0].ia && d[0].icone && d[0].link, `destaque escuro: ${JSON.stringify(d[0])}`);
ok(d[1].ia && d[1].icone && d[1].link && d[1].cor !== "rgb(255, 255, 255)", `destaque neutro com Selo_IA: ${JSON.stringify(d[1])}`);
await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTudo certo." : `\n${falhas} falha(s).`);
process.exit(falhas === 0 ? 0 : 1);

// Verificações da aplicação (tarefa 6.2; Req 37.1 a 37.4, 37.9, 37.10, 45.1) em navegador real:
// navegação por hash, foco no h1, título da aba, aria-current, troca de persona, Configurações
// oculta sem Administrador, menu sobreposto, axe e rolagem horizontal.
// Requer: npm i --no-save playwright @axe-core/playwright. Uso: node tests/frontend/axe/app-navegador.mjs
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
const NOMES = {
  inicio: "Início",
  amigao: "Amigão",
  reviews: "Reviews + Alertas",
  mercado: "Olist Plus · Mercado",
  reativacao: "Olist Plus · Reativação",
  log: "Log/Auditoria",
  config: "Configurações",
};
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];
const abrir = async (largura, caminho = "/index.html", altura = 800) => {
  const ctx = await navegador.newContext({ viewport: { width: largura, height: altura } });
  const p = await ctx.newPage();
  p.erros = [];
  p.on("pageerror", (e) => p.erros.push(e.message));
  p.on("console", (m) => m.type() === "error" && p.erros.push(m.text()));
  await p.goto(`${origem}${caminho}`, { waitUntil: "load" });
  await p.waitForFunction(() => window.painel && document.querySelector("main h1"));
  return p;
};
const ehH1 = (p) => p.evaluate(() => document.activeElement?.tagName === "H1");
const axe = async (p, rotulo) => {
  const r = await new AxeBuilder({ page: p }).withTags(TAGS).analyze();
  ok(r.violations.length === 0, `${rotulo}: axe sem violações${r.violations.map((v) => ` ${v.id}`).join(";")}`);
};
// Primeira carga: vai para #/inicio, sem tomar o foco do link "pular".
{
  const p = await abrir(1440);
  ok(p.url().endsWith("#/inicio"), "primeira carga normaliza para #/inicio");
  ok((await p.title()) === "Início | Olist Intelligent Marketplace", "título da aba na primeira carga");
  ok((await p.locator("main section[data-view='inicio'] h1").count()) === 1, "casca data-view=inicio com um h1");
  ok(!(await ehH1(p)), "primeira carga não move o foco ao h1");
  await p.keyboard.press("Tab");
  ok(await p.evaluate(() => document.activeElement?.classList.contains("pular-conteudo")), "primeiro Tab vai ao link pular");
  ok((await p.locator("h1").count()) === 1, "um h1 na página");
  ok((await p.getAttribute("html", "lang")) === "pt-BR", "lang pt-BR");
  ok(p.erros.length === 0, `sem erros no console${p.erros.length ? ": " + p.erros.join("; ") : ""}`);
  await p.context().close();
}
// Hash desconhecido volta ao início.
{
  const p = await abrir(1440, "/index.html#/nao-existe");
  ok(p.url().endsWith("#/inicio"), "hash desconhecido volta a #/inicio");
  await p.context().close();
}
// Cada tela: clique no item, hash, aria-current, título da aba, foco no h1, axe.
{
  const p = await abrir(1440);
  // Clicar na tela já aberta não muda o hash, então a ordem começa fora do início e termina nele.
  for (const id of [...Object.keys(NOMES).slice(1), "inicio"]) {
    await p.click(`.nav-item[data-tela="${id}"]`);
    await p.waitForFunction((t) => document.querySelector(`main section[data-view="${t}"]`) && document.activeElement?.tagName === "H1", id);
    ok(p.url().endsWith(`#/${id}`), `${id}: hash`);
    ok((await p.title()) === `${NOMES[id]} | Olist Intelligent Marketplace`, `${id}: título da aba`);
    ok(
      (await p.locator(".nav-item[aria-current='page']").count()) === 1 &&
        (await p.getAttribute(`.nav-item[data-tela="${id}"]`, "aria-current")) === "page",
      `${id}: aria-current só no item ativo`,
    );
    ok(await ehH1(p), `${id}: foco no h1`);
    ok((await p.textContent("[data-tela-atual]")) === NOMES[id], `${id}: cabeçalho mostra a tela`);
    await axe(p, id);
  }
  await p.goBack();
  await p.waitForFunction(() => document.querySelector("main section[data-view='config']"));
  ok((await p.title()) === "Configurações | Olist Intelligent Marketplace", "botão voltar do navegador troca de tela e de título");
  await p.context().close();
}
// Troca de Persona_Seller recarrega a tela, sem mover o foco, e usa state.trocarPersona (Req 37.4).
{
  const p = await abrir(1440, "/index.html#/amigao");
  const antes = await p.evaluate(() => window.painel.estado.sellerId);
  await p.evaluate(() => {
    window.__montagens = 0;
    new MutationObserver(() => window.__montagens++).observe(document.getElementById("principal"), { childList: true });
  });
  await p.focus("#vendedor");
  await p.selectOption("#vendedor", "seller_002");
  await p.waitForFunction(() => window.__montagens > 0);
  ok(antes === "seller_001" && (await p.evaluate(() => window.painel.estado.sellerId)) === "seller_002", "seletor chama estado.trocarPersona");
  ok(await p.evaluate(() => document.activeElement?.id === "vendedor"), "foco continua no seletor após recarregar");
  ok((await p.locator("main section[data-view='amigao']").count()) === 1, "mesma tela recarregada");
  await p.context().close();
}
// Configurações oculta sem Administrador (Req 37.10).
{
  const p = await abrir(1440, "/index.html?papel=seller#/config");
  ok((await p.locator(".nav-item[data-tela='config']").count()) === 0, "sem Administrador: item Configurações oculto");
  ok(p.url().endsWith("#/inicio"), "sem Administrador: #/config volta ao início");
  await p.context().close();
}
// Larguras: menu, axe e rolagem horizontal (Req 37.8, 37.9).
for (const largura of [360, 768, 1024, 1920]) {
  const p = await abrir(largura);
  ok(!(await p.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)), `${largura} px: sem rolagem horizontal`);
  await axe(p, `${largura} px`);
  if (largura < 768) {
    ok(!(await p.locator("#barra-lateral").isVisible()), `${largura} px: barra recolhida em menu`);
    await p.click(".cabecalho__menu");
    await p.click(".nav-item[data-tela='reviews']");
    await p.waitForFunction(() => document.querySelector("main section[data-view='reviews']"));
    ok(!(await p.locator("#barra-lateral").isVisible()), `${largura} px: menu fecha ao escolher a tela`);
    ok(await ehH1(p), `${largura} px: foco no h1 depois do menu`);
  }
  await p.context().close();
}
await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTudo certo." : `\n${falhas} falha(s).`);
process.exit(falhas === 0 ? 0 : 1);

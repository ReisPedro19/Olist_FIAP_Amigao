// Verificações da aplicação do Tema_Olist e dos componentes em todas as telas (tarefa FE 3.3; FE Req 21.1, 7.3, 22.2)
// em navegador real, em 360, 768, 1024 e 1920 px: no máximo uma ação primária por contexto (Card, modal, formulário),
// nomes de subagentes só na trilha e no log, Tema_Olist (fonte e cores dos tokens), axe e rolagem horizontal.
// Requer: npm ci e npx playwright install chromium. Uso: node tests/frontend/axe/aplicacao-navegador.mjs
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
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];
const TELAS = ["inicio", "amigao", "reviews", "mercado", "reativacao", "log", "config"];
// Compostos valem em qualquer texto. Os de uma palavra só contam como texto inteiro de um nó (são português comum).
const COMPOSTOS = ["benchmark_preco", "estimador_frete", "risco_logistico", "regras_confianca", "explicador_amigao", "detector_atraso", "mascarador_pii", "decisor_escalonamento", "redator_review", "validador_review", "roteador_risco", "concorrencia_ranking", "explicador_mercado", "perfil_assinante", "redator_mensagem", "validador_mensagem"];
const ISOLADOS = ["normalizador", "classificador", "agendador", "atualidade", "elegibilidade", "segmentacao", "oferta"];
const abrir = async (largura, caminho = "/index.html") => {
  const ctx = await navegador.newContext({ viewport: { width: largura, height: 900 } });
  const p = await ctx.newPage();
  p.erros = [];
  p.on("pageerror", (e) => p.erros.push(e.message));
  p.on("console", (m) => m.type() === "error" && p.erros.push(m.text()));
  await p.goto(`${origem}${caminho}`, { waitUntil: "load" });
  await p.waitForFunction(() => window.painel && document.querySelector("main h1"));
  return p;
};
const pronta = (p) => p.waitForFunction(() => !document.querySelector('[data-estado-tela="carregando"]') && document.querySelector("[data-conteudo]")?.children.length > 0);
const ir = async (p, tela) => {
  await p.evaluate((t) => (location.hash = `#/${t}`), tela);
  await p.waitForFunction((t) => document.querySelector(`[data-view="${t}"]`), tela);
  await pronta(p);
};
/** Contextos com mais de uma ação primária (Card, modal, formulário, seção de agente ou a própria tela). */
const contextosComExcesso = (p) =>
  p.evaluate(() => {
    const contagem = new Map();
    for (const b of document.querySelectorAll(".botao--primario")) {
      const ctx = b.closest(".card, [role=dialog], dialog, form, .secao-agente, .destaque-agente") ?? document.querySelector("main");
      contagem.set(ctx, (contagem.get(ctx) ?? 0) + 1);
    }
    return [...contagem].filter(([, n]) => n > 1).map(([c, n]) => `${c.className || c.tagName}: ${n}`);
  });
/** Subagentes citados fora da trilha: texto visível, atributos e título da aba. */
const subagentesFora = (p) =>
  p.evaluate(
    ({ compostos, isolados }) => {
      const raiz = document.documentElement.cloneNode(true);
      for (const n of raiz.querySelectorAll(".trilha, script, style, template")) n.remove();
      const textos = [document.title];
      const caminhar = (no) => {
        if (no.nodeType === 3) textos.push(no.textContent);
        if (no.nodeType === 1) {
          for (const a of no.attributes) textos.push(a.value);
          for (const f of no.childNodes) caminhar(f);
        }
      };
      caminhar(raiz);
      const norm = (t) => t.toLowerCase();
      return [
        ...compostos.filter((n) => textos.some((t) => norm(t).includes(n) || norm(t).includes(n.replaceAll("_", " ").replace(/ /g, "_")))),
        ...isolados.filter((n) => textos.some((t) => norm(t).trim() === n)),
      ];
    },
    { compostos: COMPOSTOS, isolados: ISOLADOS },
  );
for (const largura of [360, 768, 1024, 1920]) {
  const p = await abrir(largura);
  const r = `${largura}px`;
  // Tema_Olist: fonte e cores vêm dos tokens (valores de tokens.css).
  const tema = await p.evaluate(() => {
    const css = getComputedStyle(document.documentElement);
    return { marinho: css.getPropertyValue("--cor-marinho").trim().toLowerCase(), fonte: getComputedStyle(document.body).fontFamily, lang: document.documentElement.lang };
  });
  ok(tema.marinho === "#001647" && /Plus Jakarta Sans/.test(tema.fonte) && tema.lang === "pt-BR", `${r}: Tema_Olist aplicado (marinho ${tema.marinho}, fonte ${tema.fonte.split(",")[0]})`);
  for (const t of TELAS) {
    await ir(p, t);
    const rot = `${r} ${t}`;
    const excesso = await contextosComExcesso(p);
    ok(excesso.length === 0, `${rot}: no máximo uma ação primária por contexto${excesso.length ? ` (${excesso.join("; ")})` : ""}`);
    // FE Req 22.2: nomes de subagentes valem na trilha, no Log/Auditoria e no Console_Admin (Configurações, tarefa 22.2).
    if (t !== "log" && t !== "config") {
      const achados = await subagentesFora(p);
      ok(achados.length === 0, `${rot}: nomes de subagentes só na trilha${achados.length ? ` (${achados.join(", ")})` : ""}`);
    }
    ok(await p.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `${rot}: sem rolagem horizontal`);
    const a = await new AxeBuilder({ page: p }).withTags(TAGS).analyze();
    ok(a.violations.length === 0, `${rot}: axe sem violações${a.violations.map((v) => ` ${v.id}(${v.impact})`).join(";")}`);
  }
  ok(p.erros.length === 0, `${r}: sem erros no console${p.erros.length ? `: ${p.erros.join(" | ")}` : ""}`);
  await p.context().close();
}
// Trilhas abertas: aí os nomes dos subagentes podem aparecer, e só aí. Modal aberto: uma confirmação.
{
  const p = await abrir(1280);
  await ir(p, "amigao");
  await p.locator(".trilha [data-trilha-botao]").first().click();
  ok((await p.locator('.trilha [data-trilha-botao][aria-expanded="true"] ~ .trilha__etapas:not([hidden]) li').count()) > 0, "trilha aberta mostra as etapas com o subagente");
  ok((await subagentesFora(p)).length === 0, "trilha aberta: nenhum nome fora dela");
  await p.locator('[data-acao="aplicar_preco_sugerido"]').first().click();
  await p.waitForSelector("[role=dialog], dialog");
  ok((await contextosComExcesso(p)).length === 0, "modal de confirmação: no máximo uma ação primária");
  ok((await p.locator("[role=dialog] .botao--primario, dialog .botao--primario").count()) === 1, "modal de confirmação: uma ação primária (confirmar)");
  await p.context().close();
}
// Seller sem Olist Plus e cenários de estado: as regras valem também aí.
for (const cenario of ["vazio", "fallback"]) {
  const p = await abrir(1024, `/index.html?cenario=${cenario}`);
  for (const t of TELAS) {
    await ir(p, t);
    ok((await contextosComExcesso(p)).length === 0 && (["log", "config"].includes(t) || (await subagentesFora(p)).length === 0), `cenário ${cenario} ${t}: uma primária por contexto e subagentes só na trilha`);
  }
  await p.context().close();
}
await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTudo certo." : `\n${falhas} falha(s).`);
process.exit(falhas === 0 ? 0 : 1);

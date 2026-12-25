// Testes da tarefa fe 2.4 (FE Req 8.1 a 8.8, 22.4, 38 da spec principal). O que depende de
// estilo (dimensões, hover, foco, axe) está em axe/card-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { ACOES, AGENTES, EXCECOES_VERBO } from "../../Prototipo/i18n/pt-BR.js";
import { CHAVES_DE_AGENTE, MAX_FRASE_DESTAQUE, card, controlesDeFeedback, destaqueAgente, esqueletoDeCard, metadadosDoCard } from "../../Prototipo/components/card.js";
const base = { agente: "amigao", id: "c1", titulo: "Preço e frete antes de publicar", confianca: "alta", dataReferencia: "2018-08-29", n: 42 };
const html = (o) => paraHtml(card({ ...base, ...o }));
const posicoes = (h, marcas) => marcas.map((m) => h.indexOf(m));
test("ordem interna: cabeçalho, título, dado-chave, texto, rodapé (Req 8.2)", () => {
  const h = html({ dadoChave: "R$ 1.234,56", texto: "Explicação." });
  const p = posicoes(h, ["card__cabecalho", "card__titulo", "card__dado-chave", "card__texto", "card__rodape"]);
  assert.ok(p.every((x) => x >= 0));
  assert.deepEqual([...p].sort((a, b) => a - b), p);
});
test("metadados no rodapé: confiança, Data_Referencia, n e dados insuficientes (Req 8.3)", () => {
  const h = paraHtml(metadadosDoCard({ confianca: "media", dataReferencia: "2018-08-29", n: 1, dadosInsuficientes: true }));
  for (const t of ["confiança média", "29/08/2018", "1 venda comparável", "dados insuficientes"]) assert.ok(h.includes(t), t);
  assert.ok(!paraHtml(metadadosDoCard({ confianca: "alta", n: 12 })).includes("dados insuficientes"));
  assert.throws(() => metadadosDoCard({ confianca: "leve" }), RangeError);
  assert.throws(() => metadadosDoCard({ confianca: "alta", n: -1 }), RangeError);
  assert.throws(() => metadadosDoCard({ confianca: "alta", n: 1.5 }), RangeError);
  const rodape = html({}).slice(html({}).indexOf("card__rodape"));
  assert.ok(rodape.includes("card__metadados"));
});
test("valores do dado-chave e do texto saem exatamente como recebidos, sem cálculo (Painel não calcula)", () => {
  fc.assert(
    fc.property(fc.string({ minLength: 1 }), fc.string({ minLength: 1 }), (dado, texto) => {
      const h = html({ dadoChave: dado, texto });
      const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
      return h.includes(`<strong class="card__dado-valor">${esc(dado)}</strong>`) && h.includes(`<p class="card__texto">${esc(texto)}</p>`);
    }),
    { numRuns: 100 },
  );
});
test("Selo_IA só com texto de LLM; texto padrão, fallback e Modo simulado são selos informativos (Req 9.3, 9.4, 38.2)", () => {
  assert.ok(html({ usaLlm: true }).includes("IA rascunho: requer aprovação humana"));
  assert.ok(!html({ usaLlm: false }).includes("IA rascunho"));
  assert.ok(!html({ usaLlm: true, textoPadrao: true }).includes("IA rascunho"));
  assert.ok(html({ usaLlm: true, textoPadrao: true }).includes("texto padrão, sem IA"));
  assert.ok(html({ fallbackPerfil: "perfil_local" }).includes("modelo de reserva: perfil_local"));
  assert.ok(html({ modoSimulado: true }).includes("Modo simulado"));
});
test("útil e não útil: botões terciários com ícone e rótulo acessível que contém o texto visível (Req 8.8)", () => {
  const h = paraHtml(controlesDeFeedback());
  assert.ok(h.includes('data-acao="feedback_util"') && h.includes('data-acao="feedback_nao_util"'));
  assert.ok(h.includes('aria-label="marcar como útil"') && h.includes('aria-label="marcar como não útil"'));
  assert.equal((h.match(/botao--terciario/g) ?? []).length, 2);
  // A-14 (fe 3.7): rótulos visíveis sem verbo são exceção registrada ao critério 7.4; o contexto vem do grupo e do nome acessível.
  assert.ok(h.includes('role="group"') && h.includes('aria-label="Esta análise foi útil?"'));
  assert.ok(h.includes(">útil</span>") && h.includes(">não útil</span>"));
  assert.ok(ACOES.feedback_util.rotuloAcessivel.includes(ACOES.feedback_util.rotulo) && ACOES.feedback_nao_util.rotuloAcessivel.includes(ACOES.feedback_nao_util.rotulo));
  assert.ok(EXCECOES_VERBO.includes("útil") && EXCECOES_VERBO.includes("não útil"));
  assert.ok(h.includes("sprite.svg#thumbs-up") && h.includes("sprite.svg#thumbs-down"));
  assert.ok(html({}).includes("card__feedback"));
  assert.ok(!html({ feedback: false }).includes("card__feedback"));
});
test("Card clicável: título é um link com destino anunciado; sem href não há link (Req 8.6)", () => {
  const h = html({ href: "#/reviews/c1", destino: "abre o caso" });
  assert.ok(h.includes('<a class="card__link" href="#/reviews/c1">'));
  assert.ok(h.includes("(abre o caso)"));
  assert.ok(h.includes("card--clicavel"));
  assert.ok(!html({}).includes("card__link") && !html({}).includes("card--clicavel"));
});
test("o Card é um artigo nomeado pelo título, com o agente em texto e ícone (Req 22.4)", () => {
  const h = html({ agente: "mercado" });
  assert.ok(h.includes('<article class="card" id="c1" data-agente="mercado" aria-labelledby="c1-titulo">'));
  assert.ok(h.includes('<h3 class="card__titulo" id="c1-titulo">'));
  assert.ok(h.includes("<span>Olist Plus · Mercado</span>") && h.includes("agente-icone"));
  assert.ok(html({ nivelTitulo: 2 }).includes("<h2"));
  assert.throws(() => html({ nivelTitulo: 1 }), RangeError);
  assert.throws(() => html({ agente: "outro" }), RangeError);
  assert.throws(() => html({ titulo: "" }), TypeError);
  assert.deepEqual(CHAVES_DE_AGENTE, Object.keys(AGENTES));
});
test("texto vindo da API nunca vira marcação (sem innerHTML)", () => {
  const ruim = '<img src=x onerror="alert(1)">';
  const h = html({ titulo: ruim, texto: ruim, dadoChave: ruim, fallbackPerfil: ruim, href: '#"><script>' });
  assert.ok(!h.includes("<img") && !h.includes("<script"));
  const fonte = readFileSync(new URL("../../Prototipo/components/card.js", import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  assert.doesNotMatch(fonte, /innerHTML|outerHTML|insertAdjacentHTML/);
});
test("esqueleto: mesma estrutura do Card, anunciado uma vez e sem laço (Req 8.7)", () => {
  const h = paraHtml(esqueletoDeCard({ agente: "amigao" }));
  assert.ok(h.includes('class="card card--esqueleto"') && h.includes('role="status"') && h.includes('aria-busy="true"'));
  assert.equal((h.match(/Carregando o item/g) ?? []).length, 1);
  assert.ok(h.includes("esqueleto__titulo") && h.includes("esqueleto__dado") && h.includes("esqueleto__metadados"));
  assert.ok(!paraHtml(esqueletoDeCard({ comDadoChave: false })).includes("esqueleto__dado"));
  assert.equal((paraHtml(esqueletoDeCard({ linhasDeTexto: 5 })).match(/esqueleto__linha/g) ?? []).length, 5);
});
test("esqueleto: metadados em três blocos que quebram de linha como os do Card (#276, Req 8.7)", () => {
  const h = paraHtml(esqueletoDeCard({ agente: "amigao" }));
  // Um bloco por metadado real (confiança, data de referência, amostra), dentro de um contêiner próprio.
  assert.equal((h.match(/esqueleto__meta-(confianca|data|amostra)/g) ?? []).length, 3);
  assert.ok(h.includes("esqueleto__metadados"));
  // O CSS faz o contêiner quebrar de linha com o mesmo espaçamento de `.card__metadados`; sem isso o
  // rodapé do esqueleto ficaria com 1 linha (18 px) contra 2 linhas (40 px) do Card nas colunas estreitas.
  const css = readFileSync(new URL("../../Prototipo/components/card.css", import.meta.url), "utf8");
  const bloco = (seletor) => css.match(new RegExp(`\\n${seletor.replace(".", "\\.")} \\{([^}]*)\\}`))?.[1] ?? "";
  const esq = bloco(".esqueleto__metadados");
  const real = bloco(".card__metadados");
  assert.match(esq, /display:\s*flex/);
  assert.match(esq, /flex-wrap:\s*wrap/);
  assert.equal(esq.match(/gap:[^;]+;/)?.[0], real.match(/gap:[^;]+;/)?.[0]);
  assert.match(esq, /font-size:\s*var\(--texto-meta\)/);
});
test("Destaque_Agente: ícone, frase de até 160 caracteres e link; Selo_IA só com LLM (Req 8.4, 8.5)", () => {
  const acao = { rotulo: "ver casos", href: "#/reviews" };
  const h = paraHtml(destaqueAgente({ agente: "reviews", frase: "Há 3 casos com severidade alta.", acao }));
  assert.ok(h.includes("superficie-escura") && h.includes("agente-icone") && h.includes('<a class="destaque-agente__acao" href="#/reviews">ver casos</a>'));
  assert.ok(!h.includes("IA rascunho"));
  assert.ok(paraHtml(destaqueAgente({ agente: "reviews", frase: "x", acao, usaLlm: true })).includes("IA rascunho"));
  assert.ok(paraHtml(destaqueAgente({ agente: "reviews", frase: "x", acao, variante: "neutro" })).includes("superficie-neutra"));
  assert.doesNotThrow(() => destaqueAgente({ agente: "reviews", frase: "a".repeat(MAX_FRASE_DESTAQUE), acao }));
  assert.throws(() => destaqueAgente({ agente: "reviews", frase: "a".repeat(MAX_FRASE_DESTAQUE + 1), acao }), RangeError);
  assert.throws(() => destaqueAgente({ agente: "reviews", frase: "x", acao: { rotulo: "ver" } }), TypeError);
  assert.throws(() => destaqueAgente({ agente: "reviews", frase: "x", acao, variante: "azul" }), RangeError);
  fc.assert(
    fc.property(fc.string({ minLength: 1, maxLength: 400 }), (frase) => {
      if (frase.trim() === "") return true;
      const longa = [...frase].length > MAX_FRASE_DESTAQUE;
      try {
        destaqueAgente({ agente: "amigao", frase, acao });
        return !longa;
      } catch (e) {
        return longa && e instanceof RangeError;
      }
    }),
    { numRuns: 150 },
  );
});
test("card.css só usa Tokens_Design: sem cor, duração nem medida de espaço literal (FE Req 1.3)", () => {
  const css = readFileSync(new URL("../../Prototipo/components/card.css", import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  assert.doesNotMatch(css, /#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(/i);
  assert.doesNotMatch(css, /\b\d+(\.\d+)?m?s\b/);
  assert.deepEqual([...new Set([...css.matchAll(/:\s*\d+(\.\d+)?px/g)].map((m) => m[0]))], [": 1px", ": 4px", ": 767px"]); // bordas e o ponto de quebra de @media
  assert.doesNotMatch(css, /animation:|@keyframes/, "esqueleto sem animação em laço (Req 18.2)");
});
test("dado-chave em frase usa a classe da escala de título; número curto não (fe 3.8, FE Req 8.2)", () => {
  assert.ok(html({ dadoChave: "88 concorrentes e 50% da receita nos maiores sellers." }).includes("card__dado-chave--frase"));
  assert.ok(!html({ dadoChave: "R$ 12.345,67" }).includes("card__dado-chave--frase"));
  assert.ok(html({ dadoChave: "88 concorrentes e 50% da receita nos maiores sellers." }).includes("88 concorrentes e 50% da receita nos maiores sellers."));
});

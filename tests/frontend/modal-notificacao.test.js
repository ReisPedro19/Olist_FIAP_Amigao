// Testes da tarefa fe 2.8 (FE Req 12.1 a 12.7). Foco, Esc, região dinâmica e pausa por ponteiro ou foco
// em navegador real estão em axe/modal-navegador.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { ACOES } from "../../Prototipo/i18n/pt-BR.js";
import { ACOES_COM_CONFIRMACAO, modalDeConfirmacao, opcoesDaConfirmacao, requerConfirmacao } from "../../Prototipo/components/modal.js";
import { DURACAO_MINIMA_MS, DURACAO_PADRAO_MS, duracaoDaNotificacao, notificacao, regiaoDeNotificacoes, temporizadorPausavel } from "../../Prototipo/components/notificacao.js";
const ler = (c) => readFileSync(new URL(`../../Prototipo/${c}`, import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
/** Relógio falso: o tempo só anda quando o teste manda. */
function relogioFalso() {
  let agora = 0;
  let proximo = 1;
  const tarefas = new Map();
  return {
    agora: () => agora,
    esperar: (fn, ms) => (tarefas.set(proximo, { fn, quando: agora + ms }), proximo++),
    cancelar: (id) => tarefas.delete(id),
    avancar(ms) {
      const alvo = agora + ms;
      for (;;) {
        const devidas = [...tarefas.entries()].filter(([, t]) => t.quando <= alvo).sort((a, b) => a[1].quando - b[1].quando);
        if (devidas.length === 0) break;
        const [id, t] = devidas[0];
        tarefas.delete(id);
        agora = t.quando;
        t.fn();
      }
      agora = alvo;
    },
  };
}
test("modal: título, texto, ação primária e cancelar, com papel dialog nomeado e descrito (Req 12.1)", () => {
  const h = paraHtml(modalDeConfirmacao({ id: "m", titulo: "Escalar este caso?", texto: "O caso vai para atendimento humano.", rotuloConfirmar: "escalar caso" }));
  assert.ok(h.includes('role="dialog"') && h.includes('aria-modal="true"') && h.includes('aria-labelledby="m-titulo"') && h.includes('aria-describedby="m-texto"'));
  assert.ok(h.includes('<h2 class="modal__titulo" id="m-titulo">Escalar este caso?</h2>'));
  assert.ok(h.indexOf("m-cancelar") < h.indexOf("m-confirmar"));
  assert.match(h, /id="m-confirmar"/);
  assert.ok(h.includes("botao--primario") && h.includes("botao--secundario") && !h.includes("botao--destrutivo"));
  assert.ok(paraHtml(modalDeConfirmacao({ titulo: "t", texto: "x", rotuloConfirmar: "rejeitar rascunho", destrutivo: true })).includes("botao--destrutivo"));
  assert.throws(() => modalDeConfirmacao({ titulo: "t" }), TypeError);
});
test("ações críticas pedem confirmação: preço sugerido, aprovar, escalar, opt-out e rollback (Req 12.4)", () => {
  for (const a of ["aplicar_preco_sugerido", "aprovar", "escalar", "registrar_pedido_opt_out", "rollback_configuracao"]) assert.ok(requerConfirmacao(a), a);
  for (const a of ["editar", "ajustar_preco", "feedback_util", "seguir", "gerar_rascunho", "ignorar_recomendacao"]) assert.ok(!requerConfirmacao(a), a);
  assert.deepEqual(
    ACOES_COM_CONFIRMACAO.filter((a) => ACOES[a]).sort(),
    Object.keys(ACOES).filter((a) => ACOES[a].confirmacao).sort(),
    "toda ação do glossário com `confirmacao` está na lista",
  );
});
test("opções da confirmação vêm do glossário; aprovar mensagem usa o rótulo do tipo de Card (Req 12.4)", () => {
  const o = opcoesDaConfirmacao("aplicar_preco_sugerido");
  assert.deepEqual([o.titulo, o.rotuloConfirmar, o.destrutivo], ["Aplicar o preço sugerido?", "aplicar preço sugerido", false]);
  assert.equal(opcoesDaConfirmacao("aprovar").rotuloConfirmar, "aprovar resposta");
  assert.equal(opcoesDaConfirmacao("aprovar", { tipoDeCard: "reativacao_mensagem" }).rotuloConfirmar, "aprovar mensagem");
  const r = opcoesDaConfirmacao("rollback_configuracao");
  assert.deepEqual([r.rotuloConfirmar, r.destrutivo], ["reverter configuração", true]);
  assert.throws(() => opcoesDaConfirmacao("editar"), RangeError);
  for (const a of ACOES_COM_CONFIRMACAO) assert.doesNotThrow(() => paraHtml(modalDeConfirmacao({ id: a, ...opcoesDaConfirmacao(a) })), a);
});
test("duração mínima de 5 s (Req 12.5)", () => {
  assert.equal(DURACAO_MINIMA_MS, 5000);
  assert.ok(DURACAO_PADRAO_MS >= DURACAO_MINIMA_MS);
  assert.equal(duracaoDaNotificacao(1000), 5000);
  assert.equal(duracaoDaNotificacao(8000), 8000);
  assert.equal(duracaoDaNotificacao(Number.NaN), DURACAO_PADRAO_MS);
  fc.assert(fc.property(fc.integer({ min: -1e6, max: 1e6 }), (ms) => duracaoDaNotificacao(ms) >= DURACAO_MINIMA_MS), { numRuns: 100 });
});
test("temporizador expira depois da duração e uma só vez", () => {
  const r = relogioFalso();
  let n = 0;
  temporizadorPausavel({ duracao: 5000, aoExpirar: () => n++, relogio: r });
  r.avancar(4999);
  assert.equal(n, 0);
  r.avancar(1);
  assert.equal(n, 1);
  r.avancar(60000);
  assert.equal(n, 1);
  assert.throws(() => temporizadorPausavel({ duracao: 0, aoExpirar() {} }), RangeError);
});
test("pausar congela o tempo e retomar continua de onde parou (Req 12.7)", () => {
  const r = relogioFalso();
  let n = 0;
  const t = temporizadorPausavel({ duracao: 5000, aoExpirar: () => n++, relogio: r });
  r.avancar(3000);
  t.pausar();
  assert.equal(t.restante(), 2000);
  r.avancar(100000);
  assert.equal(n, 0);
  assert.equal(t.restante(), 2000);
  t.retomar();
  r.avancar(1999);
  assert.equal(n, 0);
  r.avancar(1);
  assert.equal(n, 1);
});
test("cancelar impede a expiração; pausar e retomar repetidos não mudam nada", () => {
  const r = relogioFalso();
  let n = 0;
  const t = temporizadorPausavel({ duracao: 5000, aoExpirar: () => n++, relogio: r });
  t.retomar();
  t.pausar();
  t.pausar();
  t.retomar();
  t.retomar();
  r.avancar(5000);
  assert.equal(n, 1);
  const c = temporizadorPausavel({ duracao: 5000, aoExpirar: () => n++, relogio: r });
  c.cancelar();
  r.avancar(10000);
  assert.equal(n, 1);
});
test("propriedade: com qualquer sequência de pausas, a notificação fica em andamento pelo menos a duração (Req 12.5, 12.7)", () => {
  const passo = fc.oneof(
    fc.record({ tipo: fc.constant("andar"), ms: fc.integer({ min: 0, max: 3000 }) }),
    fc.record({ tipo: fc.constant("pausar") }),
    fc.record({ tipo: fc.constant("retomar") }),
  );
  fc.assert(
    fc.property(fc.integer({ min: 5000, max: 9000 }), fc.array(passo, { maxLength: 40 }), (duracao, passos) => {
      const r = relogioFalso();
      let expirou = false;
      let emAndamento = 0; // tempo acumulado com o temporizador rodando
      let rodando = true;
      const t = temporizadorPausavel({ duracao, aoExpirar: () => (expirou = true), relogio: r });
      for (const p of passos) {
        if (p.tipo === "andar") {
          const antes = emAndamento;
          if (rodando && !expirou) emAndamento += p.ms;
          r.avancar(p.ms);
          // nunca expira antes de a duração completa ter passado em andamento
          if (expirou && emAndamento < duracao && antes < duracao) return false;
        } else if (p.tipo === "pausar") {
          t.pausar();
          rodando = false;
        } else {
          t.retomar();
          rodando = !expirou;
        }
      }
      if (!expirou) return emAndamento < duracao || !rodando;
      return emAndamento >= duracao;
    }),
    { numRuns: 300 },
  );
});
test("notificação: texto, ícone por tipo, 'desfazer' só se reversível e fechar com rótulo acessível (Req 12.5, 12.6)", () => {
  const h = paraHtml(notificacao({ id: "n1", texto: "Preço aplicado.", tipo: "sucesso", desfazer: true }));
  assert.ok(h.includes("Preço aplicado.") && h.includes("sprite.svg#circle-check") && h.includes('data-acao="desfazer"') && h.includes('data-acao="fechar"'));
  assert.ok(h.includes('aria-label="fechar aviso"') && h.includes("superficie-escura"));
  assert.ok(!paraHtml(notificacao({ id: "n2", texto: "x" })).includes("desfazer"));
  assert.ok(paraHtml(notificacao({ texto: "x", tipo: "erro" })).includes("sprite.svg#circle-x"));
  assert.throws(() => notificacao({ texto: "x", tipo: "perigo" }), RangeError);
  assert.throws(() => notificacao({}), TypeError);
});
test("região de notificações é dinâmica e educada (Req 12.5)", () => {
  const h = paraHtml(regiaoDeNotificacoes());
  assert.ok(h.includes('role="status"') && h.includes('aria-live="polite"') && h.includes('aria-label="Notificações"'));
});
test("texto de fora não vira marcação e o código não usa innerHTML", () => {
  const ruim = '<img src=x onerror="alert(1)">';
  assert.ok(!paraHtml(notificacao({ texto: ruim })).includes("<img"));
  assert.ok(!paraHtml(modalDeConfirmacao({ titulo: ruim, texto: ruim, rotuloConfirmar: "confirmar" })).includes("<img"));
  for (const f of ["components/modal.js", "components/notificacao.js"]) assert.doesNotMatch(ler(f), /innerHTML|outerHTML|insertAdjacentHTML/, f);
});
test("modal.css e notificacao.css: só Tokens_Design, raio de 20 px e sombra média (Req 12.1)", () => {
  const m = ler("components/modal.css");
  const n = ler("components/notificacao.css");
  for (const css of [m, n]) {
    assert.doesNotMatch(css, /#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(/i, "cor literal");
    assert.doesNotMatch(css, /\b\d+(\.\d+)?m?s\b/, "duração literal");
  }
  assert.match(m, /\.modal \{[^}]*border-radius: var\(--raio-lg\)/);
  assert.match(m, /\.modal \{[^}]*box-shadow: var\(--sombra-media\)/);
});

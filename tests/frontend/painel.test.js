// Testes de exemplo do Painel (tarefa principal 23.7; Req 37.1, 37.2, 37.3, 37.4, 37.9, 37.10, 38.3, 38.4, 38.5, 38.6,
// 38.7, 26.5). Montam o Painel inteiro (`iniciarApp`) em Node, num DOM mínimo (`dom-minimo.mjs`), e passam por todas
// as telas nos dois modos de API:
//  - "simulada": `criarApiSimulada` direto, como no Prototipo_Navegavel;
//  - "real": `api-real.js` (`prepararApiReal`) contra o servidor HTTP falso de `api-falsa-http.mjs`, em 127.0.0.1 e
//    porta livre, com a mesma simulada atrás das rotas do contrato. Sem rede externa e sem credenciais.
// Cada modo roda com a página do Administrador e com a do seller. O relógio da simulação é fixo na Data_Referencia.
//
// Os testes de componente e de tela isolada já cobrem o conteúdo de cada Card (amigao-tela, reviews-tela, mercado,
// reativacao, log, config) e as funções puras da navegação (app, layout). Aqui o foco é o Painel montado: barra
// lateral, cabeçalho, troca de persona, menu abaixo de 768 px, Configurações oculta, estados de cada tela (normal,
// vazio, erro com "tentar de novo", carregando e sem permissão), PII mascarada e feedback "útil" registrado no log.
// Foco, contraste, axe e larguras reais continuam nos scripts `axe/*-navegador.mjs`.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { OPERACOES, conferirContrato } from "../../Prototipo/api.js";
import { ErroDaApi, criarApiSimulada } from "../../Prototipo/api-simulada.js";
import { iniciarApp, prepararApiReal } from "../../Prototipo/app.js";
import { ID_DAS_TELAS, nomeDaTela } from "../../Prototipo/components/layout.js";
import { ACAO_CONCLUIDA, AMIGAO, CARD, ERROS, ESTADOS_TELA, NAVEGACAO, PAGINA, TITULOS, tituloDaAba } from "../../Prototipo/i18n/pt-BR.js";
import { formatarData } from "../../Prototipo/lib/formatacao.js";
import { criarEstado } from "../../Prototipo/state.js";
import { TEXTOS } from "../../Prototipo/views/_textos.js";
import { iniciarServidorHttp, json, rotasDaSimulada } from "./api-falsa-http.mjs";
import { criarDocumento, disparar } from "./dom-minimo.mjs";

const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const DATA_REF = DADOS.meta.data_referencia;
const RELOGIO = () => `${DATA_REF}T12:00:00+00:00`;
const SELLER = "seller_001";
const OUTRO = DADOS.personas.find((p) => p.seller_id !== SELLER).seller_id;
const MODOS = ["simulada", "real"];
const PAPEIS = ["administrador", "seller"];
const TELAS_DO_SELLER = ID_DAS_TELAS.filter((t) => t !== "config");

// ---- Falhas injetadas (as mesmas nos dois modos) ----

/** Operações que o Painel precisa para abrir (sessão, personas e contexto) e o stream: nunca falham nem esperam. */
const SEMPRE = new Set(["listarSellers", "obterSessao", "obterContexto", "assinarEventos"]);
const ROTAS_SEMPRE = [/^\/v1\/sellers$/, /^\/v1\/sessao$/, /^\/v1\/contexto$/, /^\/v1\/stream\/eventos$/];
/** Operações e rotas só do Administrador (Console_Admin e as abas de Administrador do Log/Auditoria). */
const SO_ADMIN = new Set([
  "consultarMetricas",
  "consultarIndicadores",
  "listarPdca",
  "listarAnaliseHumana",
  "decidirAnaliseHumana",
  "obterConfigAgente",
  "atualizarConfigAgente",
  "obterConfigEfetiva",
  "listarVersoesConfig",
  "reverterConfigAgente",
  "listarPerfisLlm",
  "criarPerfilLlm",
  "atualizarPerfilLlm",
  "testarPerfilLlm",
  "alternarModoSimulado",
  "consultarOrcamentoLlm",
]);
const ROTAS_SO_ADMIN = [/^\/v1\/admin\//, /^\/v1\/metricas$/, /^\/v1\/indicadores$/, /^\/v1\/analise-humana/];
const ERRO_500 = { status: 500, codigo: "ERRO_INTERNO", mensagem: "Falha injetada pelo teste.", correlacao: "c-teste-500" };
const ERRO_403 = { status: 403, codigo: "ACESSO_NEGADO", mensagem: "Sem permissão (teste).", correlacao: "c-teste-403" };

/**
 * `controle.falhar` faz toda leitura de tela responder 500; `controle.negar` faz as operações do Administrador
 * responderem 403; `controle.segurar` (uma promessa) segura as respostas até ser resolvida.
 */
const novoControle = () => {
  const c = { falhar: false, negar: false, segurar: null, soltar: () => {} };
  c.prender = () => {
    c.segurar = new Promise((ok) => {
      c.soltar = () => {
        c.segurar = null;
        ok();
      };
    });
  };
  return c;
};

/** API simulada com as falhas do `controle` (modo "simulada"). */
function simuladaComControle(sim, controle) {
  return new Proxy(sim, {
    get(alvo, nome) {
      const valor = alvo[nome];
      if (typeof valor !== "function" || !OPERACOES.includes(nome) || SEMPRE.has(nome)) return valor;
      return async (...args) => {
        if (controle.segurar) await controle.segurar;
        if (controle.falhar) throw new ErroDaApi(ERRO_500);
        if (controle.negar && SO_ADMIN.has(nome)) throw new ErroDaApi(ERRO_403);
        return valor.apply(alvo, args);
      };
    },
  });
}

/** Tratador HTTP com as falhas do `controle` na frente das rotas do contrato (modo "real"). */
function tratadorComControle(tratar, controle) {
  return async (req, res, texto) => {
    const caminho = new URL(req.url, "http://falso").pathname;
    if (!ROTAS_SEMPRE.some((r) => r.test(caminho))) {
      if (controle.segurar) await controle.segurar;
      const corpo = (e) => ({ codigo: e.codigo, mensagem: e.mensagem, correlacao: e.correlacao, detalhes: [] });
      if (controle.falhar) return json(res, 500, corpo(ERRO_500));
      if (controle.negar && ROTAS_SO_ADMIN.some((r) => r.test(caminho))) return json(res, 403, corpo(ERRO_403));
    }
    return tratar(req, res, texto);
  };
}

// ---- Montagem do Painel ----

const pausa = (ms = 0) => new Promise((ok) => setTimeout(ok, ms));
async function esperarAte(condicao, descricao, ms = 4000) {
  const fim = Date.now() + ms;
  while (!condicao()) {
    if (Date.now() > fim) assert.fail(`tempo esgotado esperando: ${descricao}`);
    await pausa(5);
  }
}

/**
 * Abre o Painel no `modo` e no `papel` pedidos. Devolve o documento, o painel, o registro das requisições HTTP (modo
 * real), o `controle` das falhas e `ir(tela)`, que navega e espera a tela sair do "carregando".
 */
async function abrirPainel({ modo = "simulada", papel = "administrador", cenario = "normal", largura = 1280, hash = "#/inicio", dados = DADOS } = {}) {
  const controle = novoControle();
  const sim = criarApiSimulada({ dados: structuredClone(dados), relogio: RELOGIO, cenario, gerarCorrelacao: () => "c-painel", agendaChat: () => Promise.resolve() });
  const estado = criarEstado();
  const registro = [];
  let servidor = null;
  let api;
  let sessao;
  let contexto;
  if (modo === "real") {
    servidor = await iniciarServidorHttp(tratadorComControle(rotasDaSimulada(sim, { registro }), controle));
    ({ api, sessao, contexto } = await prepararApiReal({ estado, base: servidor.origem, pedidoAdmin: papel === "administrador", persona: papel === "seller" ? SELLER : null }));
  } else {
    api = conferirContrato(simuladaComControle(sim, controle));
    sessao = await api.obterSessao({ papel, sellerId: SELLER });
    estado.trocarPersona(SELLER);
  }
  const doc = criarDocumento({ largura, hash });
  const painel = await iniciarApp(doc, { api, sessao, contexto, estado });
  const main = doc.getElementById("principal");
  const carregando = () => main.querySelector('[data-estado-tela="carregando"]') !== null;
  const tela = () => main.querySelector("[data-view]")?.getAttribute("data-view") ?? null;
  const pronta = async (esperada) => {
    await esperarAte(() => tela() === esperada && painel.telaAtual() === esperada && !carregando(), `tela ${esperada} carregada`);
    // Um ciclo a mais para respostas paralelas da mesma tela (abas, resumo e fila).
    await pausa(5);
    await esperarAte(() => !carregando(), `tela ${esperada} sem carregando`);
  };
  await pronta(hash.slice(2) || "inicio");
  return {
    doc,
    janela: doc.defaultView,
    main,
    painel,
    estado,
    registro,
    controle,
    tela,
    pronta,
    /** Abre a tela `id`. Se ela já está aberta, recarrega (o hash igual não dispara `hashchange`). */
    abrir(id) {
      if (painel.telaAtual() === id) painel.recarregar();
      else painel.irPara(id);
    },
    async ir(id, esperada = id) {
      this.abrir(id);
      await pronta(esperada);
    },
    async fechar() {
      controle.soltar();
      painel.desligar();
      await servidor?.fechar();
    },
  };
}

/** Roda `corpo(p)` com o Painel aberto e sempre fecha o servidor e o stream. */
async function comPainel(opcoes, corpo) {
  const p = await abrirPainel(opcoes);
  try {
    await corpo(p);
  } finally {
    await p.fechar();
  }
}

// ---- Leitura do que o usuário vê ----

/** Texto visível de `raiz`: nós de texto fora de `aria-hidden` e de `hidden`, mais rótulos, dicas e placeholders. */
function textoVisivel(raiz) {
  const partes = [];
  const andar = (n) => {
    if (n.nodeType === 3) return partes.push(n.data);
    if (n.hasAttribute?.("hidden") || n.getAttribute?.("aria-hidden") === "true") return;
    for (const a of ["aria-label", "title", "placeholder", "alt"]) if (n.getAttribute?.(a)) partes.push(n.getAttribute(a));
    n.childNodes.forEach(andar);
  };
  andar(raiz);
  return partes.join(" ").replace(/\s+/g, " ");
}
/** Estados de tela (`data-estado-tela`) dentro de `raiz`. */
const estadosDe = (raiz) => raiz.querySelectorAll("[data-estado-tela]").map((e) => e.getAttribute("data-estado-tela"));
const estadoPrincipal = (p) => p.main.querySelector("[data-conteudo] > [data-estado-tela]") ?? p.main.querySelector("[data-estado-tela]");

// Vazamentos de interface em inglês ou de valor técnico (Req 37.1, 26.5). "TO" (Tocantins) e "no" (português) não entram.
const INGLES = /\b(Loading|Error|Retry|Submit|Cancel|Settings|Search|Next|Previous|Close|Save|Delete|Send|Failed|Unknown|Yes|the|and)\b/;
const VALOR_TECNICO = /\bundefined\b|\bNaN\b|\[object Object\]|Invalid Date|\bnull\b/;
// Identificadores técnicos (snake_case). Só a trilha, o log e o Console_Admin podem mostrá-los (FE Req 14.8, 22.2).
const SNAKE = /\b[a-z][a-z0-9]*_[a-z0-9_]+\b/g;
// PII crua: e-mail, CPF, telefone e CEP (Req 38.3). O cliente só aparece como "<mascarado>" ou `cliente_pseudo`.
const PII = [
  [/[\w.+-]+@[\w-]+\.[\w.]+/, "e-mail"],
  [/\b\d{3}\.\d{3}\.\d{3}-\d{2}\b/, "CPF"],
  [/\(?\b\d{2}\)?\s?9?\d{4}-\d{4}\b/, "telefone"],
  [/\b\d{5}-\d{3}\b/, "CEP"],
];
// `cliente_pseudo` inteiro: só o log do Administrador o mostra. As telas dos agentes usam `····` + 4 caracteres.
const PSEUDO_INTEIRO = /cp1_[0-9a-f]{8,}/;

// ---- Req 37.1, 26.5: textos em pt-BR ----

for (const modo of MODOS) {
  for (const papel of PAPEIS) {
    test(`Req 37.1, 26.5 [${modo}, ${papel}]: toda tela aberta só mostra texto em pt-BR, sem valor técnico nem identificador fora da trilha`, async () => {
      await comPainel({ modo, papel }, async (p) => {
        for (const id of papel === "administrador" ? ID_DAS_TELAS : TELAS_DO_SELLER) {
          await p.ir(id);
          const texto = textoVisivel(p.doc.body);
          assert.doesNotMatch(texto, INGLES, `${id}: texto em inglês`);
          assert.doesNotMatch(texto, VALOR_TECNICO, `${id}: valor técnico na tela`);
          assert.equal(p.doc.title, tituloDaAba(nomeDaTela(id)), `${id}: título da aba`);
          assert.equal(p.doc.querySelector("[data-tela-atual]").textContent, nomeDaTela(id), `${id}: nome no cabeçalho`);
          assert.equal(p.main.querySelector("h1").textContent, TITULOS[id], `${id}: h1`);
          if (!["log", "config"].includes(id)) {
            const semTrilha = p.main.querySelectorAll("[data-conteudo] > *").filter((n) => !n.matches(".trilha"));
            const fora = semTrilha.flatMap((n) => {
              const clone = textoVisivel(n);
              const trilhas = n.querySelectorAll(".trilha").map(textoVisivel).join(" ");
              return (clone.match(SNAKE) ?? []).filter((s) => !trilhas.includes(s));
            });
            assert.deepEqual(fora, [], `${id}: identificador técnico fora da trilha`);
          }
        }
      });
    });
  }
}

// ---- Req 37.2, 37.10: barra lateral e Configurações só para o Administrador ----

for (const modo of MODOS) {
  for (const papel of PAPEIS) {
    test(`Req 37.2, 37.10 [${modo}, ${papel}]: itens da barra lateral na ordem, Olist Plus com Mercado e Reativação, Configurações só para o Administrador`, async () => {
      await comPainel({ modo, papel }, async (p) => {
        const itens = p.doc.querySelectorAll("#barra-lateral .nav-item[data-tela]");
        const esperadas = papel === "administrador" ? ID_DAS_TELAS : TELAS_DO_SELLER;
        assert.deepEqual(
          itens.map((a) => a.getAttribute("data-tela")),
          esperadas,
        );
        assert.deepEqual(
          itens.map((a) => a.querySelector(".nav-item__rotulo").textContent),
          ["Início", "Amigão", "Reviews + Alertas", "Mercado", "Reativação", "Log/Auditoria", "Configurações"].slice(0, esperadas.length),
        );
        const grupo = p.doc.querySelector('#barra-lateral [role="group"][aria-labelledby="nav-grupo-olist-plus"]');
        assert.equal(p.doc.getElementById("nav-grupo-olist-plus").textContent, "Olist Plus");
        assert.deepEqual(
          grupo.querySelectorAll(".nav-item").map((a) => a.getAttribute("data-tela")),
          ["mercado", "reativacao"],
        );
        assert.equal(p.doc.querySelector('.nav-item[data-tela="config"]') !== null, papel === "administrador");
        // Clicar em cada item abre a tela, com aria-current só no item ativo e o nome no cabeçalho.
        for (const a of itens) {
          const id = a.getAttribute("data-tela");
          a.click();
          await p.pronta(id);
          assert.deepEqual(
            p.doc.querySelectorAll('.nav-item[aria-current="page"]').map((x) => x.getAttribute("data-tela")),
            [id],
          );
          assert.equal(p.doc.querySelector("[data-tela-atual]").textContent, nomeDaTela(id));
        }
      });
    });
  }
  test(`Req 37.10 [${modo}]: o seller que digita #/config volta ao Início e o Painel não chama nenhuma operação do Administrador`, async () => {
    await comPainel({ modo, papel: "seller" }, async (p) => {
      const chamadasAntes = p.registro.length;
      p.janela.location.hash = "#/config";
      await p.pronta("inicio");
      assert.equal(p.janela.location.hash, "#/inicio");
      assert.equal(p.doc.querySelector('[data-view="config"]'), null);
      if (modo === "real") {
        const admin = p.registro.slice(chamadasAntes).filter((r) => ROTAS_SO_ADMIN.some((x) => x.test(r.caminho)));
        assert.deepEqual(admin, []);
        assert.ok(p.registro.every((r) => r.cabecalhos["x-demo-usuario"] === `seller:${SELLER}`), "toda requisição vai com a identidade do seller");
      }
    });
  });
  test(`Req 37.10 [${modo}]: o Administrador abre Configurações direto pelo hash`, async () => {
    await comPainel({ modo, papel: "administrador", hash: "#/config" }, async (p) => {
      assert.equal(p.tela(), "config");
      assert.deepEqual(estadosDe(p.main).filter((e) => e === "acesso-negado" || e === "erro"), []);
    });
  });
}

// ---- Req 37.3: cabeçalho ----

for (const modo of MODOS) {
  test(`Req 37.3 [${modo}]: cabeçalho com seletor de Persona_Seller, Data_Referencia, Perfil_LLM ativo e Modo_Simulado, vindos da API`, async () => {
    await comPainel({ modo }, async (p) => {
      const cab = p.doc.querySelector("header.cabecalho");
      const seletor = cab.querySelector("select#vendedor");
      assert.equal(seletor.closest("label").querySelector(".cabecalho__rotulo").textContent, `${PAGINA.vendedor}: `);
      assert.deepEqual(
        seletor.options.map((o) => [o.value, o.textContent]),
        DADOS.personas.map((x) => [x.seller_id, x.nome_exibicao]),
      );
      assert.equal(seletor.value, SELLER);
      const data = cab.querySelector(".cabecalho__data time");
      assert.equal(data.getAttribute("datetime"), DATA_REF);
      assert.equal(data.textContent, formatarData(DATA_REF));
      assert.match(data.textContent, /^\d{2}\/\d{2}\/\d{4}$/);
      const contextoDaApi = await p.painel.api.obterContexto({ sellerId: SELLER });
      assert.equal(cab.querySelector('[data-indicador="perfil-llm"]').textContent, `${PAGINA.modelo_de_ia}: ${contextoDaApi.perfil_ativo}`);
      assert.equal(contextoDaApi.modo_simulado, true);
      assert.ok(cab.querySelector('[data-indicador="modo-simulado"]'), "indicador do Modo_Simulado");
    });
  });
}

// ---- Req 37.4: troca de persona ----

for (const modo of MODOS) {
  for (const papel of PAPEIS) {
    test(`Req 37.4 [${modo}, ${papel}]: trocar a Persona_Seller recarrega a tela aberta com os dados da nova persona`, async () => {
      await comPainel({ modo, papel }, async (p) => {
        const nomeDe = (id) => DADOS.personas.find((x) => x.seller_id === id).nome_exibicao.split(" (")[0];
        assert.equal(p.doc.getElementById("inicio-saudacao").textContent, TEXTOS.inicio.saudacao(nomeDe(SELLER)));
        const seletor = p.doc.getElementById("vendedor");
        const antes = p.registro.length;
        seletor.value = OUTRO;
        disparar(seletor, "change");
        await esperarAte(() => p.doc.getElementById("inicio-saudacao")?.textContent === TEXTOS.inicio.saudacao(nomeDe(OUTRO)), "saudação da nova persona");
        assert.equal(p.estado.sellerId, OUTRO);
        // A tela de Reviews também vem da nova persona: nenhum caso do seller anterior.
        await p.ir("reviews");
        const casos = p.main.querySelectorAll(".lista__linha[data-item]").map((l) => l.getAttribute("data-item"));
        const doOutro = DADOS.cards.filter((c) => c.seller_id === OUTRO && c.agente === "reviews_alertas").map((c) => c.card_id);
        assert.ok(casos.every((id) => doOutro.includes(id)), `casos só de ${OUTRO}: ${casos}`);
        if (modo === "real") {
          const depois = p.registro.slice(antes).filter((r) => r.caminho === "/v1/inicio" || r.caminho === "/v1/reviews/casos");
          assert.ok(depois.length >= 2);
          for (const r of depois) {
            // Página do seller: a identidade passa a ser a nova persona. Página do Administrador: a persona vai no parâmetro.
            if (papel === "seller") assert.equal(r.cabecalhos["x-demo-usuario"], `seller:${OUTRO}`);
            else assert.equal(r.cabecalhos["x-demo-usuario"], "admin-demo");
            assert.equal(r.consulta.seller_id, OUTRO);
          }
        }
      });
    });
  }
}

// ---- Req 37.9: menu abaixo de 768 px ----

test("Req 37.9: abaixo de 768 px a barra lateral vira menu acionável, que abre, prende o foco, fecha com Esc e some ao alargar", async () => {
  await comPainel({ largura: 360 }, async (p) => {
    const app = p.doc.querySelector(".app");
    const botao = p.doc.querySelector(".cabecalho__menu");
    const barra = p.doc.getElementById("barra-lateral");
    assert.equal(app.getAttribute("data-modo"), "sobreposta");
    assert.equal(botao.getAttribute("aria-label"), NAVEGACAO.menu.rotulo);
    assert.equal(botao.getAttribute("aria-expanded"), "false");
    assert.equal(botao.getAttribute("aria-controls"), "barra-lateral");
    botao.click();
    assert.ok(app.hasAttribute("data-menu-aberto"));
    assert.equal(botao.getAttribute("aria-expanded"), "true");
    assert.equal(barra.getAttribute("role"), "dialog");
    assert.equal(barra.getAttribute("aria-modal"), "true");
    assert.ok(p.doc.querySelector(".conteudo").hasAttribute("inert"), "o conteúdo fica inerte com o menu aberto");
    assert.ok(barra.contains(p.doc.activeElement), "o foco entra no menu");
    disparar(p.doc.activeElement, "keydown", { key: "Escape" });
    assert.ok(!app.hasAttribute("data-menu-aberto"));
    assert.equal(botao.getAttribute("aria-expanded"), "false");
    assert.equal(p.doc.activeElement, botao, "o foco volta ao botão do menu");
    // Escolher uma tela no menu fecha o menu e abre a tela.
    botao.click();
    barra.querySelector('.nav-item[data-tela="reviews"]').click();
    await p.pronta("reviews");
    assert.ok(!app.hasAttribute("data-menu-aberto"));
    assert.ok(!p.doc.querySelector(".conteudo").hasAttribute("inert"));
    // A partir de 768 px a barra volta (recolhida até 1023 px, completa a partir de 1024 px) e o menu fecha.
    botao.click();
    p.janela.redimensionar(800);
    assert.equal(app.getAttribute("data-modo"), "recolhida");
    assert.ok(!app.hasAttribute("data-menu-aberto"));
    assert.ok(barra.querySelectorAll(".nav-item[data-dica]").every((a) => a.getAttribute("title") === a.getAttribute("data-dica")), "rótulo na dica com a barra recolhida");
    p.janela.redimensionar(767);
    assert.equal(app.getAttribute("data-modo"), "sobreposta");
    p.janela.redimensionar(1280);
    assert.equal(app.getAttribute("data-modo"), "completa");
    botao.click();
    assert.ok(!app.hasAttribute("data-menu-aberto"), "com a barra completa o botão do menu não abre nada");
  });
});

// ---- Req 38.4 a 38.6: estados de cada tela ----

/** Texto do estado vazio de cada tela (cenário "vazio" da simulação). Configurações não depende do cenário. */
const VAZIO = {
  inicio: ESTADOS_TELA.vazio_inicio,
  amigao: AMIGAO.analise_vazia,
  reviews: ESTADOS_TELA.vazio_casos,
  mercado: ESTADOS_TELA.vazio_mercado,
  reativacao: TEXTOS.reativacao.vazio,
  log: TEXTOS.log.vazio_total,
};

for (const modo of MODOS) {
  for (const papel of PAPEIS) {
    const telas = papel === "administrador" ? ID_DAS_TELAS : TELAS_DO_SELLER;

    test(`Req 38.4 [${modo}, ${papel}]: enquanto a requisição não volta, cada tela mostra o carregando com role=status; depois, o conteúdo`, async () => {
      await comPainel({ modo, papel }, async (p) => {
        for (const id of telas) {
          p.controle.prender();
          p.abrir(id);
          await esperarAte(() => p.tela() === id, `casca de ${id}`);
          await pausa(10);
          const carregando = p.main.querySelector('[data-estado-tela="carregando"]');
          assert.ok(carregando, `${id}: estado carregando`);
          assert.equal(carregando.getAttribute("role"), "status");
          assert.equal(carregando.querySelector(".so-leitor-de-tela").textContent, CARD.carregando);
          p.controle.soltar();
          await p.pronta(id);
          assert.ok(!estadosDe(p.main).includes("erro"), `${id}: sem erro depois de carregar`);
        }
      });
    });

    test(`Req 38.5 [${modo}, ${papel}]: lista sem itens mostra o estado vazio com o motivo em cada tela`, async () => {
      await comPainel({ modo, papel, cenario: "vazio" }, async (p) => {
        for (const id of Object.keys(VAZIO)) {
          await p.ir(id);
          const vazio = p.main.querySelector('[data-estado-tela="vazio"]');
          assert.ok(vazio, `${id}: estado vazio`);
          assert.ok(textoVisivel(vazio).includes(VAZIO[id]), `${id}: motivo "${VAZIO[id]}" em "${textoVisivel(vazio)}"`);
          // Req 38.8: o estado vazio é anunciado por região dinâmica.
          assert.equal(vazio.getAttribute("role"), "status", `${id}: vazio com role=status`);
          assert.equal(p.main.querySelectorAll("[data-card-id]").length, 0, `${id}: nenhum Card`);
        }
      });
    });

    test(`Req 38.6 [${modo}, ${papel}]: requisição que falha mostra o erro em pt-BR com "tentar de novo", e tentar de novo recarrega a tela`, async () => {
      await comPainel({ modo, papel }, async (p) => {
        for (const id of telas) {
          p.controle.falhar = true;
          await p.ir(id);
          const erro = p.main.querySelector('[data-estado-tela="erro"]') ?? p.main.querySelector('[role="alert"]');
          assert.ok(erro, `${id}: estado de erro`);
          assert.equal(erro.getAttribute("role"), "alert");
          const texto = textoVisivel(erro);
          assert.ok(texto.includes(ERROS.ERRO_INTERNO), `${id}: mensagem do erro em "${texto}"`);
          assert.ok(texto.includes(ERRO_500.correlacao), `${id}: código de suporte`);
          const botao = erro.querySelector("button");
          assert.equal(textoVisivel(botao).trim(), TEXTOS.tentar_de_novo);
          p.controle.falhar = false;
          botao.click();
          await esperarAte(() => !p.main.querySelector('[data-estado-tela="erro"], [role="alert"][data-estado-tela]'), `${id}: erro some depois de tentar de novo`);
          await p.pronta(id);
        }
      });
    });
  }

  test(`Req 38.6, 37.10 [${modo}]: sem permissão (403) nas leituras do Administrador, Configurações e Log/Auditoria mostram a recusa em pt-BR`, async () => {
    await comPainel({ modo, papel: "administrador" }, async (p) => {
      p.controle.negar = true;
      await p.ir("config");
      const recusa = estadoPrincipal(p);
      assert.equal(recusa.getAttribute("role"), "alert");
      assert.ok(textoVisivel(recusa).includes(ERROS.ACESSO_NEGADO), textoVisivel(recusa));
      await p.ir("log");
      // A aba Eventos é de todos e continua; a aba Métricas, só do Administrador, mostra a recusa.
      assert.ok(!estadosDe(p.main.querySelector('[data-aba-conteudo="eventos"]')).includes("erro"));
      p.main.querySelector('[role="tab"][data-aba="metricas"]').click();
      const metricas = p.main.querySelector('[data-aba-conteudo="metricas"]');
      await esperarAte(() => textoVisivel(metricas).includes(ERROS.ACESSO_NEGADO), "recusa na aba Métricas");
      assert.ok(metricas.querySelector('[role="alert"]'), "a recusa é anunciada");
      assert.ok(textoVisivel(metricas).includes(ERRO_403.correlacao));
    });
  });

  test(`Req 37.10 [${modo}]: a página do seller no Log/Auditoria só tem a aba Eventos e nunca pede as leituras do Administrador`, async () => {
    await comPainel({ modo, papel: "seller" }, async (p) => {
      await p.ir("log");
      assert.deepEqual(p.main.querySelectorAll('[role="tab"]'), [], "sem abas de Administrador");
      assert.ok(textoVisivel(p.main).includes(TEXTOS.log.aviso_vendedor));
      if (modo === "real") assert.deepEqual(p.registro.filter((r) => ROTAS_SO_ADMIN.some((x) => x.test(r.caminho))), []);
    });
  });
}

// Defeito encontrado pela 23.7: no estado vazio do Início, `views/inicio.js` passava o corpo da API
// (`data_referencia`) a `secaoPrioridades`, que lê `dataReferencia`, e a data saía como "—" (FE Req 6.8).
test("FE Req 6.8, Req 38.5: o estado vazio do Início mostra a Data_Referencia", async () => {
  await comPainel({ cenario: "vazio" }, async (p) => {
    const vazio = p.main.querySelector('[data-estado-tela="vazio"]');
    assert.equal(vazio.querySelector("time").getAttribute("datetime"), DATA_REF);
    assert.equal(vazio.querySelector("time").textContent, formatarData(DATA_REF));
  });
});

// ---- Req 38.3: PII mascarada ----

for (const modo of MODOS) {
  for (const papel of PAPEIS) {
    test(`Req 38.3 [${modo}, ${papel}]: nenhuma tela mostra PII crua; fora do log do Administrador, o cliente aparece só pelo final do cliente_pseudo`, async () => {
      await comPainel({ modo, papel }, async (p) => {
        let finais = 0;
        for (const id of papel === "administrador" ? ID_DAS_TELAS : TELAS_DO_SELLER) {
          await p.ir(id);
          // Abre o primeiro item das telas de lista para ver o detalhe também.
          p.main.querySelector(".lista__linha[data-item]")?.click();
          await pausa(20);
          await esperarAte(() => !p.main.querySelector('[data-estado-tela="carregando"]'), `${id} detalhe`);
          const texto = textoVisivel(p.doc.body);
          for (const [padrao, nome] of PII) assert.doesNotMatch(texto, padrao, `${id}: ${nome} na tela`);
          if (!(papel === "administrador" && id === "log")) assert.doesNotMatch(texto, PSEUDO_INTEIRO, `${id}: cliente_pseudo inteiro`);
          finais += (texto.match(/····[0-9a-f]{4}\b/g) ?? []).length;
        }
        assert.ok(finais > 0, "algum cliente aparece pelo final do cliente_pseudo (Início ou Reativação)");
      });
    });
  }

  test(`Req 38.3 [${modo}]: o "<mascarado>" que a API entrega aparece como texto no caso do Reviews, sem virar marcação`, async () => {
    const dados = structuredClone(DADOS);
    const caso = dados.cards.find((c) => c.card_id === "card-review-0002");
    caso.corpo.mensagem_cliente = "Meu e-mail é <mascarado> e o telefone é <mascarado>. Cadê o pedido?";
    await comPainel({ modo, papel: "seller", dados }, async (p) => {
      await p.ir("reviews");
      const card = p.main.querySelector('[data-card="card-review-0002"]');
      assert.ok(card, "caso escalado aberto");
      assert.ok(textoVisivel(card).includes(caso.corpo.mensagem_cliente));
      assert.equal(p.doc.querySelectorAll("mascarado").length, 0);
    });
  });
}

// ---- Req 38.7: feedback "útil" e "não útil" registrado no Log_Estruturado ----

/** Tela, item a abrir (lista) e Card com o feedback. */
const FEEDBACK = [
  { tela: "reviews", card: "card-review-0002" },
  { tela: "mercado", card: null },
];

for (const modo of MODOS) {
  test(`Req 38.7 [${modo}, seller]: "útil" e "não útil" em cada Card enviam o feedback, avisam o seller e entram no Log/Auditoria`, async () => {
    await comPainel({ modo, papel: "seller" }, async (p) => {
      const enviados = [];
      for (const { tela } of FEEDBACK) {
        await p.ir(tela);
        const grupos = p.main.querySelectorAll('.card__feedback[data-card-id]');
        assert.ok(grupos.length > 0, `${tela}: Card com feedback`);
        for (const g of grupos) {
          assert.equal(g.getAttribute("role"), "group");
          assert.equal(g.getAttribute("aria-label"), CARD.feedback);
          assert.deepEqual(
            g.querySelectorAll("button[data-acao]").map((b) => b.getAttribute("data-acao")),
            ["feedback_util", "feedback_nao_util"],
          );
        }
        const [primeiro, segundo] = grupos;
        primeiro.querySelector('button[data-acao="feedback_util"]').click();
        enviados.push(["feedback_util", primeiro.getAttribute("data-card-id")]);
        await esperarAte(() => textoVisivel(p.doc.getElementById("notificacoes") ?? p.doc.body).includes(ACAO_CONCLUIDA.feedback_util), `${tela}: aviso do feedback`);
        if (segundo) {
          segundo.querySelector('button[data-acao="feedback_nao_util"]').click();
          enviados.push(["feedback_nao_util", segundo.getAttribute("data-card-id")]);
          await pausa(30);
        }
      }
      if (modo === "real") {
        const posts = p.registro.filter((r) => r.metodo === "POST" && r.caminho === "/v1/acoes");
        assert.deepEqual(
          posts.map((r) => [r.corpo.tipo, r.corpo.card_id]),
          enviados,
        );
        for (const r of posts) {
          assert.equal(r.cabecalhos["x-demo-usuario"], `seller:${SELLER}`);
          assert.deepEqual(r.corpo.ator, { usuario_id: `seller:${SELLER}`, papel: "seller" });
        }
      }
      // O Log/Auditoria do seller mostra cada feedback como ação humana.
      const log = await p.painel.api.consultarLog({ papel: "seller", sellerId: SELLER, tipoEvento: "acao.humana", limite: 100 });
      const noLog = log.itens.filter((i) => i.acao === "feedback_util" || i.acao === "feedback_nao_util").map((i) => i.acao);
      assert.deepEqual(noLog.sort(), enviados.map(([a]) => a).sort());
      await p.ir("log");
      const tabela = textoVisivel(p.main);
      for (const [acao] of enviados) assert.ok(tabela.includes(acao), `linha do ${acao} na tabela do log`);
    });
  });
}

test("Req 38.7, ADR-004 [real, administrador]: o Administrador não dá feedback em nome do seller; o servidor recusa e o Painel avisa", async () => {
  await comPainel({ modo: "real", papel: "administrador" }, async (p) => {
    await p.ir("reviews");
    const grupo = p.main.querySelector(".card__feedback[data-card-id]");
    grupo.querySelector('button[data-acao="feedback_util"]').click();
    await esperarAte(() => p.registro.some((r) => r.metodo === "POST" && r.caminho === "/v1/acoes"), "POST da ação");
    const post = p.registro.find((r) => r.metodo === "POST" && r.caminho === "/v1/acoes");
    assert.equal(post.cabecalhos["x-demo-usuario"], "admin-demo");
    await esperarAte(() => textoVisivel(p.doc.body).includes(ERROS.ACESSO_NEGADO.split(".")[0]), "aviso de recusa");
    const log = await p.painel.api.consultarLog({ sellerId: SELLER, tipoEvento: "acao.humana", limite: 100 });
    assert.equal(log.itens.filter((i) => i.acao === "feedback_util").length, 0, "nada entra no log");
  });
});

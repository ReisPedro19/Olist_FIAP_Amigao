/**
 * Catálogo de componentes (FE Req 21.4, tarefa fe 3.1).
 *
 * Mostra cada componente do Painel em todos os estados: padrão, hover, foco, pressionado,
 * desabilitado, carregando, erro e vazio. Reaproveita os componentes de `components/`, sem
 * redesenhar nada. Todo texto entra como nó de texto (`lib/elemento.js`), nunca por `innerHTML`.
 *
 * Hover, foco e pressionado são pseudo-classes: não há como "congelá-las" sem duplicar o CSS do
 * componente. A seção de botões explica como ver cada uma, e `tests/frontend/axe/catalogo-navegador.mjs`
 * as aciona de verdade (mouse e teclado) e confere o contraste.
 */
import { el, icone, montar } from "./lib/elemento.js";
import { botao, definirCarregando } from "./components/botao.js";
import { card, destaqueAgente, esqueletoDeCard, CHAVES_DE_AGENTE } from "./components/card.js";
import { seloConfianca, seloSeveridade, seloIA, seloModoSimulado, seloTextoPadrao, seloFallback, seloOportunidadeMercado, camposReaproveitados, NIVEIS } from "./components/selo.js";
import { chipFiltro, chipSugestao, ligarChipFiltro } from "./components/chip.js";
import { campo, ligarContador, ligarSelecaoComBusca, UNIDADES } from "./components/formulario.js";
import { lista, listaEDetalhe, ligarListaEDetalhe, paginacao, paginar } from "./components/lista.js";
import { tabela } from "./components/tabela.js";
import { graficoDeBarras } from "./components/grafico.js";
import { acoesDoCard } from "./components/acoes.js";
import { confirmar, opcoesDaConfirmacao } from "./components/modal.js";
import { criarNotificacoes, notificacao } from "./components/notificacao.js";
import { chat, criarChat, estadoInicial, reduzirChat } from "./components/chat.js";
import { AGENTES, CONTROLES, ESTADOS_TELA, carregarFalhou, mensagemDeErro, ERROS_CAMPO } from "./i18n/pt-BR.js";

const secoes = [];

// ---- Estrutura da página ----
const estado = (nome, ...filhos) => el("div", { class: "catalogo__estado" }, el("p", { class: ["catalogo__estado-nome", "texto-apoio"] }, nome), ...filhos);
const grade = (id, filhos, larga = false) => el("div", { class: ["catalogo__grade", larga && "catalogo__grade--larga"], id }, filhos);
function secao(id, titulo, descricao, ...filhos) {
  secoes.push({ id, titulo });
  return el(
    "section",
    { class: "catalogo__secao", id, "aria-labelledby": `${id}-titulo` },
    el("h2", { id: `${id}-titulo` }, titulo),
    descricao && el("p", { class: "catalogo__aviso" }, descricao),
    ...filhos,
  );
}
/** Estado de tela sem Card: vazio, erro e dados insuficientes. A mensagem diz o que aconteceu e o que fazer (FE Req 14.4). */
function estadoDeTela({ tipo, titulo, texto, acao }) {
  const icones = { vazio: "info", erro: "circle-x", insuficiente: "triangle-alert" };
  const nos = [
    el("h4", { class: "estado-tela__titulo" }, icone(icones[tipo], { tamanho: 20 }), " ", titulo),
    el("p", { class: "estado-tela__texto" }, texto),
    acao,
  ];
  return el("div", { class: ["estado-tela", `estado-tela--${tipo}`], "data-estado-tela": tipo, role: tipo === "erro" ? "alert" : undefined }, nos);
}

// ---- Dados de exemplo (nenhum dado real, nenhuma PII) ----
const REF = "2018-08-29";
const base = { titulo: "Preço e frete antes de publicar", dadoChave: "R$ 1.234,56", rotuloDadoChave: "preço sugerido", texto: "A metade das vendas comparáveis aconteceu perto deste valor. Use como referência e decida com cuidado.", confianca: "alta", dataReferencia: REF, n: 42 };
const acoesDoExemplo = () => [botao({ rotulo: "aplicar preço sugerido", variante: "primario" }), botao({ rotulo: "ajustar preço", variante: "secundario" })];

// ---- Botão pílula ----
const ROTULO_VARIANTE = { primario: "aplicar preço sugerido", secundario: "ajustar preço", terciario: "ignorar", destrutivo: "rejeitar" };
function secaoBotoes() {
  const variantes = Object.keys(ROTULO_VARIANTE);
  const linha = (variante) =>
    el(
      "div",
      { class: "catalogo__estado", "data-variante": variante },
      el("h3", {}, variante),
      el(
        "div",
        { class: "catalogo__linha" },
        estado("padrão", botao({ rotulo: ROTULO_VARIANTE[variante], variante })),
        estado("desabilitado", botao({ rotulo: ROTULO_VARIANTE[variante], variante, desabilitado: true })),
        estado("carregando", botao({ rotulo: ROTULO_VARIANTE[variante], variante, carregando: true })),
        estado("com ícone", botao({ rotulo: "ver detalhes", variante, icone: "arrow-left" })),
      ),
    );
  return secao(
    "botoes",
    "Botão pílula",
    "Quatro variantes, uma ação primária por Card. Para ver hover, foco e pressionado, passe o mouse sobre qualquer botão, use Tab para focar e mantenha o clique pressionado.",
    ...variantes.map(linha),
    el(
      "div",
      { class: "catalogo__estado" },
      el("h3", {}, "outras formas"),
      el(
        "div",
        { class: "catalogo__linha" },
        estado("link interno", botao({ rotulo: "ver detalhes", variante: "secundario", href: "#botoes" })),
        estado("link externo", botao({ rotulo: "abrir ajuda", variante: "secundario", href: "https://www.olist.com", externo: true })),
        estado("só ícone", botao({ rotuloAcessivel: CONTROLES.fechar, variante: "terciario", icone: "x" })),
        estado("alternar carregando", botao({ rotulo: "salvar rascunho", variante: "primario", id: "botao-alternavel" })),
      ),
    ),
  );
}

// ---- Cards ----
/** Réplica do `details` dos Cards de Mercado (views/_cards.js): rótulo de seção em caixa de frase, com seta. */
function resumoRecolhivel() {
  const um = (aberto) => el("details", { class: "tela__detalhes", open: aberto || undefined }, el("summary", {}, "Números da oportunidade"), el("p", {}, "Concorrentes: 88. Frete médio: R$ 18,40."));
  return el("div", {}, um(false), um(true));
}
function secaoCards() {
  const dadosDosAgentes = {
    amigao: { titulo: "Preço e frete antes de publicar", usaLlm: true },
    reviews: { titulo: "Entrega atrasada em Minas Gerais", confianca: "media", dadoChave: undefined, texto: "Três clientes citaram o prazo nas últimas duas semanas." },
    mercado: { titulo: "Cama, mesa e banho em alta", rotuloDadoChave: "vendas na semana", dadoChave: "1.280" },
    reativacao: { titulo: "Clientes que não compram há 90 dias", rotuloDadoChave: "clientes", dadoChave: "37" },
  };
  return secao(
    "cards",
    "Card e destaque de agente",
    "O acento do agente aparece só no ícone e na borda superior. Selos de confiança e de IA sempre trazem ícone e texto.",
    el("h3", {}, "um Card por agente (padrão)"),
    grade(
      "cards-agentes",
      CHAVES_DE_AGENTE.map((agente) => estado(AGENTES[agente].nome, card({ ...base, ...dadosDosAgentes[agente], agente, id: `c-${agente}`, acoes: acoesDoExemplo() }))),
      true,
    ),
    el("h3", {}, "demais estados do Card"),
    grade(
      "cards-estados",
      [
        estado("clicável (hover e foco acendem a borda)", card({ ...base, agente: "reviews", id: "c-link", href: "#cards", destino: "abre o caso", feedback: false })),
        estado("selecionado", card({ ...base, agente: "mercado", id: "c-sel", selecionado: true, feedback: false })),
        estado("modo simulado, com IA", card({ ...base, agente: "amigao", id: "c-sim", usaLlm: true, modoSimulado: true, feedback: false })),
        estado("fallback e texto padrão", card({ ...base, agente: "amigao", id: "c-fb", textoPadrao: true, fallbackPerfil: "perfil_local", feedback: false })),
        estado("dado-chave em frase (mais de 20 caracteres: escala de título de seção, fe 3.8)", card({ ...base, agente: "mercado", id: "c-frase", rotuloDadoChave: undefined, dadoChave: "88 concorrentes e 50% da receita nos maiores vendedores.", feedback: false })),
        estado("resumo recolhível (summary com seta, fe 3.8): fechado e aberto", resumoRecolhivel()),
        estado("dados insuficientes (vazio de dado-chave)", card({ ...base, agente: "mercado", id: "c-ins", dadoChave: undefined, confianca: "baixa", n: 3, dadosInsuficientes: true, feedback: false })),
        estado("carregando (esqueleto)", esqueletoDeCard({ agente: "amigao" })),
        estado("carregando sem dado-chave", esqueletoDeCard({ agente: "reviews", comDadoChave: false, linhasDeTexto: 2 })),
      ],
      true,
    ),
    el("h3", {}, "Destaque_Agente"),
    grade("destaques", [
      estado("escuro", destaqueAgente({ agente: "amigao", frase: "Confira o preço antes de publicar o produto novo.", acao: { rotulo: "conhecer o Amigão", href: "#cards" } })),
      estado("neutro, com selo de IA", destaqueAgente({ agente: "reviews", frase: "Há 3 casos com severidade alta esperando por você.", acao: { rotulo: "ver casos", href: "#cards" }, variante: "neutro", usaLlm: true })),
    ]),
  );
}

// ---- Selos e chips ----
function secaoSelosEChips() {
  return secao(
    "selos",
    "Selos e chips",
    "Cada selo comunica o estado por cor, ícone e texto. A severidade baixa é informativa, não indica caso resolvido.",
    el("h3", {}, "confiança"),
    el("div", { class: "catalogo__linha", id: "selos-confianca" }, NIVEIS.map((n) => seloConfianca(n))),
    el("h3", {}, "severidade"),
    el("div", { class: "catalogo__linha", id: "selos-severidade" }, NIVEIS.map((n) => seloSeveridade(n))),
    el("h3", {}, "informativos"),
    el("div", { class: "catalogo__linha", id: "selos-info" }, [seloIA(), seloModoSimulado(), seloTextoPadrao(), seloFallback("perfil_local")]),
    el("h3", {}, "cadastro guiado (a partir do Mercado)"),
    el("div", { class: "catalogo__linha", id: "selos-cadastro-guiado" }, [
      seloOportunidadeMercado(),
      camposReaproveitados({ categoria: "cama_mesa_banho", nome_exibicao: "Cama, mesa e banho", uf_vendedor: "SP", uf_destino_oportunidade: "RJ", referencia_faixa: { p25: 59.9, p75: 119.9, data_referencia: "2018-08-29" } }),
    ]),
    el("h3", {}, "chips de filtro"),
    el(
      "div",
      { class: "catalogo__linha", id: "chips-filtro", role: "group", "aria-label": "Filtros de exemplo" },
      estado("padrão", chipFiltro({ rotulo: "casos abertos" })),
      estado("selecionado", chipFiltro({ rotulo: "severidade alta", selecionado: true })),
    ),
    el("h3", {}, "chip de sugestão"),
    el("div", { class: "catalogo__linha", id: "chips-sugestao" }, chipSugestao({ rotulo: "qual preço devo usar?" }), chipSugestao({ rotulo: "como calculou?" })),
  );
}

// ---- Formulários ----
function secaoFormularios() {
  const ufs = [["SP", "São Paulo"], ["MG", "Minas Gerais"], ["RJ", "Rio de Janeiro"]].map(([valor, rotulo]) => ({ valor, rotulo }));
  return secao(
    "formularios",
    "Formulários",
    "Rótulo sempre visível, dica e erro ligados ao campo por aria-describedby. O erro diz o que fazer e nunca depende só da cor.",
    el(
      "form",
      { id: "form-catalogo", "aria-label": "Campos de exemplo", novalidate: true },
      grade("campos", [
        estado("padrão, com unidade", campo({ id: "cat-preco", rotulo: "Preço do produto", tipo: "numero", unidade: UNIDADES.preco, obrigatorio: true, dica: "Use o valor de venda, sem frete." })),
        estado("preenchido", campo({ id: "cat-peso", rotulo: "Peso", tipo: "numero", unidade: UNIDADES.peso, valor: "850" })),
        estado("com erro", campo({ id: "cat-erro", rotulo: "Comprimento", tipo: "numero", unidade: UNIDADES.dimensao, valor: "abc", erro: ERROS_CAMPO.numero_invalido ?? ERROS_CAMPO.obrigatorio })),
        estado("desabilitado", campo({ id: "cat-desab", rotulo: "Categoria definida", valor: "Cama, mesa e banho" })),
        estado("seleção com busca", campo({ id: "cat-uf", rotulo: "UF do vendedor", tipo: "selecao", opcoes: ufs, obrigatorio: true, motivoInvalido: "uf_invalida" })),
        estado("área de texto com contador", campo({ id: "cat-desc", rotulo: "Descrição", tipo: "area", contador: { limite: 3, tipo: "frases" }, valor: "Primeira frase. Segunda frase." })),
        estado("contador no limite", campo({ id: "cat-nome", rotulo: "Nome curto", contador: { limite: 10, tipo: "caracteres" }, valor: "Dez letras" })),
      ]),
    ),
  );
}

// ---- Listas, tabelas e caixa de entrada ----
function secaoListas() {
  const casos = Array.from({ length: 25 }, (_, i) => ({
    id: `caso-${i + 1}`,
    titulo: `Caso ${i + 1}: entrega atrasada em Minas Gerais`,
    resumo: "Cliente pede resposta sobre o prazo.",
    meta: "29/08/2018",
    selos: [seloSeveridade(NIVEIS[i % 3])],
  }));
  const janela = paginar(casos, 1);
  const colunas = [
    { id: "produto", rotulo: "Produto" },
    { id: "preco", rotulo: "Preço sugerido", numerica: true },
    { id: "vendas", rotulo: "Vendas comparáveis", numerica: true },
  ];
  const linhas = Array.from({ length: 4 }, (_, i) => ({ id: `l${i}`, celulas: { produto: `Produto ${i + 1}`, preco: `R$ ${(i + 1) * 10},50`, vendas: String(100 + i) } }));
  return secao(
    "listas",
    "Listas, tabelas e caixa de entrada",
    "Lista e detalhe lado a lado a partir de 1024 px. Abaixo disso, uma vista por vez, com botão para voltar. A tabela vira Cards empilhados abaixo de 768 px.",
    el("h3", {}, "caixa de entrada: lista e detalhe (padrão, selecionado, paginação)"),
    listaEDetalhe({
      id: "cat-ld",
      lista: lista({ id: "cat-casos", rotulo: "Casos abertos", itens: janela.itens.slice(0, 5), selecionadoId: "caso-2" }),
      paginacao: paginacao({ total: 25, pagina: 1, substantivo: { singular: "caso", plural: "casos" } }),
      detalhe: el("div", {}, el("h4", {}, "Caso 2"), el("p", {}, "Texto do detalhe, com o contexto do caso.")),
    }),
    el("h3", {}, "lista vazia"),
    estadoDeTela({ tipo: "vazio", titulo: "Nenhum caso aberto", texto: ESTADOS_TELA.vazio_casos }),
    el("h3", {}, "tabela"),
    el("div", { class: "catalogo__tabela" }, tabela({ id: "cat-tabela", legenda: "Oportunidades da semana", colunas, linhas })),
    el("h3", {}, "tabela sem resultado do filtro"),
    estadoDeTela({ tipo: "vazio", titulo: "Nenhum item com estes filtros", texto: ESTADOS_TELA.sem_resultado_filtro }),
  );
}

// ---- Gráficos (FE Req 20.6, tarefa fe 5.4) ----
function secaoGraficos() {
  const vendas = [
    { id: "cama", rotulo: "Cama, mesa e banho", valor: 1280, valorFormatado: "1.280" },
    { id: "beleza", rotulo: "Beleza e saúde", valor: 964, valorFormatado: "964" },
    { id: "esporte", rotulo: "Esporte e lazer", valor: 715, valorFormatado: "715" },
    { id: "moveis", rotulo: "Móveis e decoração", valor: 402, valorFormatado: "402" },
    { id: "informatica", rotulo: "Informática e acessórios", valor: 0, valorFormatado: "0" },
  ];
  const base = { rotuloCategoria: "Categoria", rotuloValor: "Vendas na semana" };
  return secao(
    "graficos",
    "Gráficos",
    "Barras com rótulo direto e valor escrito ao lado: a cor nunca é a única informação. Todo gráfico traz os mesmos dados em tabela, que o leitor de tela lê no lugar das barras.",
    el(
      "div",
      { class: "catalogo__grade catalogo__grade--larga" },
      estado("padrão (tabela recolhida), com uma categoria em zero", graficoDeBarras({ id: "cat-grafico", titulo: "Vendas por categoria na semana", dados: vendas, ...base })),
      estado("tabela aberta", graficoDeBarras({ id: "cat-grafico-aberto", titulo: "Vendas por categoria na semana (tabela aberta)", dados: vendas.slice(0, 3), tabelaAberta: true, ...base })),
      estado("sem dados", graficoDeBarras({ id: "cat-grafico-vazio", titulo: "Vendas por categoria no mês", dados: [], ...base })),
    ),
  );
}
// ---- Modal e notificações ----
function secaoModaisENotificacoes() {
  const aviso = (tipo, texto, desfazer = false) => estado(tipo + (desfazer ? " com desfazer" : ""), el("div", { class: "notificacoes-estatica" }, notificacao({ id: `est-${tipo}-${desfazer}`, texto, tipo, desfazer })));
  return secao(
    "modais",
    "Modais e notificações",
    "O modal prende o foco, fecha com Esc e devolve o foco ao botão de origem. A notificação some em 6 s e pausa com mouse ou foco. A prévia abaixo é estática.",
    el("h3", {}, "modal de confirmação"),
    el(
      "div",
      { class: "catalogo__linha" },
      botao({ rotulo: "abrir confirmação", variante: "primario", id: "abrir-modal" }),
      botao({ rotulo: "abrir confirmação crítica", variante: "destrutivo", id: "abrir-modal-destrutivo" }),
      el("p", { id: "resultado-modal", role: "status", class: "texto-apoio" }),
    ),
    el("h3", {}, "notificação ao vivo"),
    el(
      "div",
      { class: "catalogo__linha" },
      botao({ rotulo: "avisar sucesso", variante: "secundario", id: "avisar-sucesso" }),
      botao({ rotulo: "avisar erro", variante: "secundario", id: "avisar-erro" }),
      botao({ rotulo: "avisar com desfazer", variante: "secundario", id: "avisar-desfazer" }),
    ),
    el("h3", {}, "prévia estática"),
    grade("avisos-estaticos", [aviso("sucesso", "Preço aplicado."), aviso("info", "Oportunidade ignorada.", true), aviso("erro", mensagemDeErro("ERRO_INTERNO"))]),
  );
}

// ---- Ações do Card ----
function secaoAcoes() {
  const cardBase = { agente: "reviews_alertas", tipo: "review_caso", confianca: "media", data_referencia: REF, n: 12 };
  const completo = { ...cardBase, card_id: "cat-a1", estado: "aberto", acoes_permitidas: ["aprovar", "editar", "rejeitar", "escalar", "registrar_pedido_opt_out", "feedback_util", "feedback_nao_util"] };
  const terminal = { ...cardBase, card_id: "cat-a2", estado: "resolvido", acoes_permitidas: ["feedback_util", "feedback_nao_util"] };
  const envolver = (c, id, titulo, desabilitado = false) => card({ agente: "reviews", id, titulo, confianca: c.confianca, dataReferencia: c.data_referencia, n: c.n, acoes: acoesDoCard(c, { desabilitado }), feedback: false });
  return secao(
    "acoes",
    "Ações do Card",
    "O Painel mostra exatamente as ações que a API permite. Em estado terminal sobram só os botões de feedback.",
    grade(
      "acoes-estados",
      [
        estado("estado aberto, todas as ações", envolver(completo, "cat-card-a1", "Entrega atrasada")),
        estado("estado terminal, só feedback", envolver(terminal, "cat-card-a2", "Caso resolvido")),
        estado("desabilitado enquanto envia", envolver(completo, "cat-card-a3", "Enviando ação", true)),
      ],
      true,
    ),
  );
}

// ---- Chat_Agente ----
const SUGESTOES_DO_CHAT = ["Qual preço devo usar?", "Como calculou o frete?", "O frete pesa no preço?", "Por que a confiança é essa?"];
const desenharCardDoChat = (c) => card({ ...base, agente: "amigao", id: `chat-${c.card_id}`, nivelTitulo: 4, confianca: c.confianca, dataReferencia: c.data_referencia, n: c.n, feedback: false });
const conversa = (...eventos) => eventos.reduce(reduzirChat, estadoInicial({ agente: "amigao" }));
const PERGUNTA = { tipo: "seller", texto: "Por que o frete pesa no meu preço?" };
const RESPOSTA = "O frete médio equivale a 18,5% do preço. A metade das vendas comparáveis teve frete menor.";
function secaoChat() {
  const estados = [
    ["vazio, com sugestões (experimente enviar)", "chat-vazio", conversa()],
    ["digitando", "chat-digitando", conversa(PERGUNTA, { tipo: "inicio" })],
    ["recebendo a resposta", "chat-parcial", conversa(PERGUNTA, { tipo: "inicio" }, { tipo: "delta", texto: "O frete médio equivale a 18,5% do preço." })],
    ["resposta completa", "chat-resposta", conversa(PERGUNTA, { tipo: "fim", texto_final: RESPOSTA, substituido: false, cards: [] })],
    ["texto substituído pelo texto padrão", "chat-substituido", conversa(PERGUNTA, { tipo: "fim", texto_final: "Não foi possível explicar com IA agora. Os números da análise continuam valendo.", substituido: true, cards: [] })],
    ["resposta com Card", "chat-com-card", conversa(PERGUNTA, { tipo: "fim", texto_final: "Veja a análise do preço.", substituido: false, cards: [{ card_id: "cat-chat-1", confianca: "alta", data_referencia: REF, n: 42 }] })],
    ["resposta interrompida", "chat-erro", conversa(PERGUNTA, { tipo: "inicio" }, { tipo: "erro" })],
  ];
  return secao(
    "chat",
    "Chat_Agente",
    "Suas mensagens ficam à direita, na cor da marca. As respostas do agente ficam à esquerda, com nome e ícone. O leitor de tela ouve a resposta só quando ela termina.",
    grade(
      "chat-estados",
      estados.map(([nome, id, conv]) => estado(nome, el("div", { "data-chat-exemplo": id }, chat({ id, estado: conv, sugestoes: SUGESTOES_DO_CHAT, desenharCard: desenharCardDoChat })))),
      true,
    ),
  );
}
// ---- Esqueleto e estados de tela ----
function secaoEstadosDeTela() {
  return secao(
    "estados",
    "Esqueleto e estados de tela",
    "Todo dado tem estado de carregamento, vazio, erro, fallback e dados insuficientes. O esqueleto não anima brilho.",
    grade(
      "estados-tela",
      [
        estado("carregando", esqueletoDeCard({ agente: "mercado" })),
        estado("vazio", estadoDeTela({ tipo: "vazio", titulo: ESTADOS_TELA.vazio_inicio, texto: "Novas recomendações aparecem aqui assim que surgirem." })),
        estado(
          "erro, com nova tentativa",
          estadoDeTela({ tipo: "erro", titulo: "Não foi possível carregar", texto: carregarFalhou("as recomendações"), acao: botao({ rotulo: CONTROLES.tentar_de_novo, variante: "secundario", id: "tentar-de-novo" }) }),
        ),
        estado("dados insuficientes", estadoDeTela({ tipo: "insuficiente", titulo: "Dados insuficientes", texto: ESTADOS_TELA.dados_insuficientes })),
        estado("fallback", card({ ...base, agente: "amigao", id: "c-fallback", textoPadrao: true, fallbackPerfil: "perfil_local", dadoChave: undefined, feedback: false })),
      ],
      true,
    ),
  );
}

// ---- Montagem e comportamento ----
const raiz = document.getElementById("principal");
const corpo = [secaoBotoes(), secaoCards(), secaoSelosEChips(), secaoFormularios(), secaoListas(), secaoGraficos(), secaoModaisENotificacoes(), secaoAcoes(), secaoChat(), secaoEstadosDeTela()];
const indice = el("nav", { class: "catalogo__indice", "aria-label": "Seções do catálogo" }, el("ul", {}, secoes.map((s) => el("li", {}, el("a", { href: `#${s.id}` }, s.titulo)))));
const cabecalho = el(
  "header",
  {},
  el("h1", {}, "Catálogo de componentes"),
  el("p", { class: "catalogo__aviso" }, "Cada componente do Painel em todos os estados. Os dados são exemplos, sem informação real. Referência: Olist Intelligent Marketplace, Tema_Olist."),
);
for (const no of [cabecalho, indice, ...corpo]) raiz.appendChild(montar(document, no));

// Comportamento dos componentes de exemplo.
for (const chip of raiz.querySelectorAll(".chip--filtro")) ligarChipFiltro(chip);
for (const id of ["cat-desc", "cat-nome"]) ligarContador(document, id);
ligarSelecaoComBusca(document, "cat-uf");
// O campo "desabilitado" só existe como estado visual.
raiz.querySelector("#cat-desab").disabled = true;
const ld = raiz.querySelector(".lista-detalhe");
ligarListaEDetalhe(document, ld, {});
const alternavel = raiz.querySelector("#botao-alternavel");
alternavel.addEventListener("click", () => {
  definirCarregando(alternavel, true);
  setTimeout(() => definirCarregando(alternavel, false), 1500);
});
const avisos = criarNotificacoes(document);
const resultado = raiz.querySelector("#resultado-modal");
raiz.querySelector("#abrir-modal").addEventListener("click", async () => {
  resultado.textContent = (await confirmar(document, opcoesDaConfirmacao("aplicar_preco_sugerido"))) ? "Você confirmou." : "Você cancelou.";
});
raiz.querySelector("#abrir-modal-destrutivo").addEventListener("click", async () => {
  resultado.textContent = (await confirmar(document, opcoesDaConfirmacao("rollback_configuracao"))) ? "Você confirmou." : "Você cancelou.";
});
raiz.querySelector("#avisar-sucesso").addEventListener("click", () => avisos.notificar({ texto: "Rascunho salvo.", tipo: "sucesso" }));
raiz.querySelector("#avisar-erro").addEventListener("click", () => avisos.notificar({ texto: mensagemDeErro("SEM_CONEXAO"), tipo: "erro" }));
raiz.querySelector("#avisar-desfazer").addEventListener("click", () => avisos.notificar({ texto: "Oportunidade ignorada.", tipo: "info", aoDesfazer: () => (resultado.textContent = "Você desfez a ação.") }));
// Chat de exemplo: resposta simulada, frase a frase, sem rede.
const chatDeExemplo = criarChat(raiz.querySelector('[data-chat-exemplo="chat-vazio"]'), {
  agente: "amigao",
  id: "chat-vazio",
  sugestoes: SUGESTOES_DO_CHAT,
  desenharCard: desenharCardDoChat,
  aoEnviar: () => {
    chatDeExemplo.iniciarResposta();
    const frases = RESPOSTA.split(/(?<=\.)\s+/);
    frases.forEach((f, i) => setTimeout(() => chatDeExemplo.aplicarDelta(f), 600 * (i + 1)));
    setTimeout(() => chatDeExemplo.finalizar({ texto_final: RESPOSTA, substituido: false, cards: [] }), 600 * (frases.length + 1));
  },
});

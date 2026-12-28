# Desempenho do front-end: otimizações e premissas de medição (fe 5.3)

Tarefa fe 5.3 (issue #179). Requisitos: FE Req 19.1 a 19.4, 19.6 e 19.7. Os números estão em `docs/aceite/desempenho.md`.

## Diagnóstico

Antes da tarefa, a medição mostrou dois problemas:

- **CLS de 0,20 a 0,31 em todas as telas.** `iniciarApp` pintava a casca (barra lateral, cabeçalho e rodapé) antes de o módulo da tela chegar. O rodapé aparecia na área vazia e era empurrado para fora da tela quando a tela era montada.
- **LCP alto por causa da cascata de imports.** O navegador só descobria cada nível de módulo depois de baixar o anterior: `app.js`, depois `api.js` e `layout.js`, depois `api-simulada.js` e `pt-BR.js`, depois `formatacao.js`, depois `dados/exemplo.json`, depois `views/<tela>.js` e mais dois níveis de componentes. Na rede 4G lenta, cada nível custa cerca de 0,6 s.

O código das telas já era carregado sob demanda (`CARREGADORES` em `app.js`, FE Req 19.4). As fontes já eram WOFF2 com 2 pesos e métricas ajustadas, e os ícones já eram SVG com dimensões.

## O que mudou

1. **`Prototipo/app.js`** (`iniciarApp`): o módulo da primeira tela é pedido junto com `carregarContexto`. A casca só é inserida depois que ele chega, e a tela é montada na mesma tarefa, sem pintura intermediária. Nenhuma outra parte do roteador mudou, e as trocas de tela seguintes funcionam como antes.
2. **`Prototipo/index.html`**:
   - `modulepreload` para o fecho dos imports estáticos de `app.js`;
   - `modulepreload` para os 10 componentes importados por todas as 7 telas (interseção dos grafos de `views/*.js`);
   - `preload` de `dados/exemplo.json`;
   - um script embutido, antes do CSS, que pré-carrega só o `views/<tela>.js` do endereço. Ele espelha `telaDoHash`, inclusive a regra de Configurações para quem não é Administrador.

   `tests/frontend/desempenho.test.js` confere que a lista de pré-carga bate com os grafos, que nenhuma tela é pré-carregada de forma fixa e, com fast-check, que o script escolhe a mesma tela que `app.js`.

Não houve mudança de comportamento nem de visual. As capturas de página inteira das 7 telas a 360, 768 e 1280 px são idênticas byte a byte antes e depois. Os 21 scripts `*-navegador.mjs` passam.

## Alternativas descartadas (YAGNI)

- **Empacotar ou minificar (build).** Reduziria os bytes e as requisições, mas o ADR-002 define o protótipo sem build.
- **Juntar os CSS ou carregar parte deles depois.** Mudaria o tema (dono: `designer-ux-a11y`) e causaria FOUC e CLS nas outras telas.
- **Tirar a pré-carga das fontes.** Liberaria 24 KiB de banda, mas troca a fonte depois da pintura (FE Req 3.9 e 19.5).
- **Carregar `api-chat-real.js` e `api-reviews-real.js` sob demanda.** São só 3,7 KiB, e `api.js` reexporta esses módulos como contrato público.
- **Reduzir `atrasoMs` da API simulada.** Mudaria o comportamento visível (o estado de carregamento).

## Premissas

- **P1. Hospedagem.** A hospedagem não está definida (nota do Req 19 na spec). A medição supõe HTTP/2 com compressão gzip, o que qualquer hospedagem estática comum oferece. Em HTTP/1.1 sem compressão (o servidor dos scripts axe), as cerca de 50 requisições formam fila em 6 conexões e o LCP passa de 6 s. Esse número fica só como referência.
- **P2. Perfil "celular intermediário com rede 4G".** O script mede dois perfis com CPU 4× mais lenta: o 4G lento do Lighthouse Mobile (562,5 ms e 1,47 Mbit/s, o padrão do script) e o "Fast 4G" do DevTools (165 ms e 8,1 Mbit/s).
- **P3. API simulada.** O protótipo espera 150 ms por chamada e faz 3 chamadas em série antes do LCP da Início. Na API real, esse tempo será a latência da rede até a API_Painel, que a medição atual não representa.

## Decisão em aberto (para o product-owner)

No 4G lento, o LCP da Início é de 2660 ms, contra a meta de 2500 ms (antes: 4292 ms). Sem o atraso da API simulada, o 4G lento dá 2224 ms. No 4G rápido, dá 1052 ms. Todas as outras metas do Req 19 são cumpridas nos dois perfis.

O `product-owner` precisa escolher uma destas opções:

- **(a)** definir qual perfil vale para o critério 19.1;
- **(b)** aceitar a diferença como efeito da API simulada e medir de novo com a API real (principal 23.x);
- **(c)** pedir um build ao `arquiteto-python`, o que exige mudar o ADR-002.

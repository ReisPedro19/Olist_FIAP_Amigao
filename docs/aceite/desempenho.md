# Desempenho do front-end (tarefa fe 5.3, issue #179)

Requisitos: FE Req 19.1, 19.2, 19.3, 19.4, 19.6 e 19.7. Decisão e premissas: `docs/decisoes/desempenho-front-end.md`.

## Como medir

```powershell
npm ci; npx playwright install chromium
node tests/frontend/medir-desempenho.mjs                     # 4G lento (Lighthouse Mobile), 3 repetições
node tests/frontend/medir-desempenho.mjs --rede=4g-rapido    # "Fast 4G" do DevTools
node tests/frontend/medir-desempenho.mjs --sem-atraso-api --telas=inicio   # diagnóstico
node tests/frontend/medir-desempenho.mjs --http1 --repeticoes=1            # referência, servidor dos scripts axe
```

O script sai com código 1 quando uma meta não é cumprida na mediana das repetições. Ele não está no `npm test` nem no laço `*-navegador.mjs` do CI, porque os tempos dependem da máquina.

## Perfil

| Item | Valor |
|---|---|
| Aparelho | Chromium (Playwright 1.66.1), tela 412×823, `deviceScaleFactor` 1,75, toque, CPU 4× mais lenta |
| 4G lento (padrão) | Latência de 562,5 ms por requisição, 1,47 Mbit/s de download e 675 kbit/s de upload. É o perfil Mobile do Lighthouse com limitação pelo DevTools |
| 4G rápido | Latência de 165 ms, 8,1 Mbit/s de download e 1,35 Mbit/s de upload. É o "Fast 4G" do DevTools |
| Servidor | HTTP/2 com TLS (certificado autoassinado gerado na hora com `openssl`), gzip (exceto WOFF2), `cache-control: no-store` e cache do navegador desligado, ou seja, sempre a primeira visita |
| Dados | API simulada como no protótipo (`atrasoMs: 150` por chamada) |
| Interações (INP) | Menu sobreposto e troca de tela em todas as telas. Preenchimento e envio do formulário no Amigão. Um chip de filtro em Reviews, Reativação e Log |

Métricas: o LCP é a última entrada `largest-contentful-paint` antes da interação. O CLS é a maior janela de sessão de `layout-shift` sem entrada recente, incluindo a interação. O TBT é aproximado pela soma de (`longtask` − 50 ms) entre o FCP e 5 s depois do LCP. O INP é aproximado pela maior duração por `interactionId` da Event Timing API. Os bytes são o `encodedDataLength` do CDP até o fim da carga. Os valores abaixo são a mediana de 3 repetições, medidas num Mac com Apple Silicon.

## Antes (main 6871099), 4G lento, HTTP/2 com gzip

| Tela | FCP | LCP | CLS | TBT | INP | Requisições | Bytes |
|---|---|---|---|---|---|---|---|
| inicio | 4292 ms | 4292 ms | 0,203 | 0 ms | 48 ms | 52 | 149,0 KiB |
| amigao | 4276 ms | 6824 ms | 0,313 | 0 ms | 40 ms | 57 | 172,9 KiB |
| reviews | 4288 ms | 6308 ms | 0,313 | 0 ms | 48 ms | 58 | 173,9 KiB |
| mercado | 4284 ms | 6860 ms | 0,313 | 0 ms | 56 ms | 57 | 172,1 KiB |
| reativacao | 4272 ms | 6324 ms | 0,313 | 0 ms | 48 ms | 59 | 181,9 KiB |
| log | 4312 ms | 6256 ms | 0,216 | 0 ms | 48 ms | 54 | 149,5 KiB |
| config | 4300 ms | 6228 ms | 0,216 | 0 ms | 56 ms | 53 | 148,3 KiB |

Antes, na rede 4G rápida, a tela Início tinha LCP de 1524 ms e CLS de 0,203, e as demais telas tinham CLS de 0,216 a 0,313. Em todas as telas o LCP da Início era o parágrafo do rodapé, pintado na casca vazia.

## Depois, 4G lento, HTTP/2 com gzip

| Tela | FCP | LCP | CLS | TBT | INP | Requisições | Bytes |
|---|---|---|---|---|---|---|---|
| inicio | 2504 ms | **2660 ms** | 0,000 | 0 ms | 56 ms | 51 | 148,3 KiB |
| amigao | 4024 ms | 4024 ms | 0,000 | 0 ms | 48 ms | 56 | 172,3 KiB |
| reviews | 3468 ms | 3468 ms | 0,000 | 0 ms | 48 ms | 57 | 173,2 KiB |
| mercado | 4032 ms | 4032 ms | 0,000 | 0 ms | 56 ms | 56 | 171,5 KiB |
| reativacao | 3496 ms | 3496 ms | 0,000 | 0 ms | 56 ms | 58 | 181,3 KiB |
| log | 2812 ms | 2812 ms | 0,000 | 0 ms | 56 ms | 53 | 148,8 KiB |
| config | 2804 ms | 2804 ms | 0,000 | 0 ms | 48 ms | 52 | 147,7 KiB |

No Amigão, o estado de carregamento aparece 17 ms depois do envio do formulário (meta: 100 ms).

## Depois, 4G rápido, HTTP/2 com gzip (todas as metas cumpridas)

| Tela | FCP | LCP | CLS | TBT | INP | Requisições | Bytes |
|---|---|---|---|---|---|---|---|
| inicio | 888 ms | 1052 ms | 0,000 | 0 ms | 48 ms | 51 | 148,3 KiB |
| amigao | 1160 ms | 1160 ms | 0,000 | 0 ms | 48 ms | 56 | 172,2 KiB |
| reviews | 984 ms | 984 ms | 0,000 | 0 ms | 48 ms | 57 | 173,2 KiB |
| mercado | 1152 ms | 1152 ms | 0,000 | 0 ms | 40 ms | 57 | 172,8 KiB |
| reativacao | 988 ms | 988 ms | 0,000 | 0 ms | 48 ms | 58 | 181,3 KiB |
| log | 900 ms | 900 ms | 0,000 | 0 ms | 48 ms | 53 | 148,8 KiB |
| config | 892 ms | 892 ms | 0,000 | 0 ms | 56 ms | 52 | 147,6 KiB |

## Resultado por critério

| Critério | Situação |
|---|---|
| 19.1 LCP até 2,5 s na Início | Cumprido no 4G rápido (1052 ms). **Não cumprido no 4G lento (2660 ms)**. Sem o atraso da API simulada, o 4G lento dá 2224 ms (`--sem-atraso-api`; antes era 3988 ms). A diferença vem das 3 chamadas sequenciais da API simulada (`listarSellers`, `obterContexto` e a da tela, 150 ms cada) |
| 19.2 CLS até 0,1 | Cumprido em todas as telas e nos dois perfis (0,000; antes de 0,203 a 0,313) |
| 19.3 INP até 200 ms | Cumprido (de 40 a 56 ms, com a CPU 4× mais lenta) |
| 19.4 Código sob demanda | Cumprido. O script confere que a carga de cada tela não pede `views/<outra>.js` |
| 19.6 Ícones com dimensões | Cumprido. Todos os `svg` têm `width` e `height` (sprite local), e o Painel não tem `img` |
| 19.7 Carregamento do Amigão em até 100 ms | Cumprido (17 ms) |

Referência sem compressão e em HTTP/1.1 (servidor dos scripts axe, 1 repetição, 4G lento): LCP da Início de 7548 ms antes e 6800 ms depois, CLS de 0,203 antes e 0,000 depois, 420 KiB. Com 6 conexões por origem, as cerca de 50 requisições dos módulos sem build formam fila. Por isso esse cenário não representa a hospedagem.

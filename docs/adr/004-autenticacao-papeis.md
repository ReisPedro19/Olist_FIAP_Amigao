# ADR-004: Autenticação simulada e papéis (decisão D2)
- Status: **Aceito** (gate 1.5, usuário, 2026-11-17)
- Data: 2026-11-16
- Autor: arquiteto-python
- Revisão: seguranca-lgpd, dev-backend, dev-frontend
- Tarefa: 1.4 do `tasks.md` da spec principal (issue #5)
- Requisitos: Req 2.5, 2.6, 2.9, 22.2, 22.13, 23.5, 37.10, 38.7, 44.9, 44.11
- Aceite: gate 1.5 (aceito em 2026-11-17 no gate 1.5 (issue #6))
- Premissa de stack: ADR-001 (Python, FastAPI, pydantic, pydantic-settings), com status Aceito (gate 1.5, 2026-11-17). Se o ADR-001 mudar, a decisão de fundo deste ADR continua valendo, e só os nomes das classes mudam.

## Contexto
A decisão D2 do design principal (seção "Decisões em aberto") deixa em aberto a autenticação e a autorização. As opções listadas são SSO da Olist, usuário e senha e token OIDC. O padrão provisório é: na demonstração, a Persona_Seller é escolhida no cabeçalho e o papel de Administrador é simulado. O mecanismo real fica para definir com a Olist.

O que as specs já fixam:
- **Persona_Seller** é um seller do Dataset_Olist escolhido no seletor do cabeçalho. Trocar a persona recarrega todas as áreas (Req 37.3, 37.4). A API_Painel fornece a lista de personas (Req 37.11, `/v1/sellers`).
- **Administrador não autenticado** não vê o item Configurações (Req 37.10).
- **Console_Admin**: usuário sem papel de Administrador tem o acesso negado e a tentativa vai ao Log_Estruturado (Req 44.9). A API_Painel verifica o papel em cada operação administrativa (Req 44.11). Toda alteração registra o responsável (Req 44.10).
- **Ações**: `POST /v1/acoes` exige `ator` humano com `usuario_id` e `papel` (`seller` ou `administrador`) em toda requisição, sem aprovação em lote nem automática (design, Req 2.5, 23.5). A aprovação humana vai ao Log_Estruturado antes de qualquer envio (Req 2.9), e o feedback vai ao log com o identificador do Card (Req 22.13, 38.7).
- **Erros** seguem `{codigo, mensagem, correlacao, detalhes}`, e `ACESSO_NEGADO` já existe na lista de códigos.
- **Segredos** só no Cofre_Segredos, que na demonstração são variáveis de ambiente (D10, Req 32.1).
- **Ambientes**: sandbox, piloto e expansão (design, "Ambientes e roteiro único de piloto"). Só o sandbox roda sem clientes reais.

O risco central é o seguinte. Um modo que aceita "quem sou eu" vindo do cliente é útil na demonstração e perigoso em qualquer ambiente com dados reais. O ADR precisa garantir que esse modo não suba por engano e que o código de autorização seja o mesmo nos dois cenários.

## Opções consideradas

### Opção A: Persona simulada por cabeçalho, resolvida no servidor
O Painel envia um identificador de usuário de demonstração (`X-Demo-Usuario`) em toda requisição. O servidor converte esse identificador em uma identidade (`Principal`) com papel e `seller_id`, usando uma tabela que ele mesmo controla. O cliente nunca informa o papel. Sem segredo, sem tela de login.

### Opção B: JWT local assinado pela própria API
Uma rota de login da demonstração emite JWT HS256 ou RS256. A API valida o token nas demais rotas. Exige uma chave de assinatura (segredo) e uma política de expiração.

### Opção C: OIDC real com provedor externo
Authorization Code com PKCE no Painel e validação de JWT do provedor (JWKS) na API. O provedor pode ser o SSO da Olist, Keycloak, Entra ID ou Auth0.

### Opção D: Usuário e senha locais com sessão em cookie
Tabela de usuários com hash de senha, cookie de sessão e proteção contra CSRF.

### Comparação por critério
| Critério | A: cabeçalho simulado | B: JWT local | C: OIDC real | D: senha local | Vantagem |
|---|---|---|---|---|---|
| Aderência ao padrão do D2 (persona no cabeçalho, Administrador simulado) | Direta | Indireta: exige tela de login que a spec não pede | Fora da demonstração: depende da Olist | Fora do padrão | A |
| Simplicidade para a demonstração e para o Prototipo_Navegavel | Um cabeçalho e uma tabela | Rota de login, emissão, expiração, renovação | Provedor, redirecionamentos, cadastro de usuários | Hash, sessão, CSRF, cadastro | A |
| Segredos | Nenhum | Chave de assinatura no ambiente (risco de vazamento e de uso fora da demonstração) | Sem segredo no Painel (PKCE). A API usa só issuer e JWKS públicos | Hashes de senha e chave de sessão | A e C |
| Segurança se for ao ar por engano | Alta exposição: qualquer cliente se declara Administrador. Precisa de trava de ambiente | Média: o token é válido, mas quem emite é a própria API | Baixa exposição | Média | C |
| Testes sem rede e sem credenciais (DoD) | Imediato | Imediato | Exige provedor falso ou JWKS de teste | Imediato | A e B |
| Caminho para o SSO ou OIDC da Olist | Troca do adaptador por trás de uma porta (esta decisão) | Troca do adaptador. Parte do código de token pode ser reaproveitada em C | É o destino | Precisa ser descartado | A e B com a porta, C no destino |
| Risco de virar "autenticação caseira" de longo prazo | Baixo, por causa da trava de ambiente | Médio: tende a ficar | Nenhum | Alto | A e C |
| Esforço do `dev-backend` e do `dev-frontend` | Mínimo | Médio | Alto, e depende de decisão externa | Alto | A |

### Por que não B e D
O JWT local e a senha local são mecanismos de autenticação reais, mantidos por um time acadêmico, sem requisito que os peça. Eles acrescentam um segredo, uma superfície de ataque e código que seria descartado quando a Olist definir o SSO. A simulação honesta (A) deixa claro que não é segurança, e a trava de ambiente impede que alguém a trate como se fosse.

### Por que C não entra agora
O D2 diz que o mecanismo real deve ser definido com a Olist. Escolher um provedor hoje seria decidir no lugar dela. O OIDC entra como adaptador futuro, por trás da mesma porta, sem refazer a autorização.

## Decisão recomendada
Adotar a **Opção A** na demonstração e no sandbox, com a **autorização separada da autenticação por uma porta**, de modo que a Opção C entre depois como novo adaptador.

### 1. Porta (interface)
Dois conceitos, ambos no servidor:

```python
# src/olist/api/autenticacao.py (nomes provisórios, a estrutura final vem do ADR-003)
class Papel(StrEnum):
    SELLER = "seller"
    ADMINISTRADOR = "administrador"


@dataclass(frozen=True)
class Principal:
    usuario_id: str
    papel: Papel
    seller_id: str | None  # preenchido só para o papel seller


class Autenticador(Protocol):
    def autenticar(self, request: Request) -> Principal:
        """Devolve a identidade ou levanta NaoAutenticado (HTTP 401)."""
```

- A porta é uma dependência do FastAPI (`Depends(obter_principal)`). Nenhuma rota, serviço ou subagente lê cabeçalho de identidade diretamente.
- A autorização usa só o `Principal`: `exigir_papel(Papel.ADMINISTRADOR)` para `/v1/admin/*` e `/v1/analise-humana`, e `exigir_acesso_seller(seller_id)` para as rotas com escopo de seller. Esse código é o mesmo com qualquer adaptador.
- O `ator` de `POST /v1/acoes` e o responsável da Versao_Configuracao vêm do `Principal`. O servidor ignora um `ator` divergente no corpo e responde `ACESSO_NEGADO` quando ele diverge (mudança de contrato, ver "Consequências").

### 2. Adaptadores
| Adaptador | Quando | Como identifica |
|---|---|---|
| `AutenticadorSimulado` | `demo` e `sandbox` | Cabeçalho `X-Demo-Usuario`. Valores aceitos: `seller:<seller_id>` para uma Persona_Seller da lista de `/v1/sellers`, e `admin-demo` para o Administrador simulado. O papel sai de uma tabela do servidor, nunca de um campo enviado pelo cliente. Valor desconhecido gera 401 |
| `AutenticadorOIDC` (futuro, fora do escopo atual) | `piloto` e `expansao` | `Authorization: Bearer <JWT>`. Valida assinatura (JWKS do provedor), `iss`, `aud` e `exp`. Mapeia `sub` para `usuario_id`, uma claim de papel para `Papel` e uma claim de seller para `seller_id`. Os nomes das claims dependem do provedor da Olist |

O contrato HTTP é o mesmo nos dois casos: só muda o cabeçalho que carrega a identidade. O Painel centraliza esse envio em `api.js`, que é o único ponto a alterar (e, no OIDC, o fluxo de login e a renovação do token).

### 3. Como a demonstração simula cada papel
- **Persona_Seller**: o seletor do cabeçalho lista `GET /v1/sellers` e guarda a escolha em `state.js`. Toda requisição leva `X-Demo-Usuario: seller:<seller_id>`. Trocar a persona limpa o estado e recarrega as áreas (Req 37.4).
- **Administrador**: uma opção separada "Entrar como Administrador (demonstração)" no mesmo seletor envia `X-Demo-Usuario: admin-demo`. É o único usuário administrador da demonstração. O item Configurações e a aba "Análise humana" só aparecem com esse perfil (Req 37.10).
- O Painel consulta `GET /v1/sessao` (novo, devolve `usuario_id`, `papel`, `seller_id` e `modo_autenticacao`) para decidir o que exibir. Ocultar o menu é só conveniência. **A decisão de acesso é sempre do servidor.**

### 4. Regras de autorização no servidor
| Rota | Seller | Administrador | Sem identidade |
|---|---|---|---|
| Rotas com `seller_id` (Cards, chat, Reativação, Mercado) | Só o próprio `seller_id`. Outro `seller_id` gera 403 | Leitura em qualquer `seller_id`, para Log/Auditoria e suporte | 401 |
| `POST /v1/acoes` (aprovar, editar, rejeitar, feedback e demais tipos) | Só em Cards do próprio seller | Negado, exceto o encerramento de caso escalado (F-D5) | 401 |
| `/v1/admin/*` e `/v1/analise-humana` | 403 `ACESSO_NEGADO` | Permitido | 401 |
| `/v1/sellers`, `/v1/contexto`, `/v1/sessao` | Permitido | Permitido | 401 |

- A aprovação de mensagem ao cliente é decisão do seller, por isso o Administrador não aprova em nome dele (Req 2.5, 2.6, 23.5). A premissa está nas perguntas do aceite.
- **403** usa o corpo padrão com `codigo: "ACESSO_NEGADO"` e `correlacao`. A mensagem não revela se o recurso existe.
- **401** usa o código novo `NAO_AUTENTICADO` (a incluir na lista de códigos do OpenAPI 3.1 e no Esquema de erro, sob responsabilidade do `arquiteto-python`).
- Toda tentativa negada (401 e 403) gera uma entrada no Log_Estruturado com `usuario_id` (ou `desconhecido`), papel, método, rota, `correlacao` e motivo. Nunca registra o corpo da requisição, valor de segredo nem token completo (Req 44.9).
- O SSE (`/v1/stream/eventos`) passa pela mesma dependência. O `EventSource` do navegador não envia cabeçalhos próprios, então o `dev-frontend` usa `fetch` com leitura de stream nos endpoints de SSE. Passar a identidade por parâmetro de URL fica fora, porque URLs vão para logs e históricos.

**Atualização (23.5, alinhamento ao contrato 1.18.0).** A tabela acima é a regra de origem. O contrato em vigor (`x-papeis` de `contratos/openapi.yaml` 1.18.0) e o código (`exigir_papel`, `exigir_acesso_seller`) ficaram assim, e é isso que vale:

| Rota | Seller | Administrador |
|---|---|---|
| `GET /v1/cards`, `GET /v1/cards/{card_id}`, `GET /v1/reviews/casos*`, `GET /v1/mercado/*`, `GET /v1/reativacao/*`, `GET /v1/inicio`, `GET /v1/log`, `GET /v1/stream/eventos` | Só o próprio `seller_id` | Leitura em qualquer `seller_id` (nas listas e no stream, informa o `seller_id`) |
| `POST /v1/agentes/{agente}/chat` e `POST /v1/agentes/amigao/analises` | Só o próprio `seller_id` | 403 `ACESSO_NEGADO`. As duas rotas geram conteúdo novo (chamam o pipeline e o Gateway_LLM e contam no Orcamento_LLM do seller), então não são "leitura" no sentido desta tabela |
| `POST /v1/acoes`, `POST /v1/acoes/{id}/reversao`, `POST /v1/reviews/casos/{id}/rascunhos` | Só em Cards do próprio seller | 403 `ACESSO_NEGADO`, sem exceção |
| `GET /v1/metricas`, `GET /v1/indicadores`, `/v1/analise-humana*`, `/v1/admin/*` | 403 `ACESSO_NEGADO` | Permitido |
| `GET /v1/sellers`, `GET /v1/sessao`, `GET /v1/contexto`, `GET /v1/categorias` | Permitido | Permitido |
| `GET /v1/openapi.json` | Público, sem identidade | Público, sem identidade |

A exceção F-D5 (o Administrador encerra caso escalado) foi aceita no gate 1.5, mas **não está implementada**: nenhuma rota do contrato 1.18.0 a atende, e `POST /v1/acoes` recusa o Administrador. A rota proposta em `docs/decisoes/sprint-0-pendencias-contrato.md` (#196-P10, `POST /v1/reviews/casos/{id}/encerramento`, só Administrador) continua pendente, e o impacto está em `docs/decisoes/ciclo-do-caso-review.md` (ponto 1) e em `docs/revisoes/arquitetura.md` (item DT-01).

### 5. Trava para o modo simulado não ir à produção
Duas variáveis de ambiente lidas por pydantic-settings, validadas na subida do processo:

| Variável | Valores | Padrão |
|---|---|---|
| `OLIST_AMBIENTE` | `demo`, `sandbox`, `piloto`, `expansao` | `piloto` |
| `OLIST_AUTH_MODO` | `simulado`, `oidc` | `oidc` |

Regras:
1. `OLIST_AUTH_MODO=simulado` só é aceito com `OLIST_AMBIENTE` em `demo` ou `sandbox`. Em qualquer outro caso o processo **não sobe** e registra o motivo (falha fechada). Um teste automatizado cobre a combinação.
2. Os padrões são restritivos. Sem configuração explícita, o ambiente é `piloto` e o modo é `oidc`. Enquanto o `AutenticadorOIDC` não existir, essa combinação também recusa a subida. O `.env.example` traz `demo` e `simulado`, e o README do roteiro de execução local mostra isso.
3. No modo simulado, a rota `/v1/sellers` com a lista de personas e o `AutenticadorSimulado` são os únicos pontos que aceitam `X-Demo-Usuario`. Em modo `oidc` o adaptador simulado nem é instanciado, e um `X-Demo-Usuario` recebido é ignorado.
4. `GET /v1/contexto` e `GET /v1/sessao` informam `modo_autenticacao`. O Painel exibe o selo "Modo simulado" já previsto no cabeçalho (Req 37.3) e acrescenta o aviso "autenticação simulada" quando o modo é `simulado`.
5. Cada subida registra no Log_Estruturado o ambiente e o modo de autenticação.

**Atualização (23.5, alinhamento ao código).** As duas variáveis são lidas por `os.environ` em `olist.composicao.app_do_ambiente` (ADR-008), e a trava fica em `src/olist/api/identidade.py` (o arquivo que este ADR chamava de `autenticacao.py`), com `autorizacao.py` para `exigir_papel` e `exigir_acesso_seller`. O `pydantic-settings` não é usado em nenhum módulo. Os padrões restritivos e a falha fechada continuam como descritos acima.

### 6. Segredos
- O modo simulado não usa segredo. Não existe senha, chave de assinatura nem token no código, na configuração versionada ou nos testes.
- Para o OIDC futuro, o Painel (cliente público com PKCE) não guarda segredo. A API precisa só de `OLIST_OIDC_ISSUER`, `OLIST_OIDC_AUDIENCE` e da URL do JWKS, que são públicos. Se o provedor da Olist exigir um segredo de cliente, ele entra pelo Cofre_Segredos (variável de ambiente, D10) e nunca em log ou resposta.
- A identidade e os tokens nunca vão ao Gateway_LLM nem aparecem em prompts (Req 2.3).

### 7. Testes
- Testes de contrato: 401 sem identidade, 403 para seller em `/v1/admin/*`, 403 para seller lendo outro `seller_id`, 200 para o Administrador.
- Teste de propriedade (a mapear pelo `qa-testes`): para qualquer par (papel, rota administrativa), só `administrador` recebe resposta de sucesso, e toda negativa deixa uma entrada no log.
- Teste da trava: `simulado` com `piloto` ou `expansao` impede a subida.
- Tudo roda sem rede e sem credenciais (DoD). O adaptador OIDC, quando existir, será testado com um JWKS de teste gerado localmente.

```mermaid
flowchart LR
  P[Painel<br/>api.js] -->|X-Demo-Usuario ou Bearer| DEP[obter_principal<br/>Depends]
  DEP --> POR{{Autenticador<br/>Protocol}}
  POR --> SIM[AutenticadorSimulado<br/>demo e sandbox]
  POR -.futuro.-> OIDC[AutenticadorOIDC<br/>piloto e expansão]
  DEP -->|Principal| AUT[exigir_papel<br/>exigir_acesso_seller]
  AUT -->|permitido| ROT[Rotas e serviços]
  AUT -->|401 ou 403| LOG[Log_Estruturado]
  CFG[OLIST_AMBIENTE<br/>OLIST_AUTH_MODO] -->|valida na subida| POR
```

## Consequências
Positivas:
- Demonstração simples, sem segredo e sem tela de login, no padrão do D2.
- A autorização (papéis, escopo por seller, 401 e 403, log de negativas) é construída uma vez e vale com qualquer autenticador. A troca para SSO ou OIDC altera um adaptador e o `api.js`.
- A trava de ambiente falha fechada, e o padrão é o modo restritivo.
- O papel nunca vem do cliente, e o `ator` das ações vem do servidor, o que dá trilha de auditoria confiável (Req 22.13, 44.10).

Negativas e riscos:
- O modo simulado não é segurança. Quem controla o cabeçalho escolhe a persona. Mitigação: só roda em `demo` e `sandbox`, com aviso visível no Painel.
- A trava depende de configuração correta do ambiente. Mitigação: padrões restritivos, teste automatizado e registro da subida no log.
- O Painel não pode usar `EventSource` puro. Mitigação: `fetch` com stream, tratado pelo `dev-frontend` no cliente SSE.
- Antes do piloto com clientes reais, o `AutenticadorOIDC` precisa existir e o provedor da Olist precisa estar definido. Isso vira pendência do piloto, não da demonstração.

Impacto no backlog e no contrato (a tratar depois do aceite):
- Tarefa 10.6 (`dev-backend`): implementa `Autenticador`, `AutenticadorSimulado`, `exigir_papel`, `exigir_acesso_seller` e a trava, em `src/olist/api/autorizacao.py` e `src/olist/api/autenticacao.py`.
- OpenAPI e Esquema de erro (`arquiteto-python`): incluir `GET /v1/sessao`, o código `NAO_AUTENTICADO`, o cabeçalho `X-Demo-Usuario` (marcado como "somente demonstração") e a regra de `ator` derivado do servidor.
- Tarefa 22.1 (API administrativa) e 10.5 (Serviço de Ações) usam o `Principal` como responsável e como `ator`.
- Tarefas de `api.js` e `state.js` (`dev-frontend`): enviar o cabeçalho em um único ponto, esconder Configurações e "Análise humana" pelo papel de `/v1/sessao`, e usar `fetch` com stream no SSE e no chat.
- Observação para o `product-owner`: a tarefa 1.4 no `tasks.md` declara "Depende de: 10.2", mas 10.2 (Montador de Card) é posterior e a tarefa 10.6 é que depende da 1.4. Parece um engano de dependência.

## Requisitos atendidos
| ID | Como este ADR atende |
|---|---|
| Req 37.10 | O Painel oculta Configurações quando `/v1/sessao` não devolve papel `administrador`. A API continua negando o acesso, independentemente do menu |
| Req 44.9 | Seller em qualquer operação do Console_Admin recebe 403 `ACESSO_NEGADO`, e a tentativa vai ao Log_Estruturado |
| Req 44.11 | `exigir_papel(Papel.ADMINISTRADOR)` é dependência de toda rota `/v1/admin/*` |
| Req 2.5, 2.6, 23.5 | O Administrador não aprova em nome do seller, e o `ator` humano vem do servidor |
| Req 2.9, 22.2, 22.13, 38.7 | O `Principal` identifica o responsável de aprovações e feedbacks registrados no log |

Pontos usados como restrição, sem que este ADR os entregue: Req 37.3, 37.4 e 37.11 (seletor e lista de personas), Req 44.10 (responsável das alterações), Req 32.1 (segredos no Cofre_Segredos) e D10.

## Perguntas para o aceite
Responda a cada item para o `scrum-master` registrar no gate 1.5:
1. Você aceita a **Opção A** (persona e Administrador simulados por cabeçalho, resolvidos no servidor) para a demonstração e o sandbox, em vez de JWT local ou OIDC já na demonstração?
2. Você aceita que o modo simulado **só rode em `demo` e `sandbox`**, e que a aplicação **recuse subir** com `simulado` em `piloto` ou `expansao`?
3. O **Administrador simulado é único** (`admin-demo`)? Ou a demonstração precisa de mais de um administrador, por exemplo para mostrar `responsável` diferente no histórico de Versoes_Configuracao?
4. O Administrador pode **ler** dados de qualquer seller (Log/Auditoria, suporte), mas **não aprova** mensagens nem ações em nome do seller, exceto encerrar caso escalado (F-D5). Você concorda?
5. Qual é o **mecanismo real esperado** (SSO da Olist, OIDC de outro provedor, usuário e senha)? Sem resposta, a premissa é OIDC com Authorization Code e PKCE, definido com a Olist antes do piloto.
6. O piloto em sandbox pode usar a autenticação simulada, ou a Olist exige autenticação real já nele? Sem resposta, a premissa é que o sandbox, sem clientes reais, aceita a simulada.
7. Você aceita o código novo `NAO_AUTENTICADO` (401) ao lado do `ACESSO_NEGADO` (403) no contrato de erros?

## Respostas do aceite (gate 1.5, 2026-11-17)

Decisão do usuário no gate 1.5 (issue #6): "Siga as recomendações". Todas as perguntas acima seguem a recomendação do ADR-004. Registro por pergunta:

1. Opção A aceita: persona e Administrador simulados por cabeçalho `X-Demo-Usuario`, resolvidos no servidor (recomendação adotada).
2. O modo simulado só roda em `demo` e `sandbox`. A aplicação recusa subir com `simulado` em `piloto` ou `expansao` (recomendação adotada).
3. Administrador simulado único (`admin-demo`) (recomendação adotada).
4. O Administrador lê dados de qualquer seller, mas não aprova mensagens nem ações em nome do seller, exceto encerrar caso escalado (F-D5) (recomendação adotada).
5. Mecanismo real esperado: OIDC com Authorization Code e PKCE, definido com a Olist antes do piloto (premissa adotada).
6. O piloto em sandbox pode usar a autenticação simulada (premissa adotada).
7. Código `NAO_AUTENTICADO` (401) aceito ao lado de `ACESSO_NEGADO` (403) (recomendação adotada).

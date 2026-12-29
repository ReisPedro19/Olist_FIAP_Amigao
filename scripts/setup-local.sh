#!/usr/bin/env bash
# Primeira configuração do ambiente local (Modo_Simulado, sem rede): `yarn first-all`.
# Só prepara o que falta; não sobe o servidor. Depois, inicie a API com `yarn dev`.
#
# Idempotente: pode rodar de novo sem refazer a carga de dados. Faz:
#   1. `uv sync` (dependências Python);
#   2. garante o `.env` na raiz (copia de `.env.example` se faltar) e gera `PSEUDONIMO_CHAVE` e
#      `REATIVACAO_SALT` quando vazios — nunca deixando os dois iguais (regra B4);
#   3. carrega os dados (Carga_CSV → Dados_Sinteticos → Vitrine) só se a Vitrine não existir.
#
# Requer: uv, Python 3.11+ e os 8 CSVs em Database_Olist/. Para Linux/macOS (bash).

set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

dizer() { printf '\n\033[1;34m==>\033[0m %s\n' "$*"; }

if ! command -v uv >/dev/null 2>&1; then
  echo "erro: 'uv' não encontrado. Instale com https://docs.astral.sh/uv/" >&2
  exit 1
fi

# 1. Dependências Python -------------------------------------------------------
dizer "instalando dependências Python (uv sync)"
uv sync

# 2. .env e chaves locais ------------------------------------------------------
if [ ! -f .env ]; then
  dizer "criando .env a partir de .env.example"
  cp .env.example .env
fi

gerar_se_ausente() {
  local chave="$1"
  if grep -qE "^${chave}=.+" .env; then
    dizer "${chave} já definida no .env"
    return
  fi
  local valor
  valor="$(uv run python -c 'import secrets; print(secrets.token_hex(32))')"
  if grep -q "^${chave}=" .env; then
    sed -i "s|^${chave}=\$|${chave}=${valor}|" .env
  else
    printf '%s=%s\n' "${chave}" "${valor}" >> .env
  fi
  dizer "${chave} gerada (não a escreva em .env.example)"
}

gerar_se_ausente PSEUDONIMO_CHAVE
gerar_se_ausente REATIVACAO_SALT

# Regra B4 do Grupo_Controle (agentes/reativacao): o sal não pode ser a PSEUDONIMO_CHAVE.
_salt="$(sed -n 's/^REATIVACAO_SALT=//p' .env)"
_chave="$(sed -n 's/^PSEUDONIMO_CHAVE=//p' .env)"
if [ -n "${_salt}" ] && [ "${_salt}" = "${_chave}" ]; then
  dizer "REATIVACAO_SALT igual à PSEUDONIMO_CHAVE; gerando outro valor"
  novo_salt="$(uv run python -c 'import secrets; print(secrets.token_hex(32))')"
  sed -i "s|^REATIVACAO_SALT=.*|REATIVACAO_SALT=${novo_salt}|" .env
fi

# 3. Dados (Carga_CSV → Sintéticos → Vitrine), só na primeira vez ---------------
mkdir -p data
if [ -f data/olist_agentes.duckdb ]; then
  dizer "Vitrine já existe (data/olist_agentes.duckdb); pulando a carga de dados."
  dizer "Para recarregar do zero: apague data/olist_agentes.duckdb e data/olist.duckdb."
else
  dizer "Carga_CSV (lê Database_Olist/)"
  uv run python -m olist.dados.carga_csv --banco data/olist.duckdb

  dizer "Dados_Sinteticos"
  uv run python -m olist.dados.sinteticos --banco data/olist.duckdb

  dizer "Publicação da Vitrine"
  uv run python -m olist.dados.publicacao
fi

dizer "Ambiente pronto. Agora suba a API com: yarn dev"

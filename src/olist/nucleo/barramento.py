"""Barramento de Sinais com os 4 tipos autorizados (tarefa 9.2; R-09, R-10, R-20).

Requisitos: 20.1, 20.6, 20.7 e 20.8. Comunicação entre agentes só por estes sinais:
``risco_logistico_alto``, ``log_de_jornada``, ``atendimento_recentemente_aberto`` e
``padrao_recorrente``. O conjunto é fixo no esquema ``contratos/sinais/sinal.json``. Novo tipo
exige checkpoint PDCA e nova versão do esquema (Req 20.8), então o código não o aceita.

Para cada sinal o Barramento:
1. valida o tipo e o sinal inteiro contra o esquema do tipo, que impõe o destino, a origem e
   ``cliente_pseudo`` com ``^cp1_[0-9a-f]{32}$`` (R-09). Sinal fora do contrato é rejeitado e o
   motivo vai ao Log_Estruturado, só com os caminhos dos campos e nunca com os valores;
2. manda ``padrao_recorrente`` à Fila de Análise Humana, sem acionar agente (Req 20.7);
3. entrega os demais ao consumidor do destino, a menos que o agente do destino esteja
   desabilitado: o sinal vai ao log e é descartado (R-20, Req 29.7).

Os consumidores entram por ``registrar_consumidor``. A leitura de ``habilitado`` usa uma única
fotografia da configuração por sinal (Req 30.7).
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Final, Literal

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.nucleo.analise_humana import FilaAnaliseHumana
from olist.nucleo.configuracao.carregador import PASTA_CONTRATOS
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.orquestrador import EmitirSinal, Envelope
from olist.observabilidade.log_estruturado import LogEstruturado

TIPOS_AUTORIZADOS: Final[tuple[str, ...]] = (
    "risco_logistico_alto",
    "log_de_jornada",
    "atendimento_recentemente_aberto",
    "padrao_recorrente",
)
DESTINO_HUMANO: Final = "humano"
# Destino do sinal -> agente cuja habilitação decide a entrega (Detector_Atraso é do Reviews).
AGENTE_DO_DESTINO: Final[Mapping[str, str]] = {
    "detector_atraso": "reviews_alertas",
    "amigao": "amigao",
    "reativacao": "reativacao",
}
CORRELACAO_DESCONHECIDA: Final = "c-sem-correlacao"

StatusSinal = Literal[
    "entregue", "fila_analise_humana", "rejeitado", "descartado", "sem_consumidor", "falhou"
]
Consumidor = Callable[[Mapping[str, Any]], None]


@dataclass(frozen=True)
class ResultadoSinal:
    status: StatusSinal
    tipo: str | None
    motivo: str | None = None
    item_id: str | None = None
    duplicado: bool = False


@lru_cache(maxsize=2)
def _registro(pasta_contratos: Path) -> Registry[Any]:
    registro: Registry[Any] = Registry()
    arquivos = [
        pasta_contratos / "comum.json",
        *sorted((pasta_contratos / "sinais").glob("*.json")),
    ]
    for arquivo in arquivos:
        conteudo = json.loads(arquivo.read_text(encoding="utf-8"))
        registro = registro.with_resource(conteudo["$id"], Resource.from_contents(conteudo))
    return registro


@lru_cache(maxsize=8)
def _validador(pasta_contratos: Path, tipo: str) -> Draft202012Validator:
    arquivo = pasta_contratos / "sinais" / f"{tipo}.json"
    esquema = json.loads(arquivo.read_text(encoding="utf-8"))
    return Draft202012Validator(esquema, registry=_registro(pasta_contratos))


def _caminho(erro: Any) -> str:
    return ".".join(str(p) for p in erro.absolute_path) or "(raiz)"


class Barramento:
    """Valida e entrega os 4 sinais autorizados."""

    def __init__(
        self,
        configuracao: ConfiguracaoViva,
        log: LogEstruturado,
        fila: FilaAnaliseHumana,
        *,
        pasta_contratos: Path = PASTA_CONTRATOS,
    ) -> None:
        self._configuracao = configuracao
        self._log = log
        self._fila = fila
        self._pasta = pasta_contratos
        self._consumidores: dict[str, Consumidor] = {}

    def registrar_consumidor(self, destino: str, consumidor: Consumidor) -> None:
        """Liga o consumidor de um destino da tabela de sinais (ADR-003, regra 3)."""
        if destino not in AGENTE_DO_DESTINO:
            raise ValueError(f"Destino sem agente na tabela de sinais: {destino!r}.")
        self._consumidores[destino] = consumidor

    def emitir(self, sinal: Mapping[str, Any]) -> ResultadoSinal:
        """Valida e entrega um sinal completo (com ``data_referencia``, versão e correlação)."""
        tipo = sinal.get("tipo") if isinstance(sinal, Mapping) else None
        correlacao = self._correlacao(sinal)
        if tipo not in TIPOS_AUTORIZADOS:
            return self._rejeitar(correlacao, tipo, "tipo_nao_autorizado", [])
        problemas = sorted(
            {
                _caminho(e) + ":" + str(e.validator)
                for e in _validador(self._pasta, tipo).iter_errors(sinal)
            }
        )
        if problemas:
            return self._rejeitar(correlacao, tipo, "sinal_fora_do_contrato", problemas)
        copia = copy.deepcopy(dict(sinal))
        if tipo == "padrao_recorrente":
            registro = self._fila.registrar(copia)
            return ResultadoSinal(
                "fila_analise_humana", tipo, item_id=registro.item.id, duplicado=registro.duplicado
            )
        return self._entregar(copia, tipo, correlacao)

    def emissor_para(self, envelope: Envelope) -> EmitirSinal:
        """Função de emitir sinal que o Orquestrador passa ao agente (ADR-003, regra 3).

        Completa ``data_referencia``, ``versao_config`` e ``correlacao`` com os do envelope e
        rejeita sinal cuja ``origem`` não é o agente da execução.
        """

        def emitir(parcial: Mapping[str, Any]) -> ResultadoSinal:
            if parcial.get("origem") != envelope.agente:
                return self._rejeitar(
                    envelope.correlacao, parcial.get("tipo"), "origem_divergente", ["origem"]
                )
            sinal = {
                **parcial,
                "data_referencia": envelope.data_referencia.isoformat(),
                "versao_config": envelope.versao_config,
                "correlacao": envelope.correlacao,
            }
            return self.emitir(sinal)

        return emitir

    def _entregar(self, sinal: dict[str, Any], tipo: str, correlacao: str) -> ResultadoSinal:
        destino = str(sinal["destino"])
        agente = AGENTE_DO_DESTINO[destino]
        versao = self._configuracao.vigente()
        if not versao.esta_habilitado(agente):
            self._registrar(
                correlacao, "sinal_descartado", tipo, sinal, agente, "agente_desabilitado"
            )
            return ResultadoSinal("descartado", tipo, "agente_desabilitado")
        consumidor = self._consumidores.get(destino)
        if consumidor is None:
            self._registrar(
                correlacao, "sinal_sem_consumidor", tipo, sinal, agente, "sem_consumidor"
            )
            return ResultadoSinal("sem_consumidor", tipo, "sem_consumidor")
        try:
            consumidor(sinal)
        except Exception as erro:
            # Só o nome da exceção: nem o sinal nem a mensagem vão ao log (LGPD, R-09).
            self._log.registrar(
                correlacao=correlacao,
                evento="sinal_falha_entrega",
                agente=agente,
                versao_config=int(sinal["versao_config"]),
                resultado={"motivo": "falha_na_entrega", "erro": type(erro).__name__},
                detalhes={"tipo": tipo, "origem": sinal["origem"], "destino": sinal["destino"]},
            )
            return ResultadoSinal("falhou", tipo, "falha_na_entrega")
        self._registrar(correlacao, "sinal_entregue", tipo, sinal, agente, None)
        return ResultadoSinal("entregue", tipo)

    def _rejeitar(
        self, correlacao: str, tipo: Any, motivo: str, problemas: list[str]
    ) -> ResultadoSinal:
        self._log.registrar(
            correlacao=correlacao,
            evento="sinal_rejeitado",
            resultado={"motivo": motivo},
            detalhes={
                "tipo": tipo if tipo in TIPOS_AUTORIZADOS else "(desconhecido)",
                "problemas": problemas,
            },
        )
        return ResultadoSinal("rejeitado", tipo if isinstance(tipo, str) else None, motivo)

    def _registrar(
        self,
        correlacao: str,
        evento: str,
        tipo: str,
        sinal: Mapping[str, Any],
        agente: str,
        motivo: str | None,
    ) -> None:
        self._log.registrar(
            correlacao=correlacao,
            evento=evento,
            agente=agente,
            versao_config=int(sinal["versao_config"]),
            resultado=None if motivo is None else {"motivo": motivo},
            detalhes={"tipo": tipo, "origem": sinal["origem"], "destino": sinal["destino"]},
        )

    @staticmethod
    def _correlacao(sinal: Any) -> str:
        valor = sinal.get("correlacao") if isinstance(sinal, Mapping) else None
        return valor if isinstance(valor, str) and valor else CORRELACAO_DESCONHECIDA

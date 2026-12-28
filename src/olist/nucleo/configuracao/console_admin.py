"""Perfis_LLM e Modo_Simulado do Console_Admin (tarefa 22.1; Req 44.3, 44.5, 36.4, 32.6, 32.7).

O Serviço de Versões guarda o conteúdo dos perfis (item ``perfis`` de ``config_versao``). Este
módulo acrescenta o que o Console precisa e que não é configuração:

- **Visão do perfil (Req 32.7, 47.8).** Nome do segredo (``segredo_ref``) e o indicador de
  presença, nunca o valor. ``disponibilidade`` é ``indisponivel`` quando o segredo referenciado
  não existe no Cofre_Segredos (Req 32.6). ``transferencia_internacional`` é derivado: perfil
  não local com região fora da tabela de regiões do Brasil (regra conservadora do contrato).
- **Ativação (Req 34.6, 32.6, 47.10).** Ativar um perfil confere, nesta ordem: o segredo
  presente (senão ``PerfilIndisponivel``), o RIPD aprovado quando o ambiente o exige e o perfil
  não é local (``ripd_ausente``) e um teste de conexão feito na hora (``teste_conexao_falhou``).
  Falhou, nada é gravado.
- **Estado operacional.** ``ativo`` e ``ultimo_teste`` ficam em memória, por perfil, e
  ``ultimo_teste`` sempre se refere ao conteúdo gravado: editar o perfil apaga o teste anterior.
- **Modo_Simulado (Req 36.4).** Campo ``modo_simulado`` da Configuracao_Global, trocado por versão
  nova e Recarga_Quente. Desligar exige um perfil real ativo e com segredo presente.

Nada aqui abre rede: o teste de conexão e a presença do segredo entram por porta (o Gateway_LLM e
o Cofre_Segredos são da camada ``llm``, que o núcleo não importa, ADR-003). O relógio é injetado
e só data o teste, para auditoria. Nenhum cálculo de negócio usa a data atual.

Idempotência. Conteúdo igual ao gravado não cria versão (o Serviço de Versões compara o hash).
Cadastrar de novo o mesmo perfil, com o mesmo conteúdo, devolve o perfil existente. Pedir o
Modo_Simulado no estado em que ele já está devolve a versão ativa da Global.
"""

from __future__ import annotations

import copy
import re
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final

import yaml

from olist.nucleo.configuracao.carregador import PASTA_CONTRATOS, violacao
from olist.nucleo.configuracao.modelos import (
    ConjuntoConfiguracao,
    Documento,
    ErroConfiguracao,
    modo_simulado_do_global,
)
from olist.nucleo.configuracao.recarga import ConfiguracaoVigente, ConfiguracaoViva
from olist.nucleo.configuracao.versoes import (
    ID_GLOBAL,
    ID_PERFIS,
    VersaoConfiguracao,
    validar_completo,
)

PROVEDOR_SIMULADO: Final = "simulado"
#: Tabela provisória de regiões do Brasil (``docs/governanca/lgpd.md``, seção 7.1, [VALIDAR]).
#: Região fora dela, inclusive ``regiao-a-definir``, conta como transferência internacional.
REGIOES_BRASIL: Final = frozenset({"br", "sa-east-1", "brazilsouth", "southamerica-east1"})
#: Ambientes em que a ativação de perfil não local dispensa o RIPD (lgpd.md, seção 8.1).
AMBIENTES_SEM_RIPD: Final = frozenset({"demo", "sandbox"})
MOTIVO_TESTE_INDISPONIVEL: Final = "teste_indisponivel"
MOTIVO_SEGREDO_AUSENTE: Final = "segredo_ausente"
_BLOCO_YAML: Final = re.compile(r"```yaml\s*\n(.*?)```", re.DOTALL)


@dataclass(frozen=True)
class ResultadoConexao:
    """O que o testador devolve: sucesso, latência medida e motivo da falha."""

    ok: bool
    latencia_ms: int | None
    motivo: str | None


@dataclass(frozen=True)
class ResultadoTeste:
    """``ResultadoTeste`` do contrato: o resultado da conexão com a data e hora do teste."""

    ok: bool
    latencia_ms: int | None
    motivo: str | None
    ts: datetime


Testador = Callable[[Mapping[str, Any]], ResultadoConexao]
SegredoPresente = Callable[[str], bool]
RipdAprovado = Callable[[str], bool]
Relogio = Callable[[], datetime]


def testar_sem_rede(perfil: Mapping[str, Any]) -> ResultadoConexao:
    """Testador padrão, sem rede. O perfil simulado passa (Req 36.1). Os demais falham fechado
    com ``teste_indisponivel`` até o teste real da tarefa 23.2 entrar no lugar desta função."""
    if perfil.get("provedor") == PROVEDOR_SIMULADO:
        return ResultadoConexao(True, 0, None)
    return ResultadoConexao(False, None, MOTIVO_TESTE_INDISPONIVEL)


def ripd_aprovado(lgpd_md: Path | None, perfil_id: str) -> bool:
    """Lê o bloco ``ripd`` de ``docs/governanca/lgpd.md`` (seção 8.2) a cada consulta.

    Aprovado só com ``status = aprovado`` e o ``perfil_id`` em ``perfis_cobertos``. Arquivo ausente,
    bloco malformado ou status desconhecido contam como ausente (falha fechada, Req 47.10).
    """
    if lgpd_md is None or not lgpd_md.is_file():
        return False
    for bloco in _BLOCO_YAML.findall(lgpd_md.read_text(encoding="utf-8")):
        try:
            doc = yaml.safe_load(bloco)
        except yaml.YAMLError:
            continue
        ripd = doc.get("ripd") if isinstance(doc, Mapping) else None
        if isinstance(ripd, Mapping):
            cobertos = ripd.get("perfis_cobertos")
            return (
                ripd.get("status") == "aprovado"
                and isinstance(cobertos, list)
                and perfil_id in cobertos
            )
    return False


def transferencia_internacional(perfil: Mapping[str, Any]) -> bool:
    """Perfil não local com região fora da tabela do Brasil (Req 47.8). Local é sempre falso."""
    if perfil.get("local") is True:
        return False
    return perfil.get("regiao_processamento") not in REGIOES_BRASIL


@dataclass(frozen=True)
class VisaoPerfil:
    """``PerfilLlm`` do contrato: sem valor de segredo, só o nome e a presença (Req 32.7)."""

    id: str
    provedor: str
    modelo: str | None
    endpoint: str | None
    segredo_ref: str | None
    segredo_presente: bool
    local: bool
    regiao_processamento: str | None
    transferencia_internacional: bool
    parametros: Documento
    ativo: bool
    disponibilidade: str
    ultimo_teste: ResultadoTeste | None


class PerfilIndisponivel(LookupError):
    """Ativação recusada porque o segredo do perfil não existe (Req 32.6). Só o NOME do segredo."""

    def __init__(self, segredo_ref: str) -> None:
        self.segredo_ref = segredo_ref
        super().__init__(f"Segredo ausente: {segredo_ref}.")


@dataclass(frozen=True)
class AlteracaoPerfil:
    """Resultado de um cadastro ou edição: a visão nova, a versão criada e a troca de ``ativo``.

    ``versao`` é ``None`` quando o conteúdo era igual ao gravado.
    """

    perfil: VisaoPerfil
    versao: VersaoConfiguracao | None
    ativo_anterior: bool
    criado: bool = False


@dataclass(frozen=True)
class AlteracaoModo:
    """Resultado do ``PUT /v1/admin/modo-simulado``. ``versao`` é ``None`` se nada mudou."""

    modo_simulado: bool
    versao: VersaoConfiguracao | None


@dataclass
class _EstadoPerfil:
    ativo: bool
    ultimo_teste: ResultadoTeste | None = None


def _documento_do_perfil(entrada: Mapping[str, Any]) -> Documento:
    """Corpo ``PerfilLlmEntrada`` sem ``ativo`` (estado, não configuração) e sem nulos.

    No contrato da API, nulo e ausente valem o mesmo. No ``perfil_llm.json`` o perfil simulado
    nem aceita ``modelo`` e ``endpoint``, então o nulo sai antes de validar.
    """
    return {k: copy.deepcopy(v) for k, v in entrada.items() if k != "ativo" and v is not None}


class ServicoConsoleAdmin:
    """Operações de Perfis_LLM e do Modo_Simulado do Console_Admin, sobre a configuração viva.

    Uma trava reentrante serializa as operações, então o estado em memória e a versão gravada
    não se desencontram quando dois administradores editam ao mesmo tempo. O teste de conexão
    avulso (``testar``) roda fora da trava. A ativação (``_gravar``) ainda testa com a trava presa.
    """

    def __init__(
        self,
        configuracao: ConfiguracaoViva,
        *,
        segredo_presente: SegredoPresente,
        relogio: Relogio,
        testador: Testador = testar_sem_rede,
        exige_ripd: bool = True,
        ripd: RipdAprovado | None = None,
        pasta_contratos: Path = PASTA_CONTRATOS,
    ) -> None:
        self.configuracao = configuracao
        self._segredo_presente = segredo_presente
        self._relogio = relogio
        self._testador = testador
        self._exige_ripd = exige_ripd
        self._ripd: RipdAprovado = ripd or (lambda _perfil_id: False)
        self._pasta = pasta_contratos
        self._estado: dict[str, _EstadoPerfil] = {}
        self._trava = threading.RLock()

    @classmethod
    def para_ambiente(
        cls,
        ambiente: str,
        configuracao: ConfiguracaoViva,
        *,
        segredo_presente: SegredoPresente,
        relogio: Relogio,
        lgpd_md: Path | None,
        testador: Testador = testar_sem_rede,
    ) -> ServicoConsoleAdmin:
        """O RIPD vale fora de ``demo`` e ``sandbox`` (falha fechada) e é lido de ``lgpd_md``."""
        return cls(
            configuracao,
            segredo_presente=segredo_presente,
            relogio=relogio,
            testador=testador,
            exige_ripd=ambiente not in AMBIENTES_SEM_RIPD,
            ripd=lambda perfil_id: ripd_aprovado(lgpd_md, perfil_id),
        )

    # ------------------------------------------------------------------ leitura

    def listar(self) -> list[VisaoPerfil]:
        """Perfis da configuração vigente, na ordem do arquivo."""
        with self._trava:
            return [self._visao(p) for p in self.configuracao.vigente().perfis()]

    def perfil_ativo(self, perfil_id: str) -> bool:
        """Diz se o perfil está ativo, para o Gateway_LLM tirar os inativos da cadeia (Req 34.6).

        Perfil fora da configuração vigente conta como inativo (falha fechada).
        """
        with self._trava:
            try:
                doc = self._perfil(self.configuracao.vigente(), perfil_id)
            except KeyError:
                return False
            return self._estado_de(doc).ativo

    def obter(self, perfil_id: str) -> VisaoPerfil:
        """Visão de um perfil. ``KeyError`` se ele não existe."""
        with self._trava:
            return self._visao(self._perfil(self.configuracao.vigente(), perfil_id))

    # ------------------------------------------------------------------ escrita

    def criar(self, entrada: Mapping[str, Any], responsavel: str) -> AlteracaoPerfil:
        """Cadastra o perfil (Req 44.3). Mesmo id com o mesmo conteúdo devolve o existente.

        Mesmo id com conteúdo diferente: ``ErroConfiguracao`` com ``perfil_duplicado``.
        """
        with self._trava:
            vigente = self.configuracao.vigente()
            doc = _documento_do_perfil(entrada)
            perfil_id = str(doc.get("id", ""))
            perfis = vigente.perfis()
            existente = next((p for p in perfis if p.get("id") == perfil_id), None)
            if existente is not None and existente != doc:
                raise ErroConfiguracao([violacao("id", "perfil_duplicado")])
            novos = perfis if existente is not None else [*perfis, doc]
            return self._gravar(
                vigente,
                perfil_id,
                doc,
                novos,
                bool(entrada.get("ativo", False)),
                responsavel,
                criado=existente is None,
            )

    def atualizar(
        self, perfil_id: str, entrada: Mapping[str, Any], responsavel: str
    ) -> AlteracaoPerfil:
        """Edita o perfil e liga ou desliga ``ativo`` (Req 44.3, 34.6). ``KeyError`` se não existe.

        O corpo é o perfil inteiro: ``ativo`` ausente vale falso, como no contrato.
        """
        with self._trava:
            vigente = self.configuracao.vigente()
            self._perfil(vigente, perfil_id)
            doc = _documento_do_perfil(entrada)
            if doc.get("id") != perfil_id:
                raise ErroConfiguracao([violacao("id", "id_divergente")])
            novos = [doc if p.get("id") == perfil_id else p for p in vigente.perfis()]
            return self._gravar(
                vigente, perfil_id, doc, novos, bool(entrada.get("ativo", False)), responsavel
            )

    def testar(self, perfil_id: str) -> ResultadoTeste:
        """Teste de conexão do perfil gravado (Req 34.5). Falha é resultado, não erro.

        O teste abre rede (até o timeout do transporte) e roda fora da trava: o Gateway_LLM
        consulta ``perfil_ativo`` em toda chamada e não pode esperar um teste lento. O resultado
        só é gravado se o perfil vigente ainda for o testado. Se ele mudou no meio, o teste se
        refere a um conteúdo que não existe mais e volta só para quem pediu.
        """
        with self._trava:
            doc = copy.deepcopy(self._perfil(self.configuracao.vigente(), perfil_id))
        resultado = self._testar(doc)
        with self._trava:
            try:
                atual = self._perfil(self.configuracao.vigente(), perfil_id)
            except KeyError:
                return resultado
            if atual == doc:
                self._estado_de(atual).ultimo_teste = resultado
        return resultado

    def alternar_modo_simulado(self, valor: bool, responsavel: str) -> AlteracaoModo:
        """Liga ou desliga o Modo_Simulado por versão nova da Global (Req 36.4, 44.5)."""
        with self._trava:
            vigente = self.configuracao.vigente()
            global_ = vigente.conjunto().global_
            if modo_simulado_do_global(global_) == valor:
                return AlteracaoModo(valor, None)
            if not valor and not self._ha_perfil_real_ativo(vigente):
                raise ErroConfiguracao([violacao("modo_simulado", "sem_perfil_real_ativo")])
            global_["modo_simulado"] = valor
            versao = self.configuracao.aplicar(ID_GLOBAL, global_, responsavel)
            return AlteracaoModo(valor, versao)

    # ------------------------------------------------------------------ apoio

    def _gravar(
        self,
        vigente: ConfiguracaoVigente,
        perfil_id: str,
        doc: Documento,
        perfis: list[Documento],
        ativar: bool,
        responsavel: str,
        *,
        criado: bool = False,
    ) -> AlteracaoPerfil:
        conjunto = vigente.conjunto()
        gravado = next((p for p in conjunto.perfis if p.get("id") == perfil_id), None)
        mudou = gravado != doc
        candidato = ConjuntoConfiguracao(conjunto.global_, conjunto.agentes, perfis)
        achados = validar_completo(candidato, self._pasta)
        if achados:
            raise ErroConfiguracao(achados)
        estado = self._estado.get(perfil_id)
        ativo_anterior = self._ativo_inicial(gravado) if estado is None else estado.ativo
        teste: ResultadoTeste | None = None
        if ativar and (mudou or not ativo_anterior):
            teste = self._checar_ativacao(doc, guardar_falha=not mudou)
        versao = self.configuracao.aplicar(ID_PERFIS, {"perfis": perfis}, responsavel)
        criada = versao if versao.versao > vigente.versao else None
        novo = self._estado_de(doc)
        if mudou:
            novo.ultimo_teste = None
        if teste is not None:
            novo.ultimo_teste = teste
        novo.ativo = ativar
        return AlteracaoPerfil(self._visao(doc), criada, ativo_anterior, criado)

    def _checar_ativacao(self, doc: Documento, *, guardar_falha: bool) -> ResultadoTeste:
        """Segredo, RIPD e teste de conexão, nessa ordem. Falha levanta e não ativa."""
        ref = doc.get("segredo_ref")
        if isinstance(ref, str) and not self._segredo_presente(ref):
            raise PerfilIndisponivel(ref)
        if self._exige_ripd and doc.get("local") is not True and not self._ripd(str(doc["id"])):
            raise ErroConfiguracao([violacao("ativo", "ripd_ausente")])
        teste = self._testar(doc)
        if not teste.ok:
            if guardar_falha:  # o conteúdo testado é o gravado: o Console mostra a falha
                self._estado_de(doc).ultimo_teste = teste
            raise ErroConfiguracao([violacao("ativo", "teste_conexao_falhou")])
        return teste

    def _testar(self, doc: Mapping[str, Any]) -> ResultadoTeste:
        ts = self._relogio()
        if ts.tzinfo is None:
            raise ValueError("O relógio deve devolver data e hora com fuso (ISO 8601).")
        ref = doc.get("segredo_ref")
        if isinstance(ref, str) and not self._segredo_presente(ref):
            return ResultadoTeste(False, None, MOTIVO_SEGREDO_AUSENTE, ts)
        conexao = self._testador(copy.deepcopy(dict(doc)))
        motivo = None if conexao.ok else (conexao.motivo or "falha_desconhecida")
        return ResultadoTeste(conexao.ok, conexao.latencia_ms, motivo, ts)

    def _ha_perfil_real_ativo(self, vigente: ConfiguracaoVigente) -> bool:
        return any(
            p.get("provedor") != PROVEDOR_SIMULADO
            and self._estado_de(p).ativo
            and self._disponivel(p)
            for p in vigente.perfis()
        )

    def _disponivel(self, doc: Mapping[str, Any]) -> bool:
        ref = doc.get("segredo_ref")
        return not isinstance(ref, str) or self._segredo_presente(ref)

    @staticmethod
    def _ativo_inicial(doc: Mapping[str, Any] | None) -> bool:
        """Perfil simulado começa ativo: não usa rede nem segredo e sempre passa no teste.
        Os demais começam inativos e só ativam por edição com o teste aprovado (Req 34.6)."""
        return doc is not None and doc.get("provedor") == PROVEDOR_SIMULADO

    def _estado_de(self, doc: Mapping[str, Any]) -> _EstadoPerfil:
        perfil_id = str(doc["id"])
        if perfil_id not in self._estado:
            self._estado[perfil_id] = _EstadoPerfil(self._ativo_inicial(doc))
        return self._estado[perfil_id]

    @staticmethod
    def _perfil(vigente: ConfiguracaoVigente, perfil_id: str) -> Documento:
        for p in vigente.perfis():
            if p.get("id") == perfil_id:
                return p
        raise KeyError(perfil_id)

    def _visao(self, doc: Mapping[str, Any]) -> VisaoPerfil:
        estado = self._estado_de(doc)
        ref = doc.get("segredo_ref")
        presente = self._disponivel(doc)
        parametros = doc.get("parametros")
        return VisaoPerfil(
            id=str(doc["id"]),
            provedor=str(doc["provedor"]),
            modelo=doc.get("modelo"),
            endpoint=doc.get("endpoint"),
            segredo_ref=ref if isinstance(ref, str) else None,
            segredo_presente=presente,
            local=bool(doc.get("local")),
            regiao_processamento=doc.get("regiao_processamento"),
            transferencia_internacional=transferencia_internacional(doc),
            parametros=copy.deepcopy(dict(parametros)) if isinstance(parametros, Mapping) else {},
            ativo=estado.ativo,
            disponibilidade="disponivel" if presente else "indisponivel",
            ultimo_teste=estado.ultimo_teste,
        )

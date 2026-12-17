"""Leitura e gravação de um arquivo JSON. Só a pasta `omac/dados` usa isto diretamente."""

from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path

from . import esquema


class DadosIlegiveis(ValueError):
    """O arquivo existe, mas não dá para entender. Nunca é sobrescrito em silêncio."""


def ler_json(caminho: Path, conteudo: str) -> dict | None:
    """O dicionário do arquivo, ou None se ele não existe. `conteudo` vai na mensagem de erro."""
    if not caminho.exists():
        return None
    try:
        lidos = json.loads(caminho.read_text(encoding="utf-8"))
        if not isinstance(lidos, dict):
            raise ValueError
    except (OSError, ValueError) as e:
        raise DadosIlegiveis(f"Não consegui ler “{caminho.name}”. {conteudo} estão nesse arquivo.") from e
    return lidos


def carregar_json(caminho: Path, padrao: dict, conteudo: str) -> dict:
    """`padrao` completa o que faltar; `conteudo` diz na mensagem de erro o que está no arquivo."""
    dados = copy.deepcopy(padrao)
    dados.update(ler_json(caminho, conteudo) or {})
    return dados


def conteudo_json(dados) -> bytes:
    return json.dumps(dados, ensure_ascii=False, indent=2).encode("utf-8")


def salvar_json(caminho: Path, dados: dict) -> None:
    # Escreve em outro arquivo e troca: uma queda de energia não corrompe o que já estava salvo.
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(f"{caminho.name}.tmp")
    temporario.write_bytes(conteudo_json(dados))
    os.replace(temporario, caminho)



# --- Trocar vários arquivos de uma vez (1.20.2) ------------------------------------------------

ANTES = ".antes"  # o arquivo de antes, enquanto a troca não termina
DIARIO = "troca-pendente.json"  # existe só enquanto uma troca está no meio


_DE_MODELO = re.compile(r"[0-9a-f]{12}\.[a-z0-9]{1,5}")  # "<id>.<extensão>" (modelos/modelos.RE_GUARDADO)


class TrocaIncompleta(OSError):
    """A troca falhou e não deu para desfazer. O diário ficou: ao abrir, o OMAC tenta de novo."""


def gravar_juntos(pasta: Path, trocas: list[tuple[Path, bytes | None]]) -> None:
    """Troca vários arquivos da pasta dos dados: todos ou nenhum. `None` apaga o arquivo.

    1. Escreve todos os temporários. Disco cheio e falta de permissão aparecem aqui: os
       temporários são apagados e nada mudou.
    2. Grava o diário (o que vai ser trocado e o que existia antes).
    3. Troca só renomeando: o atual vira "<nome>.antes" e o temporário toma o lugar.
    4. Apaga o diário: a troca valeu. Depois apaga os ".antes" (os que sobrarem são apagados
       ao abrir).
    Se der erro em 3 ou 4, desfaz pelo diário. Se nem isso der certo, o diário fica: o armazém
    para de gravar e, ao abrir, `recuperar_pendentes` desfaz (até conseguir, o OMAC só lê).
    Temporários e diário vão para o disco (fsync) antes das renomeações. O que sobra de risco é o
    do próprio sistema de arquivos (no NTFS, a renomeação é registrada no journal dele).
    """
    diario = pasta / DIARIO
    if diario.exists():
        raise TrocaIncompleta("Uma gravação anterior ficou pela metade. Feche e abra o OMAC para ele arrumar.")
    temporarios = []
    try:
        for caminho, conteudo in trocas:
            _antes(caminho).unlink(missing_ok=True)  # sobra de uma troca que já tinha valido
            if conteudo is not None:
                caminho.parent.mkdir(parents=True, exist_ok=True)
                temporarios.append(_tmp(caminho))
                _escrever_firme(_tmp(caminho), conteudo)
        # O diário também só vai para o lugar depois de estar no disco.
        temporarios.append(_tmp(diario))
        _escrever_firme(_tmp(diario), conteudo_json({"trocas": [
            {"arquivo": c.relative_to(pasta).as_posix(), "tinha": c.exists()} for c, _ in trocas]}))
        os.replace(_tmp(diario), diario)
    except BaseException:
        _apagar(temporarios)
        raise
    try:
        for caminho, conteudo in trocas:
            if caminho.exists():
                os.replace(caminho, _antes(caminho))
            if conteudo is not None:
                os.replace(_tmp(caminho), caminho)
        diario.unlink()
    except BaseException as erro:
        try:
            _desfazer(diario)
        except Exception as e:  # noqa: BLE001 — qualquer falha aqui deixa o diário para depois
            raise TrocaIncompleta(
                f"A gravação falhou ({_motivo(erro)}) e não deu para desfazer agora ({_motivo(e)}). Para não "
                "misturar dados, o OMAC parou de gravar: feche e abra o OMAC de novo (ele desfaz ao abrir).") from erro
        raise
    _apagar([_antes(c) for c, _ in trocas])


def recuperar_pendentes(pasta: Path) -> str:
    """Ao abrir. Se uma troca ficou no meio (há diário), desfaz; se não der, devolve o motivo
    (o OMAC abre só para ler). Sem diário, os ".antes" que sobraram são de trocas que valeram:
    são apagados."""
    diario = pasta / DIARIO
    if diario.exists():
        try:
            _desfazer(diario)
        except Exception as e:  # noqa: BLE001
            return (f"Uma gravação ficou pela metade e não deu para desfazer ({_motivo(e)}). Para não misturar "
                    "dados, o OMAC está só mostrando. Feche outros programas que usem a pasta dos dados (ou "
                    "reinicie o computador) e abra o OMAC de novo.")
    if pasta.is_dir():
        # Só os ".antes" dos arquivos do OMAC (os de dados e os dos modelos); nada mais é tocado.
        _apagar([a for a in [*pasta.glob(f"*{ANTES}"), *pasta.glob(f"{esquema.PASTA_MODELOS}/*{ANTES}")]
                 if a.name[: -len(ANTES)] in esquema.DO_BACKUP
                 or (a.parent.name == esquema.PASTA_MODELOS and _DE_MODELO.fullmatch(a.name[: -len(ANTES)]))])
    return ""


def _desfazer(diario: Path) -> None:
    """Volta cada arquivo do diário ao que era antes; só então apaga o diário."""
    pasta = diario.parent
    for item in reversed(json.loads(diario.read_text(encoding="utf-8"))["trocas"]):
        caminho = pasta / item["arquivo"]
        if item["tinha"]:
            if _antes(caminho).exists():  # já tinha sido trocado: o de antes volta por cima
                os.replace(_antes(caminho), caminho)
            elif not caminho.exists():  # não devia acontecer: melhor só mostrar do que seguir sem ele
                raise OSError(f"“{item['arquivo']}” sumiu durante a troca")
        else:
            caminho.unlink(missing_ok=True)  # não existia antes da troca
        _tmp(caminho).unlink(missing_ok=True)
    diario.unlink()


def _escrever_firme(caminho: Path, conteudo: bytes) -> None:
    with open(caminho, "wb") as f:
        f.write(conteudo)
        f.flush()
        os.fsync(f.fileno())


def _motivo(erro: BaseException) -> str:
    return getattr(erro, "strerror", None) or str(erro) or erro.__class__.__name__


def _tmp(caminho: Path) -> Path:
    return caminho.with_name(f"{caminho.name}.tmp")


def _antes(caminho: Path) -> Path:
    return caminho.with_name(f"{caminho.name}{ANTES}")


def _apagar(caminhos) -> None:
    for c in caminhos:
        try:
            c.unlink(missing_ok=True)
        except OSError:
            pass

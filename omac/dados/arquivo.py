"""Leitura e gravação de um arquivo JSON. Só a pasta `omac/dados` usa isto diretamente."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path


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


class TrocaIncompleta(OSError):
    """A troca falhou e nem tudo pôde ser desfeito. A mensagem diz o que ficou como estava."""


def gravar_juntos(trocas: list[tuple[Path, bytes | None]]) -> None:
    """Troca vários arquivos: todos ou nenhum. `None` apaga o arquivo.

    1. Escreve todos os temporários. É aqui que disco cheio e falta de permissão aparecem:
       se der erro, os temporários são apagados e nada mudou.
    2. Troca um por um só renomeando (o atual vira "<nome>.antes" e o temporário toma o lugar).
       Renomear não precisa de espaço em disco; se der erro, os já trocados voltam (renomeando).
    3. Apaga os ".antes".
    Risco que sobra: o computador desligar no meio do passo 2 (`recuperar_pendentes` arruma o
    arquivo que ficou só como ".antes").
    """
    temporarios = []
    try:
        for caminho, conteudo in trocas:
            if conteudo is not None:
                caminho.parent.mkdir(parents=True, exist_ok=True)
                temporario = caminho.with_name(f"{caminho.name}.tmp")
                temporarios.append(temporario)
                temporario.write_bytes(conteudo)
    except BaseException:
        _apagar(temporarios)
        raise
    trocados: list[tuple[Path, bool]] = []
    try:
        for caminho, conteudo in trocas:
            tinha = caminho.exists()
            if tinha:
                os.replace(caminho, _antes(caminho))
            trocados.append((caminho, tinha))
            if conteudo is not None:
                os.replace(caminho.with_name(f"{caminho.name}.tmp"), caminho)
    except BaseException as erro:
        presos = []
        for caminho, tinha in reversed(trocados):
            try:
                if tinha:
                    os.replace(_antes(caminho), caminho)
                else:
                    caminho.unlink(missing_ok=True)
            except OSError:
                presos.append(caminho.name)
        _apagar(temporarios)
        if presos:
            raise TrocaIncompleta(
                f"A gravação falhou ({erro}) e não deu para desfazer em: {', '.join(presos)}. O conteúdo de "
                f"antes está em “<nome>{ANTES}” na pasta dos dados.") from erro
        raise
    _apagar([_antes(c) for c, tinha in trocados if tinha])


def recuperar_pendentes(pasta: Path) -> list[str]:
    """Ao abrir: um arquivo que ficou só como ".antes" (o computador desligou no meio de uma
    troca) volta para o lugar. Devolve os nomes recuperados."""
    recuperados = []
    if not pasta.is_dir():
        return recuperados
    # Na pasta e nas de um nível abaixo (os arquivos dos modelos); a das cópias de antes de restaurar
    # ("antes-de-restaurar/<data>/...") fica de fora.
    for antes in sorted([*pasta.glob(f"*{ANTES}"), *pasta.glob(f"*/*{ANTES}")]):
        original = antes.with_name(antes.name[: -len(ANTES)])
        if not original.exists():
            try:
                os.replace(antes, original)
                recuperados.append(original.name)
            except OSError:
                pass
    return recuperados


def _antes(caminho: Path) -> Path:
    return caminho.with_name(f"{caminho.name}{ANTES}")


def _apagar(caminhos) -> None:
    for c in caminhos:
        try:
            c.unlink(missing_ok=True)
        except OSError:
            pass

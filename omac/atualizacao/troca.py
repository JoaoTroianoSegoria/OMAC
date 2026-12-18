"""Baixar, conferir e trocar a pasta do OMAC pela versão nova (1.20.0).

Tudo acontece ao lado da pasta do programa (no mesmo disco, nada roda da pasta temporária):

    OMAC\\              ← a pasta que o atalho abre (fica sempre com o mesmo nome)
    OMAC (nova)\\       ← o .zip baixado e descompactado, conferido antes de tudo
    OMAC (trocando)\\   ← a pasta de antes, durante a troca
    OMAC (anterior)\\   ← a versão de antes, para "Voltar para a versão anterior"

Quem troca é o OMAC.exe da pasta nova (`--trocar`), porque o programa aberto não pode trocar a
própria pasta: ele espera o OMAC antigo fechar, renomeia a pasta para "(trocando)", copia a nova
no lugar e abre o OMAC de novo. Deu errado no meio: apaga o que copiou e põe a de antes de volta.
O OMAC que abre depois termina a arrumação (`arrumar_depois_da_troca`): "(trocando)" vira
"(anterior)" e "(nova)" é apagada. Os dados (configurações, contatos, pacientes) ficam em outra
pasta e não mudam.

1.20.2: o atualizador só apaga uma pasta dessas se ela for dele (`e_do_atualizador`): tem o
marcador `.omac-atualizador` ou só tem coisas do programa (OMAC.exe, _internal, o zip baixado),
que é o caso das pastas criadas pela 1.20.0. Uma pasta com esse nome que a pessoa criou nunca é
apagada: a atualização para antes e pede para ela mover a pasta.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

from .github import AGENTE, Arquivo, ErroDeAtualizacao

PARTE = 256 * 1024
TEMPO_DOWNLOAD = 30  # segundos sem receber nada


def pasta_do_programa() -> Path:
    return Path(sys.executable).resolve().parent


def irma(pasta: Path, sufixo: str) -> Path:
    return pasta.with_name(f"{pasta.name} ({sufixo})")


def pasta_nova(pasta: Path) -> Path:
    return irma(pasta, "nova")


def pasta_anterior(pasta: Path) -> Path:
    return irma(pasta, "anterior")


def pasta_trocando(pasta: Path) -> Path:
    return irma(pasta, "trocando")


MARCADOR = ".omac-atualizador"
# O que o atualizador põe nas pastas dele: o programa (OMAC.exe + _internal), o zip baixado, o
# arquivo da conferência da versão e o marcador; e as pastas "programa" e "OMAC" com isso dentro.
_ARQUIVOS_DELE = re.compile(r"OMAC\.exe|\.omac-atualizador|OMAC-(32|64)bits\.zip(\.part)?|omac-versao-\d+\.json")
_PASTAS_DELE = {"programa", "OMAC"}


def estranhos(pasta: Path, _nivel: int = 0) -> list[str]:
    """O que há na pasta (e nas subpastas "programa"/"OMAC") além do que o atualizador põe.
    O conteúdo decide, não o marcador: uma planilha guardada ao lado do OMAC.exe nunca é apagada."""
    try:
        itens = list(pasta.iterdir())
    except OSError:
        return [pasta.name]
    fora = []
    for item in itens:
        if item.is_dir() and item.name == "_internal":
            continue
        if item.is_dir() and item.name in _PASTAS_DELE and _nivel < 3:
            fora += [f"{item.name}/{n}" for n in estranhos(item, _nivel + 1)]
        elif not (item.is_file() and _ARQUIVOS_DELE.fullmatch(item.name)):
            fora.append(item.name)
    return sorted(fora)


def e_do_atualizador(pasta: Path) -> bool:
    """A pasta só tem o que o atualizador põe nela (vale também para as criadas pela 1.20.0)."""
    return pasta.is_dir() and not estranhos(pasta)


def marcar(pasta: Path) -> None:
    """Só um aviso para quem abrir a pasta (o reconhecimento é pelo conteúdo)."""
    try:
        (pasta / MARCADOR).write_text("Pasta criada pelo atualizador do OMAC.\n", encoding="utf-8")
    except OSError:
        pass


def conferir_pastas_livres(pasta: Path, *, menos: tuple[Path, ...] = ()) -> None:
    """Antes de começar: nenhuma pasta "(nova)", "(trocando)" ou "(anterior)" que não seja do
    atualizador, e nada além do programa na própria pasta do OMAC (o que estiver nela iria junto com
    a versão antiga e seria apagado na atualização seguinte). Se houver, para aqui, sem apagar nada."""
    if pasta.is_dir():
        fora = estranhos(pasta)
        if fora:
            mostrar = ", ".join(f"“{n}”" for n in fora[:3]) + (f" e mais {len(fora) - 3}" if len(fora) > 3 else "")
            raise ErroDeAtualizacao(
                f"A pasta do OMAC tem outros arquivos além do programa: {mostrar}. Para não perder nada, a "
                "atualização parou: tire esses arquivos de lá (os dados do OMAC ficam em outro lugar) e tente de novo.")
    for irma_ in (pasta_nova(pasta), pasta_trocando(pasta), pasta_anterior(pasta)):
        if irma_ in menos or not irma_.exists():
            continue
        if not irma_.is_dir() or not e_do_atualizador(irma_):
            raise ErroDeAtualizacao(
                f"Já existe “{irma_.name}” ao lado da pasta do OMAC e ela não foi criada pelo atualizador. "
                "Para não apagar nada seu, a atualização parou: mova ou renomeie essa pasta e tente de novo.")


def windows_de_64_bits() -> bool:
    arq = (os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ.get("PROCESSOR_ARCHITECTURE") or "").upper()
    return "64" in arq


# --- Download -------------------------------------------------------------------------------


def conferir_permissao(pasta: Path) -> None:
    """A troca cria pastas ao lado da do programa: precisa poder escrever lá."""
    teste = pasta.parent / f".omac-teste-{os.getpid()}"
    try:
        teste.mkdir()
        teste.rmdir()
    except OSError as e:
        raise ErroDeAtualizacao(
            f"O OMAC não tem permissão para mexer em “{pasta.parent}”. Mova a pasta do OMAC para um lugar "
            "seu (por exemplo C:\\OMAC) e tente de novo.") from e


SEM_SOMA = ("O GitHub não informou a conferência (SHA-256) desse arquivo, então o OMAC não instala sozinho. Baixe pelo "
            "navegador ou tente mais tarde.")


def baixar(arquivo: Arquivo, destino: Path, progresso=lambda feito, total: None) -> Path:
    """Baixa para `destino` (via um .part) e confere o tamanho e o SHA-256 informado pelo GitHub.
    Sem o SHA-256, não baixa: o programa seria trocado sem saber se é o publicado (1.21.1)."""
    if not arquivo.sha256:
        raise ErroDeAtualizacao(SEM_SOMA)
    parcial = destino.with_name(destino.name + ".part")
    soma = hashlib.sha256()
    feito = 0
    pedido = Request(arquivo.url, headers={"User-Agent": AGENTE})
    try:
        with urlopen(pedido, timeout=TEMPO_DOWNLOAD) as resposta, open(parcial, "wb") as saida:  # noqa: S310
            while bloco := resposta.read(PARTE):
                saida.write(bloco)
                soma.update(bloco)
                feito += len(bloco)
                progresso(feito, arquivo.tamanho)
    except (URLError, OSError) as e:
        parcial.unlink(missing_ok=True)
        raise ErroDeAtualizacao("O download parou no meio. Confira a internet e tente de novo.") from e
    if (arquivo.tamanho and feito != arquivo.tamanho) or soma.hexdigest() != arquivo.sha256.lower():
        parcial.unlink(missing_ok=True)
        raise ErroDeAtualizacao("O arquivo baixado veio diferente do publicado. Nada foi trocado; tente de novo.")
    os.replace(parcial, destino)
    return destino


def descompactar(zip_baixado: Path, nova: Path) -> Path:
    """Descompacta em `nova` e devolve a pasta do programa dentro dela (a que tem o OMAC.exe)."""
    if nova.exists():
        shutil.rmtree(nova)
    nova.mkdir(parents=True)
    try:
        with zipfile.ZipFile(zip_baixado) as z:
            if z.testzip() is not None:
                raise ErroDeAtualizacao("O arquivo baixado está com defeito. Nada foi trocado; tente de novo.")
            for nome in z.namelist():  # nada de caminho que saia da pasta
                alvo = (nova / nome).resolve()
                if not alvo.is_relative_to(nova.resolve()):
                    raise ErroDeAtualizacao("O arquivo baixado tem um caminho estranho. Nada foi trocado.")
            z.extractall(nova)
    except zipfile.BadZipFile as e:
        raise ErroDeAtualizacao("O arquivo baixado está com defeito. Nada foi trocado; tente de novo.") from e
    programa = next((p.parent for p in sorted(nova.rglob("OMAC.exe"))), None)
    if programa is None or not (programa / "_internal").is_dir():
        raise ErroDeAtualizacao("O arquivo baixado não tem o OMAC.exe. Nada foi trocado.")
    return programa


def conferir_que_abre(programa: Path, versao: str | None, pasta_temp: Path) -> None:
    """Roda o OMAC.exe novo só para dizer a versão: se o antivírus bloquear, para aqui, antes de
    mexer em qualquer coisa. `versao` None: aceita qualquer uma (voltar para a anterior)."""
    saida = pasta_temp / f"omac-versao-{os.getpid()}.json"
    saida.unlink(missing_ok=True)
    try:
        subprocess.run([str(programa / "OMAC.exe"), "--versao", str(saida)], cwd=str(programa),  # noqa: S603
                       env=ambiente_independente(), timeout=90, check=False)
        lido = json.loads(saida.read_text(encoding="utf-8"))
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        raise ErroDeAtualizacao(
            "O OMAC novo não conseguiu abrir (o antivírus pode ter bloqueado). Nada foi trocado.") from e
    finally:
        saida.unlink(missing_ok=True)
    if not lido.get("versao") or (versao is not None and lido.get("versao") != versao):
        raise ErroDeAtualizacao(f"O arquivo baixado é da versão {lido.get('versao')}, não da {versao}. Nada foi trocado.")


# --- Troca (roda no OMAC.exe da pasta nova, com o antigo já fechado) ---------------------


def _tentar(acao, vezes: int = 40, espera: float = 0.5):
    """O Windows (ou o antivírus) segura os arquivos por alguns instantes depois de um programa fechar."""
    for i in range(vezes):
        try:
            return acao()
        except OSError:
            if i == vezes - 1:
                raise
            time.sleep(espera)
    return None


def trocar(origem: Path, pasta: Path) -> None:
    """Põe a cópia de `origem` no lugar de `pasta`. A de antes fica em "(trocando)"."""
    trocando = pasta_trocando(pasta)
    if trocando.exists():  # sobrou de uma troca que não terminou de arrumar
        if not e_do_atualizador(trocando):
            raise OSError(f"“{trocando.name}” não foi criada pelo atualizador; nada foi trocado.")
        _tentar(lambda: shutil.rmtree(trocando))
    _tentar(lambda: os.rename(pasta, trocando))
    marcar(trocando)
    try:
        shutil.copytree(origem, pasta)
    except BaseException:
        shutil.rmtree(pasta, ignore_errors=True)
        _tentar(lambda: os.rename(trocando, pasta))
        raise


def arrumar_depois_da_troca(pasta: Path) -> bool:
    """No OMAC que abriu depois da troca: "(trocando)" vira "(anterior)" e "(nova)" é apagada.
    Devolve False se não havia nada para arrumar."""
    trocando = pasta_trocando(pasta)
    if not trocando.is_dir() or not e_do_atualizador(trocando):
        return False
    anterior = pasta_anterior(pasta)
    if anterior.exists():
        if not e_do_atualizador(anterior):
            return False  # nunca apaga o que não é dele; "(trocando)" fica como está
        _tentar(lambda: shutil.rmtree(anterior))
    _tentar(lambda: os.rename(trocando, anterior))
    nova = pasta_nova(pasta)
    if nova.exists() and e_do_atualizador(nova):
        _tentar(lambda: shutil.rmtree(nova), vezes=20)
    return True


def esperar_fechar(pid: int, segundos: float = 60) -> None:
    """Espera o OMAC antigo fechar (no Windows; em outro sistema, só espera um pouco)."""
    if sys.platform != "win32":
        time.sleep(0.5)
        return
    import ctypes

    sincronizar = 0x00100000
    k = ctypes.windll.kernel32
    processo = k.OpenProcess(sincronizar, False, int(pid))
    if not processo:
        return  # já fechou
    try:
        k.WaitForSingleObject(processo, int(segundos * 1000))
    finally:
        k.CloseHandle(processo)


def ambiente_independente() -> dict:
    """O OMAC aberto por outro OMAC é um programa independente, não um pedaço dele: o PyInstaller
    pede PYINSTALLER_RESET_ENVIRONMENT e sem as variáveis internas dele (_PYI_*, _MEI*)."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI", "_MEI"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def abrir_programa(pasta: Path, *args: str) -> None:
    exe = pasta / "OMAC.exe"
    subprocess.Popen([str(exe), *args], cwd=str(pasta), close_fds=True, env=ambiente_independente())  # noqa: S603


def executar_troca(pasta: Path, pid: int, origem: Path, resultado: Path) -> int:
    """O `OMAC.exe --trocar`: espera, troca e abre o OMAC de novo. Sempre deixa um resultado
    para o OMAC mostrar ao abrir."""
    registro = _ler_json(resultado)
    esperar_fechar(pid)
    try:
        trocar(origem, pasta)
    except Exception as e:  # noqa: BLE001
        _gravar_json(resultado, {**registro, "ok": False, "erro": f"{e.__class__.__name__}: {e}"})
        if (pasta / "OMAC.exe").exists():
            abrir_programa(pasta)
        return 1
    _gravar_json(resultado, {**registro, "ok": True})
    abrir_programa(pasta)
    return 0


def _ler_json(caminho: Path) -> dict:
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _gravar_json(caminho: Path, dados: dict) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")

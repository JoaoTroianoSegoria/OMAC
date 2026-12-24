"""Serviço único de notas: lê a pasta (com o cache-notas.json) e guarda a última leitura.

A tela de Notas fiscais pede uma leitura nova; os outros módulos (envio, atendimentos,
resumo, Início) aproveitam a última, se for da mesma pasta.
"""

from __future__ import annotations

import os
import threading
import traceback
from datetime import datetime
from pathlib import Path
from typing import Callable

from .. import config
from .leitor import PADRAO, Regras, ler_nome_arquivo
from .pasta import PASTA_CANCELADAS, Cache, Varredura, varrer


class SemPasta(ValueError):
    """A pasta das notas não foi escolhida ou não existe mais."""


class ServicoNotas:
    def __init__(self, pasta: Callable[[], str], progresso: Callable[[int, int], None] | None = None,
                 regras: Callable[[], Regras] = lambda: PADRAO):
        self._pasta = pasta
        self._progresso = progresso
        self._regras = regras
        self._trava = threading.Lock()
        self._ultima: Varredura | None = None
        self._pasta_lida = ""
        self._regras_lidas = ""
        self._impressao: tuple = ()
        self.lida_em: datetime | None = None
        self.novas: list = []  # notas que apareceram desde a última leitura que a tela mostrou
        self._vistas: set = set()

    def pasta(self) -> Path:
        pasta = self._pasta()
        if not pasta:
            raise SemPasta("Escolha a pasta das notas primeiro.")
        try:
            existe = Path(pasta).is_dir()
        except OSError as e:  # rede ou permissão: para quem usa as notas, é como não ter a pasta (1.21.1)
            raise SemPasta(f"Não consegui abrir a pasta “{pasta}” ({e.strerror or e}).") from e
        if not existe:
            raise SemPasta(f"Não encontrei a pasta “{pasta}”. Ela foi movida ou renomeada?")
        return Path(pasta)

    def ler(self, avisar: bool = True) -> Varredura:
        """Lê a pasta de novo (as notas já lidas vêm do cache). `avisar=False`: sem a barra de
        progresso na tela (a leitura em segundo plano ao abrir o app)."""
        pasta = self.pasta()
        regras = self._regras()
        with self._trava:
            antes = self._ultima if self._pasta_lida == str(pasta) else None
            # Antes de ler: um PDF que chegue durante a leitura muda a impressão e é lido na próxima.
            impressao = _impressao(pasta)
            self._ultima = varrer(pasta, Cache(config.caminho_cache(), regras), self._progresso if avisar else None,
                                  regras=regras)
            self._pasta_lida = str(pasta)
            self._regras_lidas = regras.assinatura()
            # As canceladas que a leitura levou para a subpasta não são mudança de quem usa. Só elas
            # saem da conta: outro PDF trocado durante a leitura continua contando (1.21.0).
            movidas = set(self._ultima.canceladas_movidas)
            self._impressao = tuple(i for i in impressao if i[0] not in movidas)
            self.lida_em = datetime.now()
            self.novas = [n for n in self._ultima.notas if n.numero not in self._vistas] if antes else []
            if avisar or not antes:  # a releitura silenciosa não "gasta" o aviso de nota nova (1.21.0)
                # Um PDF que não abriu desta vez não volta como "novo" na próxima.
                antigas = self._vistas if antes and self._ultima.sem_acesso else set()
                self._vistas = {n.numero for n in self._ultima.notas} | antigas
        return self._ultima

    def mudou(self) -> bool:
        """A pasta já lida ganhou, perdeu ou mudou algum PDF? Só olha nome, tamanho e data
        dos arquivos (milésimos de segundo): não abre nenhum. Sem leitura feita, nada a conferir."""
        if self._ultima is None:
            return False
        if self._ultima.sem_acesso:  # ficou faltando algum PDF: tenta de novo (1.21.0)
            return True
        try:
            pasta = self.pasta()
        except SemPasta:
            return False
        if str(pasta) != self._pasta_lida or self._regras().assinatura() != self._regras_lidas:
            return True
        return _impressao(pasta) != self._impressao

    def fresca(self) -> Varredura:
        """Como `atual`, mas relê se algum PDF mudou desde a última leitura (sem a barra de
        progresso). Para mandar ou marcar uma nota: nunca vale o que a pasta já não tem (1.21.0)."""
        return self.ler(avisar=False) if self.mudou() else self.atual()

    def vale(self, leitura: Varredura) -> bool:
        """`leitura` ainda é a última, e a pasta continua igual a ela?"""
        return leitura is self._ultima and not self.mudou()

    def ultima(self) -> Varredura | None:
        """A última leitura feita, de qualquer pasta, sem ler nada."""
        return self._ultima

    def preso(self) -> str:
        """O PDF que não abriu na última leitura; "" se não houver ou se a pasta inteira sumiu."""
        try:
            pasta_caminho = self.pasta()
            pasta = str(pasta_caminho)
            # A pasta pode ter saído do ar depois da leitura, mesmo que is_dir() ainda retorne True.
            with os.scandir(pasta_caminho):
                pass
        except (SemPasta, OSError):
            return ""
        if self._ultima is None or self._pasta_lida != pasta:
            return ""
        return self._ultima.sem_acesso[0] if self._ultima.sem_acesso else ""

    def atual(self) -> Varredura:
        """A última leitura da pasta escolhida, ou uma nova."""
        pasta = str(self.pasta())
        if self._ultima is not None and self._pasta_lida == pasta and self._regras_lidas == self._regras().assinatura():
            return self._ultima
        return self.ler()

    def ja_lida(self) -> Varredura | None:
        """Só a leitura já feita da pasta atual, sem ler nada (para exportar o que está na tela)."""
        if self._ultima is None or self._pasta_lida != self._pasta():
            return None
        return self._ultima if self._regras_lidas == self._regras().assinatura() else None

    def ou_nada(self) -> Varredura | None:
        """Para quem continua funcionando sem notas: None se a pasta não puder ser lida."""
        try:
            return self.atual()
        except SemPasta:
            return None
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            return None

    def completa(self) -> Varredura | None:
        """Como `ou_nada`, mas None se algum PDF não abriu (tenta de novo antes). Para o que tira
        conclusões das notas (o CPF de alguém, a nota de um atendimento, o próximo número): o PDF
        que falta pode ser justamente o que muda a resposta (1.21.0)."""
        v = self.ou_nada()
        if v is None or not v.sem_acesso:
            return v
        try:
            v = self.ler(avisar=False)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            return None
        return None if v.sem_acesso else v

    def proximo_numero(self) -> int | None:
        """O maior número de nota da pasta + 1 (as canceladas da subpasta contam, pelo nome do
        arquivo). Pasta vazia, sem pasta ou com PDF que não abre: None, porque não dá para saber."""
        v = self.completa()
        if v is None:
            return None
        numeros = [n.numero for n in v.notas]
        try:
            canceladas = self.pasta() / PASTA_CANCELADAS
            if canceladas.is_dir():
                regras = self._regras()
                numeros += [lido[0] for p in canceladas.iterdir()
                            if p.suffix.lower() == ".pdf" and (lido := ler_nome_arquivo(p.name, regras))]
        except (OSError, SemPasta):
            pass
        return max(numeros) + 1 if numeros else None

    def do_mes(self, ano: int, mes: int) -> list | None:
        v = self.ou_nada()
        return None if v is None else v.do_mes(ano, mes)

    def todas(self) -> list | None:
        v = self.ou_nada()
        return None if v is None else v.notas


def _impressao(pasta: Path) -> tuple:
    """Os PDFs da pasta (sem as subpastas, como a leitura): nome, tamanho e data de cada um."""
    itens = []
    try:
        with os.scandir(pasta) as entradas:
            for e in entradas:
                if e.name.lower().endswith(".pdf") and e.is_file():
                    st = e.stat()
                    itens.append((e.name, st.st_size, st.st_mtime_ns))
    except OSError:
        return ()
    return tuple(sorted(itens))

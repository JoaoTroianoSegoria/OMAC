"""Varredura da pasta de notas do ano (ex.: "NFS-e 2026").

- Lê só os PDFs que estão direto na pasta (não entra em subpastas).
- Guarda o resultado num cache, então cada nota só é lida uma vez.
- Nota cancelada vai para a subpasta "Canceladas" e fica fora do relatório.
"""

from __future__ import annotations

import json
import shutil
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .leitor import PADRAO, VERSAO_LEITOR, Nota, NotaIlegivel, NotaSemAcesso, Regras, ler_nota

PASTA_CANCELADAS = "Canceladas"


@dataclass
class Varredura:
    notas: list[Nota] = field(default_factory=list)
    # Avisos que não são de uma nota específica: PDF ilegível, número repetido…
    avisos: list[dict] = field(default_factory=list)
    canceladas_movidas: list[str] = field(default_factory=list)
    # PDFs que não abriram desta vez: a leitura está incompleta e vale só até a próxima (1.21.0).
    sem_acesso: list[str] = field(default_factory=list)

    def do_mes(self, ano: int, mes: int) -> list[Nota]:
        """Notas cuja competência cai no mês/ano pedido, em ordem de número."""
        return sorted(
            (n for n in self.notas if n.competencia.year == ano and n.competencia.month == mes),
            key=lambda n: n.numero,
        )

    def competencias(self) -> list[tuple[int, int, int]]:
        """(ano, mês, quantidade de notas) de cada competência encontrada."""
        qtd = Counter((n.competencia.year, n.competencia.month) for n in self.notas)
        return [(ano, mes, q) for (ano, mes), q in sorted(qtd.items())]


class Cache:
    """Resultado da leitura de cada PDF, por nome + tamanho + data de modificação."""

    def __init__(self, caminho: Path | None, regras: Regras = PADRAO):
        self.caminho = caminho
        self.regras = regras.assinatura()
        self.itens: dict[str, dict] = {}
        self._alterado = False
        if caminho and caminho.exists():
            try:
                dados = json.loads(caminho.read_text(encoding="utf-8"))
                # Outra versão do leitor, ou outro formato/serviço nas Configurações: lê tudo de novo.
                if dados.get("versao") == VERSAO_LEITOR and dados.get("regras", PADRAO.assinatura()) == self.regras:
                    self.itens = dados.get("itens", {})
            except (OSError, ValueError):
                pass  # cache corrompido: começa do zero

    @staticmethod
    def _chave(arquivo: Path) -> str:
        return str(arquivo.resolve())

    @staticmethod
    def _assinatura(arquivo: Path) -> list:
        st = arquivo.stat()
        return [st.st_size, st.st_mtime_ns]  # 1.21.0: com nanossegundos (troca no mesmo segundo)

    def obter(self, arquivo: Path) -> Nota | None:
        item = self.itens.get(self._chave(arquivo))
        if item and item.get("assinatura") == self._assinatura(arquivo):
            return Nota.de_dict(item["nota"])
        return None

    def guardar(self, arquivo: Path, nota: Nota, assinatura: list) -> None:
        """`assinatura`: a do arquivo antes de ler. Ver `_ler_firme`."""
        self.itens[self._chave(arquivo)] = {
            "assinatura": assinatura,
            "nota": nota.para_dict(),
        }
        self._alterado = True

    def limpar_ausentes(self, presentes: set[str]) -> None:
        for chave in list(self.itens):
            if chave not in presentes:
                del self.itens[chave]
                self._alterado = True

    def salvar(self) -> None:
        if not (self.caminho and self._alterado):
            return
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.caminho.with_suffix(".tmp")
        tmp.write_text(json.dumps({"versao": VERSAO_LEITOR, "regras": self.regras, "itens": self.itens}),
                       encoding="utf-8")
        tmp.replace(self.caminho)
        self._alterado = False


def varrer(
    pasta: Path,
    cache: Cache | None = None,
    progresso: Callable[[int, int], None] | None = None,
    mover_canceladas: bool = True,
    regras: Regras = PADRAO,
) -> Varredura:
    pasta = Path(pasta)
    if not pasta.is_dir():
        raise FileNotFoundError(f"A pasta não existe: {pasta}")
    cache = cache or Cache(None, regras)

    arquivos = sorted(p for p in pasta.iterdir() if p.suffix.lower() == ".pdf" and not p.is_dir())
    total = len(arquivos)
    resultado = Varredura()
    presentes: set[str] = set()
    ultimo_aviso = 0.0

    for i, arquivo in enumerate(arquivos, 1):
        nota = None
        try:
            nota = _ler_firme(arquivo, cache, regras)
        except (OSError, NotaSemAcesso) as e:
            detalhe = getattr(e, "strerror", None) or e
            resultado.sem_acesso.append(arquivo.name)
            resultado.avisos.append({"arquivo": arquivo.name, "mensagem": f"Não consegui ler o arquivo ({detalhe})."})
        except NotaIlegivel as e:
            resultado.avisos.append({"arquivo": arquivo.name, "mensagem": f"Nota ignorada: {e}."})

        if nota and nota.cancelada:
            if mover_canceladas:
                _mover_cancelada(arquivo, pasta, resultado)
        elif nota:
            presentes.add(Cache._chave(arquivo))
            resultado.notas.append(nota)

        agora = time.monotonic()
        if progresso and (agora - ultimo_aviso > 0.1 or i == total):
            progresso(i, total)
            ultimo_aviso = agora

    cache.limpar_ausentes(presentes)
    cache.salvar()

    repetidos = [num for num, qtd in Counter(n.numero for n in resultado.notas).items() if qtd > 1]
    for num in sorted(repetidos):
        nomes = ", ".join(n.arquivo for n in resultado.notas if n.numero == num)
        resultado.avisos.append(
            {"arquivo": None, "mensagem": f"A nota nº {num} aparece em mais de um arquivo: {nomes}."}
        )
    return resultado


def _ler_firme(arquivo: Path, cache: Cache, regras: Regras) -> Nota:
    """A nota do PDF, do cache ou lida agora. Só vale se o arquivo é o mesmo antes e depois de ler:
    trocado no meio, lê de novo; sem conseguir conferir, dá erro em vez de uma nota duvidosa (1.21.0)."""
    nota = cache.obter(arquivo)
    if nota is not None:
        return nota
    for _ in range(3):
        assinatura = cache._assinatura(arquivo)
        nota = ler_nota(arquivo, regras)
        if cache._assinatura(arquivo) == assinatura:
            if not nota.cancelada:
                cache.guardar(arquivo, nota, assinatura)
            return nota
    raise NotaSemAcesso("ele está sendo alterado agora")


def _mover_cancelada(arquivo: Path, pasta: Path, resultado: Varredura) -> None:
    destino_pasta = pasta / PASTA_CANCELADAS
    destino = destino_pasta / arquivo.name
    if destino.exists():
        resultado.avisos.append(
            {
                "arquivo": arquivo.name,
                "mensagem": f"Nota cancelada, mas já existe um arquivo com esse nome em “{PASTA_CANCELADAS}”. "
                "Ficou fora do relatório e não foi movida.",
            }
        )
        return
    try:
        destino_pasta.mkdir(exist_ok=True)
        shutil.move(str(arquivo), str(destino))
        resultado.canceladas_movidas.append(arquivo.name)
    except OSError as e:
        resultado.avisos.append(
            {
                "arquivo": arquivo.name,
                "mensagem": "Nota cancelada; ficou fora do relatório, mas não consegui movê-la "
                f"(o PDF está aberto em outro programa?). Detalhe: {e.strerror or e}",
            }
        )

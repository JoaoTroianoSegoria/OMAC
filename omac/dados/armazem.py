"""O armazém: o único lugar que lê e grava os arquivos de dados dos módulos.

- Cada arquivo fica em memória e só é lido de novo se mudar no disco (data e tamanho),
  por exemplo depois de restaurar um backup.
- Ao ler, o arquivo passa pelas migrações (migracoes.atualizar) e ganha os campos padrão,
  inclusive em cada item das listas (esquema.ITENS).
- `editar` grava só se algo mudou, sempre de forma atômica (arquivo.salvar_json).
- `editar_juntos` (1.20.2) é para uma operação que mexe em vários arquivos (cadastrar com
  tratamento, juntar, apagar): grava um por um e, se algum falhar, devolve os que já tinham sido
  gravados ao que eram antes. Assim um erro de disco nunca deixa, por exemplo, um tratamento sem o
  contato. O que sobra de risco é o computador desligar exatamente entre duas gravações.
- Uma trava só para todos os arquivos: duas telas nunca gravam ao mesmo tempo (`trava()` deixa
  quem troca os arquivos por fora, como restaurar um backup, segurar a mesma trava).
"""

from __future__ import annotations

import copy
import json
import threading
from contextlib import contextmanager
from pathlib import Path

from . import esquema, migracoes
from .arquivo import DadosIlegiveis, ler_json, repor_bytes, salvar_json


class Armazem:
    def __init__(self, pasta: Path):
        self.pasta = Path(pasta)
        self._trava = threading.RLock()
        self._memoria: dict[str, tuple[tuple, dict]] = {}
        # Se a migração falhar, nada é gravado até o problema ser resolvido.
        self.bloqueio = ""

    def caminho(self, nome: str) -> Path:
        return self.pasta / nome

    def _marca(self, caminho: Path) -> tuple:
        try:
            st = caminho.stat()
        except FileNotFoundError:
            return ()
        return (st.st_mtime_ns, st.st_size)

    def _carregar(self, nome: str) -> dict:
        info = esquema.ARQUIVOS[nome]
        caminho = self.caminho(nome)
        marca = self._marca(caminho)
        guardado = self._memoria.get(nome)
        if guardado and guardado[0] == marca:
            return guardado[1]
        lidos = ler_json(caminho, info["conteudo"])
        dados = copy.deepcopy(info["padrao"])
        if lidos is not None:
            dados.update(migracoes.atualizar(nome, lidos))
        for lista in esquema.ITENS.get(nome, {}):
            dados[lista] = [esquema.completar_item(nome, item, lista) for item in dados[lista]]
        dados["versao"] = info["versao"]
        self._memoria[nome] = (marca, dados)
        return dados

    def ler(self, nome: str) -> dict:
        """Uma cópia: quem lê pode mexer à vontade sem mudar o que está guardado."""
        with self._trava:
            return copy.deepcopy(self._carregar(nome))

    @contextmanager
    def editar(self, nome: str):
        with self._trava:
            if self.bloqueio:
                raise DadosIlegiveis(self.bloqueio)
            dados = copy.deepcopy(self._carregar(nome))
            antes = json.dumps(dados, sort_keys=True)
            yield dados
            if json.dumps(dados, sort_keys=True) != antes:
                caminho = self.caminho(nome)
                salvar_json(caminho, dados)
                self._memoria[nome] = (self._marca(caminho), copy.deepcopy(dados))

    @contextmanager
    def editar_juntos(self, *nomes: str):
        """Como `editar`, para vários arquivos de uma vez: grava todos ou nenhum."""
        with self._trava:
            if self.bloqueio:
                raise DadosIlegiveis(self.bloqueio)
            dados = [copy.deepcopy(self._carregar(n)) for n in nomes]
            antes = [json.dumps(d, sort_keys=True) for d in dados]
            yield tuple(dados)
            mudados = [(n, d) for n, d, a in zip(nomes, dados, antes) if json.dumps(d, sort_keys=True) != a]
            originais = {n: self._bytes(n) for n, _ in mudados}
            gravados = []
            try:
                for nome, d in mudados:
                    salvar_json(self.caminho(nome), d)
                    gravados.append(nome)
            except BaseException:
                for nome in reversed(gravados):
                    try:
                        repor_bytes(self.caminho(nome), originais[nome])
                    except OSError:
                        pass  # o erro original é o que importa; esse arquivo fica como foi gravado
                for nome, _ in mudados:
                    self._memoria.pop(nome, None)
                raise
            for nome, d in mudados:
                self._memoria[nome] = (self._marca(self.caminho(nome)), copy.deepcopy(d))

    def _bytes(self, nome: str) -> bytes | None:
        try:
            return self.caminho(nome).read_bytes()
        except FileNotFoundError:
            return None

    def trava(self):
        """A trava das gravações, para quem troca os arquivos por fora (restaurar um backup)."""
        return self._trava

    def esquecer(self) -> None:
        """Depois de trocar os arquivos por fora (restaurar backup), lê tudo de novo."""
        with self._trava:
            self._memoria.clear()

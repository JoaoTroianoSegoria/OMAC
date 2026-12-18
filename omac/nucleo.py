"""Base da API que a interface chama: o que todos os módulos compartilham."""

from __future__ import annotations

import threading
import traceback
from contextlib import contextmanager
from datetime import date
from functools import wraps
from pathlib import Path

from . import APP_NOME, APP_NOME_COMPLETO, __version__, config, sistema
from .dados import Armazem, DadosIlegiveis, migracoes
from .dados.arquivo import recuperar_pendentes
from .notas.leitor import Regras
from .notas.servico import ServicoNotas

CHAVES_DE_PASTA = {"pasta_notas", "pasta_extratos"}


def seguro(func):
    """Erros viram {"erro": "..."} para a interface mostrar uma mensagem amigável."""

    @wraps(func)
    def envolvida(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception as e:  # noqa: BLE001 — a interface nunca deve ficar travada
            traceback.print_exc()
            return {"erro": str(e) or e.__class__.__name__}

    return envolvida


def caminho_unico(escolha) -> str:
    """Os diálogos do pywebview devolvem ora uma tupla, ora uma string."""
    return escolha[0] if isinstance(escolha, (list, tuple)) else escolha


class ApiBase:
    """Configurações, diálogos e abertura de arquivos.

    Cada módulo é uma classe que herda daqui. Métodos públicos ficam disponíveis
    no JS como window.pywebview.api.<nome>; os de módulo levam o nome do módulo
    como prefixo (ex.: extrato_do_mes).
    """

    def __init__(self):
        self._janela = None
        pasta = config.pasta_dados()
        # Antes de ler qualquer coisa: um arquivo que ficou no meio de uma troca (o computador
        # desligou) volta para o lugar, e os dados de uma versão antiga passam para o formato atual.
        erro = recuperar_pendentes(pasta) or migracoes.preparar(pasta)
        self._armazem = Armazem(pasta)
        self._armazem.bloqueio = erro
        self._cfg = config.carregar()
        self._trava = threading.Lock()
        self._servico_notas = ServicoNotas(lambda: self._cfg["pasta_notas"], self._progresso, self._regras_notas)

    def _hoje(self) -> date:
        """O dia de hoje (os testes trocam por um dia fixo)."""
        return date.today()

    def _regras_notas(self) -> Regras:
        """Como ler as notas, das Configurações (formato do nome do arquivo e serviço esperado)."""
        return Regras(self._cfg["formato_arquivo"], self._cfg["servico_esperado"], self._cfg["servico_dependente"])

    @seguro
    def estado(self):
        return {
            "versao": __version__,
            "nome": APP_NOME,
            "nome_completo": APP_NOME_COMPLETO,
            "config": self._cfg,
            "erro_dados": self._armazem.bloqueio,
        }

    @contextmanager
    def _gravando(self):
        """Para gravar fora do armazém (configuração, regras): a mesma trava e o mesmo "só leitura"."""
        with self._armazem.trava():
            if self._armazem.bloqueio:
                raise DadosIlegiveis(self._armazem.bloqueio)
            yield

    def _mudar_cfg(self, mudar) -> dict:
        """Grava mudanças na configuração (um dict, ou uma função da configuração atual que devolve
        o dict). Sob a trava das gravações: uma restauração no meio nunca é desfeita por uma tela
        que gravou a configuração antiga."""
        with self._gravando():
            novas = mudar(self._cfg) if callable(mudar) else mudar
            self._cfg = config.salvar(config.juntar(self._cfg, novas or {}))
            return self._cfg

    @seguro
    def salvar_config(self, novas: dict):
        return self._mudar_cfg(novas or {})

    @seguro
    def escolher_pasta(self, chave: str = "pasta_notas"):
        import webview

        if chave not in CHAVES_DE_PASTA:
            return {"erro": f"Pasta desconhecida: {chave}"}
        inicial = self._cfg[chave] or str(Path.home())
        escolha = self._janela.create_file_dialog(webview.FileDialog.FOLDER, directory=inicial)
        if not escolha:
            return {"cancelado": True}
        pasta = caminho_unico(escolha)
        self._mudar_cfg({chave: pasta})
        return {"pasta": pasta, "config": self._cfg}

    @seguro
    def inicio_automatico(self):
        return {
            "disponivel": sistema.inicio_automatico_disponivel(),
            "ligado": bool(sistema.inicio_automatico_ligado()),
        }

    @seguro
    def definir_inicio_automatico(self, ligar: bool):
        if not sistema.inicio_automatico_disponivel():
            return {"erro": "Abrir com o Windows só funciona no .exe, dentro do Windows."}
        sistema.definir_inicio_automatico(bool(ligar))
        return self.inicio_automatico()

    @seguro
    def abrir_pasta(self, chave: str = "pasta_notas"):
        if chave in CHAVES_DE_PASTA and self._cfg[chave]:
            sistema.abrir(self._cfg[chave])
        return {}

    @seguro
    def abrir_pasta_dados(self):
        pasta = config.pasta_dados()
        pasta.mkdir(parents=True, exist_ok=True)
        sistema.abrir(str(pasta))
        return {}

    @seguro
    def abrir(self, caminho: str):
        sistema.abrir(caminho)
        return {}

    @seguro
    def mostrar_na_pasta(self, caminho: str):
        sistema.mostrar_na_pasta(caminho)
        return {}

    def _dialogo_salvar(self, nome: str, extensao: str, descricao: str, inicial: str = "") -> Path | None:
        import webview

        escolha = self._janela.create_file_dialog(
            webview.FileDialog.SAVE,
            directory=inicial or self._cfg["pasta_saida"] or str(Path.home()),
            save_filename=nome,
            file_types=(f"{descricao} (*.{extensao})",),
        )
        if not escolha:
            return None
        destino = Path(caminho_unico(escolha))
        if destino.suffix.lower() != f".{extensao}":
            destino = destino.with_name(f"{destino.name}.{extensao}")
        return destino

    def _progresso(self, feitos: int, total: int) -> None:
        if self._janela is not None:
            self._janela.evaluate_js(f"window.omacProgresso && window.omacProgresso({feitos}, {total})")

"""Parte da API das atualizações (1.20.0: modo usuário e modo desenvolvedor, troca dentro do OMAC).

- Usuário: só a versão estável mais nova. "Mais tarde" volta a perguntar no dia seguinte;
  "Não mostrar de novo" vale até sair uma estável mais nova que a ignorada.
- Desenvolvedor: também as versões de teste (uma por PR aberto), procuradas de tempos em tempos.
- Atualizar: backup dos dados, download conferido, teste do .exe novo, e a troca da pasta
  (troca.py). O link para baixar pelo navegador continua como plano B.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import date, datetime
from pathlib import Path

from .. import __version__, config, sistema
from ..backup import backup as bk
from ..nucleo import ApiBase, seguro
from . import github as gh
from . import troca

ARQUIVO_RESULTADO = "atualizacao-resultado.json"
PASTA_BACKUP_ANTES = "OMAC - backup antes de atualizar"
MAX_VISTAS = 30


def info_do_build() -> dict:
    """De onde veio este .exe (o CI grava omac/_build.json): canal, PR e commit."""
    try:
        dados = json.loads(sistema.recurso("omac/_build.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"canal": "local", "pr": None, "commit": "", "titulo": ""}
    return {"canal": dados.get("canal") or "local", "pr": dados.get("pr"), "commit": str(dados.get("commit") or ""),
            "titulo": str(dados.get("titulo") or "")}


class AtualizacaoApi(ApiBase):
    # Estado desta abertura do OMAC (criado no primeiro uso; cada Api tem o seu).
    @property
    def _versoes_vistas(self) -> dict[str, gh.VersaoNova]:
        return self.__dict__.setdefault("_vistas_no_github", {})

    @property
    def _preparo(self) -> dict:
        return self.__dict__.setdefault("_estado_do_preparo", {})

    @property
    def _trava_preparo(self) -> threading.Lock:
        return self.__dict__.setdefault("_trava_do_preparo", threading.Lock())

    @seguro
    def atualizacao_info(self):
        """Para Configurações → Sistema → Atualizações."""
        pasta = troca.pasta_do_programa()
        anterior = troca.pasta_anterior(pasta)
        return {
            "versao": __version__,
            "build": info_do_build(),
            "modo": self._cfg["atualizacao_modo"],
            "bits": gh.bits_do_programa(),
            "pode_64": troca.windows_de_64_bits(),
            "anterior": sistema.rodando_como_exe() and (anterior / "OMAC.exe").is_file()
            and troca.e_do_atualizador(anterior),
            "disponivel": sistema.rodando_como_exe(),
        }

    # --- Procurar ------------------------------------------------------------------------

    @seguro
    def atualizacao_procurar(self, pedido_na_tela: bool = False, de_fundo: bool = False):
        """Ao abrir, respeita a configuração; de fundo (modo desenvolvedor, a cada 5 min) só avisa
        do que ainda não avisou. Um erro de internet só aparece quando a pessoa pediu."""
        if not sistema.rodando_como_exe():
            return {"indisponivel": True}
        automatico = not pedido_na_tela
        if automatico and not de_fundo and (not self._cfg["atualizacao_automatica"]
                                            or self._cfg["atualizacao_adiada_em"] == date.today().isoformat()):
            return {}
        dev = self._cfg["atualizacao_modo"] == "dev"
        try:
            # Usuário numa versão de teste: a lista inteira diz se o PR dela ainda está aberto.
            if dev:
                versoes = gh.todas()
            elif info_do_build()["canal"] == "teste":
                versoes = [v for v in gh.todas() if v.canal == "teste" or gh.bits_do_programa() in v.arquivos]
            else:
                versoes = [v for v in [gh.procurar()] if v]
        except gh.ErroDeAtualizacao as e:
            return {"erro": str(e)} if pedido_na_tela else {}
        situacao = self._situacoes(versoes)
        if not dev:
            versoes = [v for v in versoes if v.canal == "estavel"]
        versoes = [v for v in versoes if gh.pode_trocar_sozinho(v) or v.canal == "estavel"]
        for v in versoes:
            self._versoes_vistas[v.tag] = v
        ignorada = gh.numero_da_versao(self._cfg["atualizacao_ignorada"]) or ()
        novas = [v for v in versoes if situacao[v.tag] == "nova"
                 and (dev or (gh.numero_da_versao(v.numero) or ()) > ignorada)]
        if automatico:
            if de_fundo:
                vistas = self._cfg["atualizacao_vistas"]
                novas = [v for v in novas if f"{v.tag}@{v.commit}" not in vistas]
            if not novas:
                return {}
        # Pedindo na tela, aparece até a estável marcada como "Não mostrar de novo". No modo
        # desenvolvedor vão todas, com a situação: a tela separa as novas de "Ver outras versões".
        mostrar = versoes if dev else [v for v in versoes if situacao[v.tag] == "nova"]
        if not mostrar:
            return {}
        return {
            "modo": "dev" if dev else "usuario",
            "versoes": [{**v.para_tela(), "situacao": situacao[v.tag]} for v in mostrar],
            "novas": [v.tag for v in novas],
            "atual": {"versao": __version__, **info_do_build()},
            "bits": gh.bits_do_programa(),
            "pode_64": troca.windows_de_64_bits(),
            # Compatível com a tela de antes da 1.20.0.
            "versao": (novas or mostrar)[0].numero,
            "novidades": (novas or mostrar)[0].novidades,
        }

    def _situacoes(self, versoes: list[gh.VersaoNova]) -> dict[str, str]:
        """Cada versão diante da que está aberta: "nova", "instalada" ou "anterior"."""
        build = info_do_build()
        atual = gh.numero_da_versao(__version__) or ()
        # O CI apaga a versão de teste quando o PR fecha: se ela está na lista, a final não saiu.
        em_teste = any(v.canal == "teste" and v.pr == build["pr"] for v in versoes)

        def situacao(v: gh.VersaoNova) -> str:
            numero = gh.numero_da_versao(v.numero) or ()
            if v.canal == "teste" and build["commit"] and v.commit.startswith(build["commit"][:7]):
                return "instalada"
            if numero != atual:
                return "nova" if numero > atual else "anterior"
            if v.canal == "teste":
                return "nova"  # mesmo número, outro commit: um push novo no PR
            # Mesmo número, estável: é a instalada; para quem está no teste, é a final dele.
            if build["canal"] != "teste":
                return "instalada"
            return "anterior" if em_teste else "nova"

        return {v.tag: situacao(v) for v in versoes}

    @seguro
    def atualizacao_marcar_vistas(self, tags: list):
        """Modo desenvolvedor: o aviso dessas versões (com o commit de agora) já apareceu."""
        novas = [f"{t}@{self._versoes_vistas[t].commit}" for t in tags or [] if t in self._versoes_vistas]
        self._mudar_cfg(lambda cfg: {"atualizacao_vistas":
                                     ([v for v in cfg["atualizacao_vistas"] if v not in novas] + novas)[-MAX_VISTAS:]})
        return {}

    @seguro
    def atualizacao_adiar(self):
        """Mais tarde: pergunta de novo no dia seguinte."""
        self._mudar_cfg({"atualizacao_adiada_em": date.today().isoformat()})
        return {}

    @seguro
    def atualizacao_ignorar(self, versao: str):
        """Não mostrar de novo: até sair uma estável mais nova que esta."""
        if gh.numero_da_versao(versao) is None:
            return {"erro": "Versão desconhecida."}
        self._mudar_cfg({"atualizacao_ignorada": versao})
        return {}

    # --- Atualizar -----------------------------------------------------------------------

    @seguro
    def atualizacao_preparar(self, tag: str, bits: int):
        """Começa, numa linha de execução própria: backup, download, conferência e teste do .exe
        novo. A tela acompanha por `atualizacao_progresso`."""
        if not sistema.rodando_como_exe():
            return {"erro": "A atualização dentro do OMAC só funciona no .exe, no Windows."}
        versao = self._versoes_vistas.get(tag)
        bits = int(bits)
        if versao is None:
            return {"erro": "Procure as versões de novo antes de atualizar."}
        if bits not in versao.arquivos:
            return {"erro": f"Essa versão não tem o programa de {bits} bits."}
        if bits == 64 and not troca.windows_de_64_bits():
            return {"erro": "Este Windows é de 32 bits: escolha o programa de 32 bits."}
        if not gh.pode_trocar_sozinho(versao):
            return {"erro": "Essa versão é de antes da troca automática. Baixe pelo navegador."}
        if not versao.arquivos[bits].sha256:
            return {"erro": troca.SEM_SOMA}
        with self._trava_preparo:
            if self._preparo.get("etapa") in ("backup", "baixando", "conferindo"):
                return {"erro": "Já tem uma atualização em andamento."}
            self._preparo.clear()
            self._preparo.update(etapa="backup", feito=0, total=0, tag=tag, bits=bits)
        threading.Thread(target=self._preparar, args=(versao, bits), daemon=True).start()
        return {}

    def _preparar(self, versao: gh.VersaoNova, bits: int):
        p = self._preparo
        try:
            pasta = troca.pasta_do_programa()
            troca.conferir_permissao(pasta)
            troca.conferir_pastas_livres(pasta)
            self._backup_antes()
            nova = troca.pasta_nova(pasta)
            nova.mkdir(exist_ok=True)
            troca.marcar(nova)
            p.update(etapa="baixando", total=versao.arquivos[bits].tamanho)
            zip_baixado = troca.baixar(versao.arquivos[bits], nova / gh.nome_do_arquivo(bits),
                                       lambda feito, total: p.update(feito=feito))
            p.update(etapa="conferindo")
            programa = troca.descompactar(zip_baixado, nova / "programa")
            zip_baixado.unlink(missing_ok=True)
            troca.conferir_que_abre(programa, versao.numero, nova)
            p.update(etapa="pronto", programa=str(programa), versao=versao.numero, canal=versao.canal,
                     pr=versao.pr)
        except gh.ErroDeAtualizacao as e:
            p.update(etapa="erro", erro=str(e))
        except OSError as e:
            p.update(etapa="erro", erro=f"Não consegui preparar a atualização ({e.strerror or e}). Nada foi trocado.")

    def _backup_antes(self):
        """Os dados não mudam na troca, mas por garantia vai uma cópia para uma pasta ao lado deles.
        Com a hora no nome (1.20.2): duas atualizações no mesmo dia (modo desenvolvedor) não trocam
        a cópia boa da manhã pela da tarde. Ficam as 12 mais novas."""
        pasta_backup = config.pasta_dados().parent / PASTA_BACKUP_ANTES
        pasta_backup.mkdir(parents=True, exist_ok=True)
        with self._armazem.trava():  # o zip nunca pega uma gravação pela metade
            if self._armazem.bloqueio:
                raise gh.ErroDeAtualizacao("Os dados estão com um problema; a atualização parou para não guardar uma "
                                           "cópia com defeito. " + self._armazem.bloqueio)
            bk.fazer(config.pasta_dados(), str(pasta_backup), datetime.now(), com_hora=True)

    @seguro
    def atualizacao_progresso(self):
        p = dict(self._preparo)
        p.pop("programa", None)
        return p

    @seguro
    def atualizacao_aplicar(self):
        """Com tudo pronto: abre o OMAC novo no modo de troca e fecha este."""
        p = self._preparo
        if p.get("etapa") != "pronto":
            return {"erro": "A atualização ainda não está pronta."}
        pasta = troca.pasta_do_programa()
        return self._trocar_e_fechar(Path(p["programa"]), pasta,
                                     {"de": __version__, "para": p["versao"], "canal": p["canal"], "pr": p["pr"]})

    @seguro
    def atualizacao_voltar(self):
        """Volta para a versão da pasta "(anterior)" (a troca é a mesma, ao contrário)."""
        if not sistema.rodando_como_exe():
            return {"erro": "Só no .exe, no Windows."}
        pasta = troca.pasta_do_programa()
        anterior = troca.pasta_anterior(pasta)
        if not (anterior / "OMAC.exe").is_file() or not troca.e_do_atualizador(anterior):
            return {"erro": "Não há uma versão anterior guardada pelo atualizador."}
        try:
            troca.conferir_permissao(pasta)
            troca.conferir_pastas_livres(pasta, menos=(anterior,))
            troca.conferir_que_abre(anterior, None, pasta.parent)
        except gh.ErroDeAtualizacao as e:
            return {"erro": str(e)}
        return self._trocar_e_fechar(anterior, pasta, {"de": __version__, "para": "anterior", "voltou": True})

    def _trocar_e_fechar(self, origem: Path, pasta: Path, registro: dict):
        resultado = config.pasta_dados() / ARQUIVO_RESULTADO
        troca._gravar_json(resultado, registro)
        try:
            troca.abrir_programa(origem, "--trocar", str(pasta), str(os.getpid()), str(resultado))
        except OSError as e:
            resultado.unlink(missing_ok=True)
            return {"erro": f"Não consegui abrir o OMAC novo ({e.strerror or e}). Nada foi trocado."}
        # Responde à tela antes de fechar; o OMAC novo espera este fechar para trocar a pasta.
        threading.Timer(0.8, self._fechar_para_trocar).start()
        return {"fechando": True}

    def _fechar_para_trocar(self):
        try:
            self._janela.destroy()
        finally:
            os._exit(0)

    @seguro
    def atualizacao_resultado(self):
        """Ao abrir: a troca anterior deu certo? (aparece uma vez)."""
        resultado = config.pasta_dados() / ARQUIVO_RESULTADO
        dados = troca._ler_json(resultado)
        if not dados:
            return {}
        resultado.unlink(missing_ok=True)
        if dados.get("ok") and dados.get("para") == "anterior":
            dados["para"] = __version__
        return dados

    @seguro
    def atualizacao_link(self):
        """A página das versões no GitHub (Configurações → Atualizações)."""
        return {"link": gh.PAGINA_RELEASES}

    @seguro
    def atualizacao_abrir_pagina(self):
        sistema.abrir_link(gh.PAGINA_RELEASES)
        return {}


def arrumar_ao_abrir() -> None:
    """No começo do OMAC (.exe): termina a arrumação de uma troca, sem atrasar a janela."""
    if not sistema.rodando_como_exe():
        return

    def arrumar():
        try:
            troca.arrumar_depois_da_troca(troca.pasta_do_programa())
        except OSError:
            pass  # tenta de novo na próxima abertura

    threading.Thread(target=arrumar, daemon=True).start()

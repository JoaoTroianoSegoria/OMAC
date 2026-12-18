"""Parte da API que cuida do backup (Configurações > Backup)."""

from __future__ import annotations

import threading
import traceback
from datetime import datetime
from pathlib import Path

from .. import config
from ..dados import migracoes
from ..dados.arquivo import TrocaIncompleta
from ..nucleo import ApiBase, caminho_unico, seguro
from . import backup as bk


class BackupApi(ApiBase):
    def __init__(self):
        super().__init__()
        self._trava_backup = threading.Lock()

    def _situacao_backup(self) -> dict:
        cfg = self._cfg
        return {
            "pasta": cfg["backup_pasta"],
            "automatico": cfg["backup_automatico"],
            "ultimo": cfg["backup_ultimo"],
            "dias": bk.dias_desde(cfg, datetime.now().date()),
            "erro": cfg["backup_erro"],
            "arquivos": cfg["backup_arquivos"],
            "arquivos_ultimo": cfg["backup_arquivos_ultimo"],
            "arquivos_erro": cfg["backup_arquivos_erro"] if cfg["backup_arquivos"] else "",
        }

    def _copiar_arquivos(self, agora: datetime) -> tuple[int, dict]:
        """As notas e os extratos, cada um por si: um que falha não impede o outro nem desfaz o
        backup dos dados. Devolve (quantos copiou, o que guardar na configuração)."""
        base = Path(self._cfg["backup_pasta"])
        copiados, erros = 0, []
        for nome, chave in (("Notas", "pasta_notas"), ("Extratos", "pasta_extratos")):
            try:
                copiados += bk.espelhar(self._cfg[chave], base / nome, base)
            except bk.CopiaIncompleta as e:
                copiados += e.copiados
                erros.append(f"{nome}: {e}")
            except OSError as e:
                traceback.print_exc()
                erros.append(f"{nome}: {e.strerror or e}")
        if erros:
            return copiados, {"backup_arquivos_erro": "; ".join(erros)}
        return copiados, {"backup_arquivos_erro": "", "backup_arquivos_ultimo": agora.isoformat(timespec="seconds")}

    def _fazer_backup(self) -> dict:
        with self._trava_backup:
            agora = datetime.now()
            pasta_dados = config.pasta_dados()
            try:
                # Com a trava das gravações: o zip nunca pega uma operação pela metade.
                with self._armazem.trava():
                    if self._armazem.bloqueio:  # um backup assim tomaria o lugar dos bons
                        raise bk.BackupInvalido("Os dados estão com um problema; o backup não foi feito para não "
                                                "guardar uma cópia com defeito. " + self._armazem.bloqueio)
                    zip_feito = bk.fazer(pasta_dados, self._cfg["backup_pasta"], agora)
            except (OSError, bk.BackupInvalido) as e:
                traceback.print_exc()
                if not self._armazem.bloqueio:  # só leitura: nem o aviso é gravado
                    self._mudar_cfg({"backup_erro": str(e) or e.__class__.__name__})
                raise
            self._mudar_cfg({"backup_ultimo": agora.isoformat(timespec="seconds"), "backup_erro": ""})
            copiados = 0
            if self._cfg["backup_arquivos"]:
                copiados, situacao = self._copiar_arquivos(agora)
                self._mudar_cfg(situacao)
            return {"arquivo": str(zip_feito), "copiados": copiados}

    @seguro
    def backup_situacao(self):
        return self._situacao_backup()

    @seguro
    def backup_escolher_pasta(self):
        import webview

        inicial = self._cfg["backup_pasta"] or str(Path.home())
        escolha = self._janela.create_file_dialog(webview.FileDialog.FOLDER, directory=inicial)
        if not escolha:
            return {"cancelado": True}
        # Na pasta nova ainda não há cópia das notas e dos extratos.
        self._mudar_cfg({"backup_pasta": caminho_unico(escolha), "backup_erro": "",
                         "backup_arquivos_ultimo": "", "backup_arquivos_erro": ""})
        return {"config": self._cfg, **self._situacao_backup()}

    @seguro
    def backup_agora(self):
        feito = self._fazer_backup()
        return {**feito, "config": self._cfg, **self._situacao_backup()}

    @seguro
    def backup_verificar(self):
        """Chamado ao abrir e uma vez por hora: faz o backup automático se passou a data."""
        if not bk.esta_na_hora(self._cfg, datetime.now()):
            return {"feito": False, **self._situacao_backup()}
        try:
            feito = self._fazer_backup()
        except (OSError, bk.BackupInvalido) as e:
            # A falha vira aviso no Início; o app segue normal. O motivo vem daqui (com os dados
            # bloqueados, ele não é gravado na configuração).
            return {"feito": False, "falhou": True, "config": self._cfg, **self._situacao_backup(),
                    "erro": str(e) or e.__class__.__name__}
        return {"feito": True, **feito, "config": self._cfg, **self._situacao_backup()}

    @seguro
    def backup_escolher_para_restaurar(self):
        import webview

        inicial = self._cfg["backup_pasta"] or str(Path.home())
        escolha = self._janela.create_file_dialog(webview.FileDialog.OPEN, directory=inicial,
                                                  file_types=("Backup do OMAC (*.zip)",))
        if not escolha:
            return {"cancelado": True}
        caminho = caminho_unico(escolha)
        manifesto = bk.ler_manifesto(Path(caminho))
        return {"caminho": caminho, "data": manifesto.get("data", ""), "versao": manifesto.get("versao", ""),
                "arquivos": manifesto["arquivos"]}

    @seguro
    def backup_restaurar(self, caminho: str):
        """Troca os dados pelos do backup. A tela recarrega depois (como reabrir o app)."""
        pasta_dados = config.pasta_dados()
        # A mesma trava das gravações: nenhuma tela grava (nem a configuração) enquanto os arquivos são trocados.
        with self._trava_backup, self._armazem.trava():
            # As escolhas de backup são deste computador: não voltam com os dados (e a configuração
            # já é gravada assim, junto com o resto, na mesma troca).
            backup_atual = {k: v for k, v in self._cfg.items() if k.startswith("backup_")}
            try:
                r = bk.restaurar(Path(caminho), pasta_dados, datetime.now(),
                                 ajustar_config=lambda cfg: {**cfg, **backup_atual})
            except TrocaIncompleta as e:
                self._armazem.bloqueio = str(e)  # nada de gravar por cima de uma troca pela metade
                self._armazem.esquecer()
                raise
            self._cfg = config.carregar()
            self._armazem.esquecer()
            self._armazem.bloqueio = migracoes.preparar(pasta_dados)
        return {"data": r.get("data", ""), "versao": r.get("versao", ""), "guardados_em": r["guardados_em"]}

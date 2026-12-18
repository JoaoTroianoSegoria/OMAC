"""Parte da API que cuida do backup (Configurações > Backup)."""

from __future__ import annotations

import threading
import traceback
from datetime import datetime
from pathlib import Path

from .. import config
from ..dados import migracoes
from ..dados.arquivo import DadosIlegiveis, TrocaIncompleta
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

    def _copiar_arquivos(self, cfg: dict, agora: datetime) -> tuple[int, dict]:
        """As notas e os extratos, cada um por si: um que falha não impede o outro nem desfaz o
        backup dos dados. Devolve (quantos copiou, o que guardar na configuração)."""
        base = Path(cfg["backup_pasta"])
        espelhos = {"Notas": (cfg["pasta_notas"], base / "Notas"),
                    "Extratos": (cfg["pasta_extratos"], base / "Extratos")}
        copiados, erros = 0, []
        try:
            if not base.is_dir():
                raise bk.CopiaIncompleta(f"não encontrei a pasta do backup “{base}”. O pendrive ou o HD está conectado?")
            motivos = bk.conferir_pastas(base, espelhos)
        except (OSError, bk.CopiaIncompleta) as e:
            return 0, {"backup_arquivos_erro": getattr(e, "strerror", None) or str(e)}
        for nome, (origem, destino) in espelhos.items():
            if nome in motivos:
                erros.append(f"{nome}: {motivos[nome]}")
                continue
            try:
                copiados += bk.espelhar(origem, destino)
            except bk.CopiaIncompleta as e:
                copiados += e.copiados
                erros.append(f"{nome}: {e}")
            except OSError as e:
                traceback.print_exc()
                erros.append(f"{nome}: {e.strerror or e}")
        if erros:
            return copiados, {"backup_arquivos_erro": "; ".join(erros)}
        return copiados, {"backup_arquivos_erro": "", "backup_arquivos_ultimo": agora.isoformat(timespec="seconds")}

    def _fazer_backup(self, dados: bool = True, arquivos: bool = True) -> dict:
        """`dados`: o .zip; `arquivos`: a cópia das notas e dos extratos (se ligada)."""
        with self._trava_backup:
            agora = datetime.now()
            pasta_dados = config.pasta_dados()
            cfg = self._cfg  # as escolhas do começo: a cópia demora, e alguém pode trocar a pasta no meio
            pastas = ("backup_pasta", "pasta_notas", "pasta_extratos")

            def guardar(situacao: dict, de: tuple = pastas):
                """Só vale se as pastas ainda são as que foram copiadas."""
                self._mudar_cfg(lambda atual: situacao if all(atual[k] == cfg[k] for k in de) else {})

            zip_feito = ""
            # Só leitura: nem a cópia das notas, porque não daria para registrar o que foi feito.
            if self._armazem.bloqueio:
                raise bk.BackupInvalido("Os dados estão com um problema; o backup não foi feito para não guardar uma "
                                        "cópia com defeito. " + self._armazem.bloqueio)
            if dados:
                try:
                    # Com a trava das gravações: o zip nunca pega uma operação pela metade. E confere o
                    # bloqueio de novo, já com ela: a gravação que estava na frente pode ter falhado.
                    with self._gravando():
                        zip_feito = str(bk.fazer(pasta_dados, cfg["backup_pasta"], agora))
                except (OSError, bk.BackupInvalido) as e:
                    traceback.print_exc()
                    guardar({"backup_erro": str(e) or e.__class__.__name__}, ("backup_pasta",))
                    raise
                guardar({"backup_ultimo": agora.isoformat(timespec="seconds"), "backup_erro": ""}, ("backup_pasta",))
            copiados = 0
            if arquivos and cfg["backup_arquivos"]:
                copiados, situacao = self._copiar_arquivos(cfg, agora)
                guardar(situacao)
            # Alguém trocou uma pasta no meio: o que foi feito vale para a de antes, e a nova ainda precisa.
            return {"arquivo": zip_feito, "copiados": copiados,
                    "pasta_mudou": any(self._cfg[k] != cfg[k] for k in pastas)}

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
        self._mudar_cfg({"backup_pasta": caminho_unico(escolha), "backup_erro": ""})
        return {"config": self._cfg, **self._situacao_backup()}

    @seguro
    def backup_agora(self):
        feito = self._fazer_backup()
        return {**feito, "config": self._cfg, **self._situacao_backup()}

    @seguro
    def backup_verificar(self):
        """Chamado ao abrir e uma vez por hora: faz o backup automático se passou a data."""
        dados, arquivos = bk.vencidos(self._cfg, datetime.now())
        if not dados and not arquivos:
            return {"feito": False, **self._situacao_backup()}
        try:
            feito = self._fazer_backup(dados, arquivos)
        except (OSError, bk.BackupInvalido, DadosIlegiveis) as e:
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
            pastas_de_agora = {k: self._cfg[k] for k in ("pasta_notas", "pasta_extratos")}
            try:
                r = bk.restaurar(Path(caminho), pasta_dados, datetime.now(),
                                 ajustar_config=lambda cfg: config.juntar(
                                     {**cfg, **pastas_de_agora, **backup_atual},
                                     {k: cfg.get(k, "") for k in pastas_de_agora}))
            except TrocaIncompleta as e:
                self._armazem.bloqueio = str(e)  # nada de gravar por cima de uma troca pela metade
                self._armazem.esquecer()
                raise
            self._cfg = config.carregar()
            self._armazem.esquecer()
            self._armazem.bloqueio = migracoes.preparar(pasta_dados)
        return {"data": r.get("data", ""), "versao": r.get("versao", ""), "guardados_em": r["guardados_em"]}

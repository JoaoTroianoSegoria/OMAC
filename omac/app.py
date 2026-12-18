"""Janela do OMAC e a API que a interface (HTML/JS) chama via pywebview."""

from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path

from . import APP_NOME, APP_NOME_COMPLETO, __version__, config, fechamento, sistema
from . import janela as janela_pos
from .atendimentos.api import AtendimentosApi
from .atualizacao.api import AtualizacaoApi
from .atualizacao.api import arrumar_ao_abrir as arrumar_atualizacao
from .backup.api import BackupApi
from .contatos.api import ContatosApi
from .extrato import regras as rg
from .extrato.api import ExtratoApi
from .extrato.pasta import varrer as varrer_extratos
from .inicio.api import InicioApi
from .lembretes.api import LembretesApi
from .mensagens.api import EnviadasApi
from .modelos.api import ModelosApi
from .notas import exportar as exp
from .notas.api import NotasApi
from .notas.envio import EnvioNotasApi
from .notas.pasta import varrer
from .resumo.api import ResumoApi
from .tratamentos.api import TratamentosApi
from .whatsapp.api import MensagensApi

PASTA_EXTRATOS_TESTE = "Extratos"


class Api(NotasApi, EnvioNotasApi, ExtratoApi, LembretesApi, ContatosApi, TratamentosApi, AtendimentosApi,
          ModelosApi, MensagensApi, EnviadasApi, ResumoApi, InicioApi, BackupApi, AtualizacaoApi):
    """Tudo o que a interface pode chamar. Módulo novo entra nesta lista de classes."""

    def _ler_ao_abrir(self) -> None:
        """Em segundo plano, logo ao abrir: lê as notas e os extratos (do cache, quase sempre),
        para a primeira visita a cada tela já achar tudo pronto. Sem barra de progresso e sem
        aviso de erro: se der problema, a tela lê de novo e mostra o erro como sempre."""
        try:
            if self._cfg["pasta_notas"]:
                self._servico_notas.ler(avisar=False)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        try:
            self._ler_extratos()
        except Exception:  # noqa: BLE001
            traceback.print_exc()


def autoteste(pasta: str, saida: str) -> int:
    """Lê uma pasta e gera as planilhas sem abrir janela (usado no GitHub Actions).

    O .exe não tem console, então qualquer erro vai para o JSON de saída: uma
    exceção sem tratamento abriria uma caixa de diálogo e travaria o CI.
    """
    try:
        return _autoteste(pasta, saida)
    except Exception:  # noqa: BLE001
        Path(saida).write_text(json.dumps({"erro": traceback.format_exc()}), encoding="utf-8")
        return 1


def _autoteste(pasta: str, saida: str) -> int:
    v = varrer(Path(pasta))
    relatorio = {"versao": __version__, "notas": len(v.notas), "avisos": v.avisos,
                 "canceladas_movidas": v.canceladas_movidas, "arquivos": []}
    for ano, mes, _ in v.competencias():
        notas = v.do_mes(ano, mes)
        for formato in ("xlsx", "csv"):
            destino = Path(saida).parent / exp.nome_sugerido(ano, mes, formato)
            exp.exportar(notas, destino, ano, mes)
            relatorio["arquivos"].append(destino.name)

    # Extrato + fechamento, se a pasta de exemplo tiver a subpasta de extratos
    pasta_extratos = Path(pasta) / PASTA_EXTRATOS_TESTE
    if pasta_extratos.is_dir():
        c = varrer_extratos(pasta_extratos)
        relatorio["lancamentos"] = len(c.lancamentos)
        relatorio["avisos_extrato"] = c.avisos
        for ano, mes, _ in c.meses():
            itens = [(l, rg.classificar(l, rg.REGRAS_PADRAO)) for l in c.do_mes(ano, mes)]
            destino = Path(saida).parent / fechamento.nome_sugerido(ano, mes)
            fechamento.gerar(destino, itens, v.do_mes(ano, mes))
            relatorio["arquivos"].append(destino.name)
    Path(saida).write_text(json.dumps(relatorio, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


# Roda dentro da página, no autoteste da tela.
_SONDA_TELA = """(function () {
  const scripts = Array.from(document.scripts).map((s) => s.getAttribute("src")).filter(Boolean);
  const arquivos = {};
  for (const nome of scripts) {
    const x = new XMLHttpRequest();
    x.open("GET", nome, false);
    x.send();
    arquivos[nome] = [x.status, x.getResponseHeader("content-type"), x.responseText.length];
  }
  const roda = document.querySelector("#roda-caixa:not([inert]) #roda");
  return {
    agente: navigator.userAgent,
    modulos: typeof modulos === "undefined" ? null : Object.keys(modulos),
    erros: window.omacErrosDeTela,
    arquivos: arquivos,
    meses: document.querySelectorAll("#sel-mes option").length,
    anos: document.querySelectorAll("#sel-ano option").length,
    roda: roda?.offsetWidth ? Number(roda.getAttribute("aria-valuenow")) : null,
    lancamentos: document.querySelectorAll("#ext-corpo .ext-dia li").length,
  };
})()"""


def autoteste_tela(pasta: str, saida: str) -> int:
    """Abre a tela de verdade e vai ao extrato (usado no GitHub Actions, no Windows)."""
    import webview

    relatorio: dict = {"versao": __version__, "webview2": sistema.webview2_instalado()}
    pasta_ui = Path(sistema.recurso("omac/ui"))
    relatorio["pacote"] = {p.name: p.stat().st_size for p in sorted(pasta_ui.iterdir())}

    # Numa pasta de dados à parte: nunca abre (nem grava) os dados de verdade de quem roda o teste.
    import tempfile

    temporaria = tempfile.mkdtemp(prefix="omac-autoteste-")
    os.environ["APPDATA"] = os.environ["XDG_CONFIG_HOME"] = temporaria
    relatorio["pasta_dados"] = str(config.pasta_dados())
    api = Api()
    api._cfg.update(pasta_notas=str(Path(pasta).resolve()),
                    pasta_extratos=str((Path(pasta) / PASTA_EXTRATOS_TESTE).resolve()),
                    abrir_em="notas", lembrete_fechamento_dia=0, atualizacao_automatica=False)
    janela = webview.create_window("OMAC autoteste", url=str(sistema.recurso("omac/ui/index.html")),
                                   js_api=api, width=1200, height=780)
    janela_pos.ligar(janela)
    api._janela = janela

    def tarefa():
        try:
            janela.events.loaded.wait(60)
            time.sleep(6)
            relatorio["notas"] = janela.evaluate_js(_SONDA_TELA)
            # O extrato de exemplo é de outubro de 2026, independentemente do mês do teste.
            janela.evaluate_js("mudarMes(2026, 10)")
            janela.evaluate_js('irPara("relatorio", "extrato")')
            time.sleep(8)
            relatorio["extrato"] = janela.evaluate_js(_SONDA_TELA)
            if relatorio["extrato"]["roda"] != 2026 * 12 + 9:
                relatorio["erro"] = "A roda do extrato não mostra outubro de 2026."
            relatorio["posicao"] = janela_pos.retangulos(janela)  # 1.19.0: no meio da área útil
        except Exception:  # noqa: BLE001
            relatorio["erro"] = traceback.format_exc()
        finally:
            Path(saida).write_text(json.dumps(relatorio, ensure_ascii=False), encoding="utf-8")
            janela.destroy()

    webview.start(tarefa, http_server=True)
    return 0


def main() -> int:
    # 1.20.0: o OMAC novo diz a versão (a atualização confere que ele abre antes de trocar)...
    if len(sys.argv) == 3 and sys.argv[1] == "--versao":
        Path(sys.argv[2]).write_text(json.dumps({"versao": __version__}), encoding="utf-8")
        return 0
    # ...e troca a pasta do programa, com o OMAC antigo já fechado (atualizacao/troca.py).
    if len(sys.argv) == 5 and sys.argv[1] == "--trocar":
        from .atualizacao import troca

        return troca.executar_troca(Path(sys.argv[2]), int(sys.argv[3]), troca.pasta_do_programa(),
                                    Path(sys.argv[4]))
    if len(sys.argv) == 4 and sys.argv[1] == "--autoteste":
        return autoteste(sys.argv[2], sys.argv[3])
    if len(sys.argv) == 4 and sys.argv[1] == "--autoteste-tela":
        return autoteste_tela(sys.argv[2], sys.argv[3])

    if not sistema.webview2_instalado():
        sistema.avisar_sem_webview2()
        return 1

    import webview

    # Um por vez: dois OMAC na mesma pasta poderiam desfazer a gravação um do outro.
    motivo = sistema.travar_instancia(config.pasta_dados())
    if motivo:
        sistema.avisar_sem_abrir(motivo)
        return 0
    sistema.corrigir_inicio_automatico()
    arrumar_atualizacao()  # termina a troca de pasta de uma atualização, se houve uma
    api = Api()
    cfg = api._cfg
    escuro = cfg["tema"] == "escuro"
    janela = webview.create_window(
        f"{APP_NOME} — {APP_NOME_COMPLETO}",
        url=str(sistema.recurso("omac/ui/index.html")),
        js_api=api,
        width=1200,
        height=780,
        min_size=(760, 560),
        background_color="#0E1522" if escuro else "#EEF2F7",
    )
    janela_pos.ligar(janela, minimo_logico=(760, 560))
    api._janela = janela
    # _ler_ao_abrir roda numa linha de execução própria, enquanto a janela abre.
    webview.start(api._ler_ao_abrir, http_server=True, debug=bool(os.environ.get("OMAC_DEBUG")))
    return 0

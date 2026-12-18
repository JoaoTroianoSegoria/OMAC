"""1.21.1: avisos e manutenção (revisão ChatGPT + Codex, dezembro de 2026)."""

import re
import shutil
from datetime import date, datetime
from pathlib import Path

import pytest

from omac import config
from omac.app import Api
from omac.backup import backup as bk
from omac.contatos import contatos as ct

UI = Path(__file__).parent.parent / "omac" / "ui"


@pytest.fixture
def api(tmp_path, monkeypatch):
    base = tmp_path / "perfil"
    monkeypatch.setattr(config, "pasta_dados", lambda: base / "OMAC")
    a = Api()
    for nome in ("pendrive", "notas", "extratos"):
        setattr(a, nome, tmp_path / nome)
        (tmp_path / nome).mkdir()
    (a.notas / "n.pdf").write_bytes(b"nota")
    (a.extratos / "e.pdf").write_bytes(b"extrato")
    a._cfg = config.salvar({**a._cfg, "backup_pasta": str(a.pendrive), "backup_arquivos": True,
                            "backup_automatico": True, "backup_frequencia": "dia",
                            "pasta_notas": str(a.notas), "pasta_extratos": str(a.extratos)})
    return a


# --- Backup parcial -----------------------------------------------------------------------------


def test_origem_fora_do_ar_nao_conta_como_copia_completa(api):
    """ChatGPT: o .zip dos dados vale, mas a cópia dos arquivos não é dada como feita."""
    shutil.rmtree(api.notas)
    r = api.backup_agora()
    assert r["ultimo"] and not r["arquivos_ultimo"] and "Notas: não encontrei" in r["arquivos_erro"]
    assert "Extratos" not in r["arquivos_erro"] and (api.pendrive / "Extratos" / "e.pdf").exists()  # a outra foi
    assert api.inicio_painel()["widgets"]["hoje"]["backup"]["arquivos_erro"]


def test_copia_parcial_tenta_de_novo_ate_completar(api):
    guardada = api.notas.rename(api.notas.with_name("fora"))
    assert api.backup_verificar()["arquivos_erro"]
    assert api.backup_verificar()["feito"]  # ainda não está em dia
    guardada.rename(api.notas)
    r = api.backup_verificar()
    assert r["feito"] and r["arquivos_erro"] == "" and r["arquivos_ultimo"]
    assert api.backup_verificar()["feito"] is False


def test_um_arquivo_preso_nao_impede_os_outros(api, monkeypatch):
    (api.notas / "presa.pdf").write_bytes(b"presa")
    original = shutil.copy2
    with monkeypatch.context() as m:
        def copiar(de, para):
            if Path(de).name == "presa.pdf":
                raise PermissionError(13, "Permissão negada", str(de))
            return original(de, para)

        m.setattr(bk.shutil, "copy2", copiar)
        r = api.backup_agora()
    assert r["copiados"] == 2 and "1 item (“presa.pdf”: Permissão negada)" in r["arquivos_erro"]
    assert api.backup_agora()["copiados"] == 1 and not list(api.pendrive.rglob("*.tmp"))


def test_copia_interrompida_nao_estraga_a_que_ja_existia(api, monkeypatch):
    api.backup_agora()
    (api.notas / "n.pdf").write_bytes(b"nota mudada")

    def parar(de, para):
        Path(para).write_bytes(b"met")
        raise OSError(28, "Sem espaço no disco", str(para))

    with monkeypatch.context() as m:
        m.setattr(bk.shutil, "copy2", parar)
        assert "Sem espaço" in api.backup_agora()["arquivos_erro"]
    assert (api.pendrive / "Notas" / "n.pdf").read_bytes() == b"nota" and not list(api.pendrive.rglob("*.tmp"))


def test_pendrive_que_sai_no_meio_nao_insiste_em_tudo(api, monkeypatch):
    for i in range(50):
        (api.notas / f"n{i}.pdf").write_bytes(b"x")
    tentativas = []

    def falhar(de, para):
        tentativas.append(de)
        raise OSError(5, "Erro de E/S", str(de))

    monkeypatch.setattr(bk.shutil, "copy2", falhar)
    with pytest.raises(bk.CopiaIncompleta, match="20 itens ou mais"):
        bk.espelhar(str(api.notas), api.pendrive / "Notas", api.pendrive)
    assert len(tentativas) == bk.MAX_FALHAS


def test_sobras_do_windows_nao_contam(api, monkeypatch):
    for nome in ("~$planilha.xlsx", "Thumbs.db", "desktop.ini"):
        (api.notas / nome).write_bytes(b"x")
    assert api.backup_agora()["copiados"] == 2


def test_pastas_uma_dentro_da_outra_sao_recusadas(api):
    dentro = api.notas / "backup"
    dentro.mkdir()
    with pytest.raises(bk.CopiaIncompleta, match="fica dentro de"):
        bk.espelhar(str(api.notas), dentro / "Notas", dentro)
    assert list(dentro.iterdir()) == []
    copia = api.pendrive / "Notas"
    copia.mkdir()
    with pytest.raises(bk.CopiaIncompleta, match="já é a cópia|fica dentro de"):
        bk.espelhar(str(copia), copia, api.pendrive)
    # Lado a lado dentro da mesma pasta continua valendo.
    assert bk.espelhar(str(api.notas), api.notas.parent / "Notas copia", api.notas.parent / "bk") == 1


def test_esta_na_hora_olha_tambem_a_copia_dos_arquivos():
    agora = datetime(2026, 12, 18, 9)
    cfg = config.normalizar({"backup_pasta": "X", "backup_automatico": True, "backup_frequencia": "dia",
                             "backup_ultimo": "2026-12-18T08:00:00"})
    assert not bk.esta_na_hora(cfg, agora)
    assert bk.esta_na_hora({**cfg, "backup_arquivos": True}, agora)
    assert not bk.esta_na_hora({**cfg, "backup_arquivos": True, "backup_arquivos_ultimo": "2026-12-18T08:00:00"}, agora)


# --- Contatos: dependentes de uma vez só ---------------------------------------------------------


def test_indice_de_dependentes_igual_a_pergunta_um_por_um(api):
    for filho in ("Caio", "Ana"):
        api.contatos_salvar({"nome": filho, "responsaveis": [{"nome": "Mãe Exemplo", "papel": "mae"}]})
    contatos = api._lista_de_contatos()
    indice = ct.nomes_dos_dependentes(contatos)
    for c in contatos:
        assert indice.get(c["id"], []) == [d["nome"] for d in ct.dependentes(contatos, c["id"])]
    mae = next(c for c in api.contatos_listar()["contatos"] if c["nome"] == "Mãe Exemplo")
    assert sorted(mae["dependentes"]) == ["Ana", "Caio"]


# --- Telas ---------------------------------------------------------------------------------------


def test_todo_modulo_da_tela_e_conferido_ao_abrir():
    definidos = {m for f in UI.glob("*.js") for m in re.findall(r"^modulos\.(\w+) = ", f.read_text(encoding="utf-8"), re.M)}
    lista = re.search(r"MODULOS_ESPERADOS = \[(.*?)\]", (UI / "nucleo.js").read_text(encoding="utf-8"), re.S)[1]
    assert set(re.findall(r'"(\w+)"', lista)) == definidos


def test_pasta_que_sumiu_nao_culpa_o_pdf_de_antes(api, monkeypatch):
    from omac.notas.pasta import Cache
    api.atendimentos_salvar({"nome": "Ana Exemplo", "data": "2026-12-02", "valor": "100", "pago_em": "2026-12-02"})
    monkeypatch.setattr(api, "_hoje", lambda: date(2026, 12, 18))

    def presa(_):
        raise PermissionError(13, "preso")

    monkeypatch.setattr(Cache, "_assinatura", staticmethod(presa))
    api.notas_do_mes(2026, 12)
    assert api.atendimentos_listar(2026, 12)["nota_presa"] == "n.pdf"
    shutil.rmtree(api.notas)
    r = api.atendimentos_listar(2026, 12)
    assert r["nota_presa"] == "" and r["notas_sem_ler"]

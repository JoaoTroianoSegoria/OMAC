"""1.21.1: avisos e manutenção (revisão ChatGPT + Codex, dezembro de 2026)."""

import re
import os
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
        bk.espelhar(str(api.notas), api.pendrive / "Notas")
    assert len(tentativas) == bk.MAX_FALHAS


def test_sobras_do_windows_nao_contam(api, monkeypatch):
    for nome in ("~$planilha.xlsx", "Thumbs.db", "desktop.ini"):
        (api.notas / nome).write_bytes(b"x")
    assert api.backup_agora()["copiados"] == 2


def _motivos(base, notas="", extratos=""):
    return bk.conferir_pastas(base, {"Notas": (str(notas), base / "Notas"), "Extratos": (str(extratos), base / "Extratos")})


def test_pastas_uma_dentro_da_outra_sao_recusadas(tmp_path):
    c = tmp_path / "Clinica"
    assert "fica dentro de" in _motivos(c / "notas" / "bk", c / "notas")["Notas"]
    assert "dentro das cópias" in _motivos(c, c / "Notas")["Notas"]
    assert "dentro das cópias" in _motivos(c, c / "Notas" / "2026")["Notas"]
    # Lado a lado dentro da mesma pasta continua valendo, e sem pasta escolhida não há o que conferir.
    assert _motivos(c, c / "NFS-e 2026", c / "Banco") == {} and _motivos(c) == {}
    # Codex, rodada 20: a cópia de um cairia dentro dos originais do outro. Nenhum dos dois é copiado.
    for notas, extratos in ((c, tmp_path / "Banco"), (tmp_path / "Banco", c)):
        assert set(_motivos(c / "2026", notas, extratos)) == {"Notas", "Extratos"}


def test_um_espelho_nao_passa_por_cima_dos_originais_do_outro(api, tmp_path):
    """Codex, rodada 19: os extratos originais ficam onde iria a cópia das notas."""
    clinica = tmp_path / "Clinica"
    notas, extratos = clinica / "2026" / "Notas", clinica / "Notas" / "Banco"
    (notas / "Banco").mkdir(parents=True)
    extratos.mkdir(parents=True)
    (notas / "Banco" / "documento.pdf").write_bytes(b"da nota")
    (extratos / "documento.pdf").write_bytes(b"original do extrato")
    api.salvar_config({"backup_pasta": str(clinica), "pasta_notas": str(notas), "pasta_extratos": str(extratos)})
    r = api.backup_agora()
    assert (extratos / "documento.pdf").read_bytes() == b"original do extrato"
    assert "Notas:" in r["arquivos_erro"] and "Extratos:" in r["arquivos_erro"] and not r["arquivos_ultimo"]
    assert r["ultimo"]  # o .zip dos dados é feito do mesmo jeito


def test_esta_na_hora_olha_tambem_a_copia_dos_arquivos():
    agora = datetime(2026, 12, 18, 9)
    cfg = config.normalizar({"backup_pasta": "X", "backup_automatico": True, "backup_frequencia": "dia",
                             "backup_ultimo": "2026-12-18T08:00:00"})
    assert not bk.esta_na_hora(cfg, agora)
    assert bk.esta_na_hora({**cfg, "backup_arquivos": True}, agora)
    assert not bk.esta_na_hora({**cfg, "backup_arquivos": True, "backup_arquivos_ultimo": "2026-12-18T08:00:00"}, agora)


def test_tentar_so_a_copia_nao_gasta_os_zips_antigos(api, monkeypatch):
    """Codex, rodada 19: backup mensal, 12 guardados e a pasta de extratos fora do ar por dias."""
    from omac.backup import api as bk_api
    for mes in range(1, 13):
        (api.pendrive / f"OMAC-backup-2026-{mes:02d}-01.zip").write_bytes(b"antigo")
    shutil.rmtree(api.extratos)
    api.salvar_config({"backup_frequencia": "mes", "backup_dia_mes": 1, "backup_ultimo": "2026-12-01T10:00:00"})
    antes = sorted(p.name for p in bk.backups(api.pendrive))

    class Relogio(datetime):
        dia = 2

        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, cls.dia, 9)

    monkeypatch.setattr(bk_api, "datetime", Relogio)
    for Relogio.dia in range(2, 20):
        r = api.backup_verificar()
        assert r["feito"] and r["arquivo"] == "" and r["arquivos_erro"]
    assert sorted(p.name for p in bk.backups(api.pendrive)) == antes
    api.extratos.mkdir()
    assert api.backup_verificar()["arquivos_erro"] == ""
    assert api.backup_verificar()["feito"] is False


def test_backup_manual_parcial_faz_o_automatico_tentar_de_novo(api):
    api.backup_agora()
    guardada = api.notas.rename(api.notas.with_name("fora"))
    assert api.backup_agora()["arquivos_erro"]
    guardada.rename(api.notas)
    r = api.backup_verificar()  # já havia uma cópia completa hoje, mas a última falhou
    assert r["feito"] and r["arquivo"] == "" and r["arquivos_erro"] == ""


def test_temporario_da_copia_nao_mexe_em_arquivo_da_pessoa(api, monkeypatch):
    destino = api.pendrive / "Notas"
    destino.mkdir()
    (destino / "n.pdf.tmp").write_bytes(b"da pessoa")
    with monkeypatch.context() as m:
        m.setattr(bk.shutil, "copy2", lambda de, para: (_ for _ in ()).throw(PermissionError(13, "preso", str(de))))
        assert api.backup_agora()["arquivos_erro"]
    assert (destino / "n.pdf.tmp").read_bytes() == b"da pessoa"
    api.backup_agora()
    assert (destino / "n.pdf.tmp").read_bytes() == b"da pessoa" and (destino / "n.pdf").read_bytes() == b"nota"
    assert not list(destino.glob(".omac-*"))


def test_trocar_a_pasta_durante_a_copia_nao_vale_para_a_nova(api, tmp_path, monkeypatch):
    nova = tmp_path / "outro pendrive"
    nova.mkdir()
    original = bk.espelhar

    def espelhar(origem, destino):
        if api._cfg["backup_pasta"] != str(nova):
            api.salvar_config({"backup_pasta": str(nova)})  # alguém troca nas Configurações
        return original(origem, destino)

    with monkeypatch.context() as m:
        m.setattr(bk, "espelhar", espelhar)
        assert api.backup_verificar()["pasta_mudou"]
    assert not api.backup_situacao()["ultimo"] and not api.backup_situacao()["arquivos_ultimo"]
    r = api.backup_verificar()
    assert r["feito"] and r["arquivos_ultimo"] and len(bk.backups(nova)) == 1
    assert (nova / "Notas" / "n.pdf").exists()


def test_trocar_a_pasta_das_notas_pede_copia_nova(api, tmp_path):
    api.backup_agora()
    assert api.backup_verificar()["feito"] is False
    (tmp_path / "NFS-e 2027").mkdir()
    (tmp_path / "NFS-e 2027" / "nova.pdf").write_bytes(b"x")
    api.salvar_config({"pasta_notas": str(tmp_path / "NFS-e 2027")})
    r = api.backup_verificar()
    assert r["feito"] and r["arquivo"] == "" and (api.pendrive / "Notas" / "nova.pdf").exists()


def test_restaurar_com_outra_pasta_de_notas_pede_copia_nova(api, tmp_path):
    api.backup_agora()
    [zip_feito] = bk.backups(api.pendrive)
    (tmp_path / "outra").mkdir()
    api.salvar_config({"pasta_notas": str(tmp_path / "outra")})
    assert api.backup_verificar()["arquivos_ultimo"]
    ultimo = api.backup_situacao()["ultimo"]
    assert "erro" not in api.backup_restaurar(str(zip_feito))
    s = api.backup_situacao()
    assert api._cfg["pasta_notas"] == str(api.notas) and s["arquivos_ultimo"] == "" and s["ultimo"] == ultimo


def test_mudanca_no_mesmo_segundo_e_copiada(tmp_path):
    import os
    origem, destino = tmp_path / "o", tmp_path / "d"
    origem.mkdir()
    a = origem / "a.pdf"
    a.write_bytes(b"1234")
    os.utime(a, ns=(0, 1_700_000_000_100_000_100))
    assert bk.espelhar(str(origem), destino) == 1 and bk.espelhar(str(origem), destino) == 0
    a.write_bytes(b"5678")
    os.utime(a, ns=(0, 1_700_000_000_600_000_100))
    assert bk.espelhar(str(origem), destino) == 1 and (destino / "a.pdf").read_bytes() == b"5678"
    # Pendrive FAT: só guarda de 2 em 2 segundos, e nem por isso copia tudo de novo a cada vez.
    os.utime(destino / "a.pdf", ns=(0, 1_700_000_002_000_000_000))
    assert bk.espelhar(str(origem), destino) == 0


def test_limite_de_falhas_vale_tambem_para_subpastas(tmp_path, monkeypatch):
    avisos = []

    def andar(raiz, onerror):
        for i in range(100):
            avisos.append(i)
            onerror(PermissionError(13, "Acesso negado", f"sub{i}"))
        yield from ()

    monkeypatch.setattr(bk.os, "walk", andar)
    with pytest.raises(bk.CopiaIncompleta, match="20 itens ou mais"):
        bk.espelhar(str(tmp_path), tmp_path / "d")
    assert len(avisos) == bk.MAX_FALHAS


def test_pasta_das_notas_com_erro_de_rede_nao_impede_salvar_atendimento(api, monkeypatch):
    """Codex, rodada 19: gravava, a resposta falhava, e salvar de novo duplicava."""
    original = Path.is_dir

    def is_dir(p, **k):
        if p == api.notas:
            raise PermissionError(13, "Acesso negado")
        return original(p, **k)

    monkeypatch.setattr(Path, "is_dir", is_dir)
    r = api.atendimentos_salvar({"nome": "Ana Exemplo", "data": "2026-12-02", "valor": "100", "pago_em": "2026-12-02"})
    assert "erro" not in r and len(api._atendimentos()) == 1
    assert r["notas_sem_ler"] and r["nota_presa"] == ""


def test_pdf_preso_nao_aparece_quando_a_pasta_sai_do_ar(tmp_path, monkeypatch):
    from omac.notas.pasta import Varredura
    from omac.notas.servico import ServicoNotas

    pasta = tmp_path / "notas"
    pasta.mkdir()
    servico = ServicoNotas(lambda: str(pasta))
    servico._ultima = Varredura(sem_acesso=["nota.pdf"])
    servico._pasta_lida = str(pasta)
    original = os.scandir

    def scandir(caminho):
        if Path(caminho) == pasta:
            raise PermissionError("pasta indisponível")
        return original(caminho)

    monkeypatch.setattr(os, "scandir", scandir)
    assert servico.preso() == ""


def test_segundo_inteiro_nao_e_confundido_com_pendrive_fat(tmp_path):
    """Codex, rodada 20: datas redondas, com um segundo de diferença e conteúdo diferente."""
    import os
    origem, destino = tmp_path / "o", tmp_path / "d"
    origem.mkdir()
    a = origem / "a.pdf"
    a.write_bytes(b"1234")
    os.utime(a, ns=(0, 1_700_000_001_000_000_000))
    bk.espelhar(str(origem), destino)
    a.write_bytes(b"5678")
    os.utime(a, ns=(0, 1_700_000_002_000_000_000))
    assert bk.espelhar(str(origem), destino) == 1 and (destino / "a.pdf").read_bytes() == b"5678"


def test_so_leitura_nao_copia_nem_os_arquivos(api):
    """Codex, rodada 20: só a cópia está vencida, e os dados abriram bloqueados."""
    api._mudar_cfg({"backup_ultimo": datetime.now().isoformat(timespec="seconds")})
    api._armazem.bloqueio = "Uma troca ficou pela metade."
    r = api.backup_verificar()
    assert r["falhou"] and "pela metade" in r["erro"]
    assert list(api.pendrive.iterdir()) == []


def test_bloqueio_que_surge_enquanto_o_backup_espera_a_trava(api, monkeypatch):
    """Codex, rodada 21: a gravação que estava na frente falhou e bloqueou os dados."""
    import threading
    segurando, soltar, r = threading.Event(), threading.Event(), {}

    def gravacao_que_falha():
        with api._armazem.trava():
            segurando.set()
            soltar.wait(5)
            api._armazem.bloqueio = "Uma troca ficou pela metade."

    original = api._gravando

    def esperando():
        soltar.set()  # o backup já passou da primeira conferência e vai esperar a trava
        return original()

    monkeypatch.setattr(api, "_gravando", esperando)
    gravacao = threading.Thread(target=gravacao_que_falha)
    gravacao.start()
    assert segurando.wait(5)
    r = api.backup_verificar()
    gravacao.join(5)
    assert r["falhou"] and "pela metade" in r["erro"]
    assert list(api.pendrive.iterdir()) == []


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
    assert {"visual", "roda"} <= definidos
    assert sorted(re.findall(r'"(\w+)"', lista)) == sorted(definidos)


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


def test_bolinha_do_mes_vidro_ou_solida():
    """2.0.1: a lente da roda pode ser de vidro (o padrão) ou a sólida da 2.0.0."""
    from omac import config
    assert config.normalizar({})["roda_lente"] == "vidro"
    assert config.normalizar({"roda_lente": "solida"})["roda_lente"] == "solida"
    assert config.normalizar({"roda_lente": "bolha"})["roda_lente"] == "vidro"

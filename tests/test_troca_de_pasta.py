"""1.20.0: baixar, conferir, descompactar e trocar a pasta do programa (atualizacao/troca.py)."""

import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from omac.atualizacao import github as gh
from omac.atualizacao import troca


def _programa(pasta: Path, versao: str) -> Path:
    (pasta / "_internal").mkdir(parents=True)
    (pasta / "OMAC.exe").write_text(versao, encoding="utf-8")
    (pasta / "_internal" / "lib.dat").write_text(versao, encoding="utf-8")
    return pasta


def _zip(conteudo: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for nome, texto in conteudo.items():
            z.writestr(nome, texto)
    return buf.getvalue()


class _Resposta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def test_baixar_confere_tamanho_e_sha256(tmp_path, monkeypatch):
    dados = b"x" * 600_000
    monkeypatch.setattr(troca, "urlopen", lambda *a, **k: _Resposta(dados))
    certo = gh.Arquivo("https://exemplo/a.zip", len(dados), hashlib.sha256(dados).hexdigest())
    andamento = []
    destino = troca.baixar(certo, tmp_path / "a.zip", lambda f, t: andamento.append(f))
    assert destino.read_bytes() == dados and andamento[-1] == len(dados) and len(andamento) > 1

    with pytest.raises(gh.ErroDeAtualizacao, match="diferente"):
        troca.baixar(gh.Arquivo("https://exemplo/b.zip", len(dados), "0" * 64), tmp_path / "b.zip")
    with pytest.raises(gh.ErroDeAtualizacao, match="diferente"):
        troca.baixar(gh.Arquivo("https://exemplo/b.zip", len(dados) + 1, certo.sha256), tmp_path / "c.zip")
    # Sem o SHA-256 do GitHub nem começa a baixar (1.21.1).
    monkeypatch.setattr(troca, "urlopen", lambda *a, **k: pytest.fail("não deveria baixar"))
    with pytest.raises(gh.ErroDeAtualizacao, match="SHA-256"):
        troca.baixar(gh.Arquivo("https://exemplo/d.zip", len(dados)), tmp_path / "d.zip")
    assert not (tmp_path / "b.zip").exists() and not list(tmp_path.glob("*.part"))


def test_descompactar_acha_o_programa(tmp_path):
    z = tmp_path / "OMAC-64bits.zip"
    z.write_bytes(_zip({"OMAC/OMAC.exe": "1.20.1", "OMAC/_internal/lib.dat": "x"}))
    programa = troca.descompactar(z, tmp_path / "nova")
    assert programa == tmp_path / "nova" / "OMAC" and (programa / "OMAC.exe").read_text() == "1.20.1"


@pytest.mark.parametrize("conteudo, motivo", [
    ({"OMAC/leia.txt": "sem exe"}, "não tem o OMAC.exe"),
    ({"../fora/OMAC.exe": "x"}, "caminho estranho"),
])
def test_descompactar_recusa_zip_ruim(tmp_path, conteudo, motivo):
    z = tmp_path / "a.zip"
    z.write_bytes(_zip(conteudo))
    with pytest.raises(gh.ErroDeAtualizacao, match=motivo):
        troca.descompactar(z, tmp_path / "nova")
    assert not (tmp_path / "fora").exists()


def test_descompactar_recusa_arquivo_que_nao_e_zip(tmp_path):
    z = tmp_path / "a.zip"
    z.write_bytes(b"isto nao e zip")
    with pytest.raises(gh.ErroDeAtualizacao, match="defeito"):
        troca.descompactar(z, tmp_path / "nova")


def test_troca_completa_e_arrumacao(tmp_path):
    pasta = _programa(tmp_path / "OMAC", "1.20.0")
    nova = _programa(tmp_path / "OMAC (nova)" / "programa" / "OMAC", "1.20.1")
    troca.trocar(nova, pasta)
    assert (pasta / "OMAC.exe").read_text() == "1.20.1"
    assert (tmp_path / "OMAC (trocando)" / "OMAC.exe").read_text() == "1.20.0"
    # O OMAC que abre depois arruma.
    assert troca.arrumar_depois_da_troca(pasta)
    assert (tmp_path / "OMAC (anterior)" / "OMAC.exe").read_text() == "1.20.0"
    assert not (tmp_path / "OMAC (trocando)").exists() and not (tmp_path / "OMAC (nova)").exists()
    assert not troca.arrumar_depois_da_troca(pasta)  # nada mais para arrumar


def test_voltar_para_a_anterior_e_a_mesma_troca_ao_contrario(tmp_path):
    pasta = _programa(tmp_path / "OMAC", "1.20.1")
    anterior = _programa(tmp_path / "OMAC (anterior)", "1.20.0")
    troca.trocar(anterior, pasta)
    troca.arrumar_depois_da_troca(pasta)
    assert (pasta / "OMAC.exe").read_text() == "1.20.0"
    assert (anterior / "OMAC.exe").read_text() == "1.20.1"  # dá para voltar de novo


def test_erro_no_meio_da_copia_devolve_a_pasta_de_antes(tmp_path, monkeypatch):
    pasta = _programa(tmp_path / "OMAC", "1.20.0")
    nova = _programa(tmp_path / "nova", "1.20.1")

    def copia_que_quebra(origem, destino):
        Path(destino).mkdir()
        (Path(destino) / "OMAC.exe").write_text("pela metade")
        raise OSError("disco cheio")

    monkeypatch.setattr(troca.shutil, "copytree", copia_que_quebra)
    with pytest.raises(OSError):
        troca.trocar(nova, pasta)
    assert (pasta / "OMAC.exe").read_text() == "1.20.0" and not (tmp_path / "OMAC (trocando)").exists()


def test_executar_troca_grava_o_resultado(tmp_path, monkeypatch):
    abertos = []
    monkeypatch.setattr(troca, "abrir_programa", lambda pasta, *a: abertos.append(pasta))
    monkeypatch.setattr(troca, "esperar_fechar", lambda pid: None)
    pasta = _programa(tmp_path / "OMAC", "1.20.0")
    nova = _programa(tmp_path / "nova", "1.20.1")
    resultado = tmp_path / "dados" / "resultado.json"
    troca._gravar_json(resultado, {"de": "1.20.0", "para": "1.20.1"})
    assert troca.executar_troca(pasta, 123, nova, resultado) == 0
    assert json.loads(resultado.read_text()) == {"de": "1.20.0", "para": "1.20.1", "ok": True}
    assert abertos == [pasta]

    monkeypatch.setattr(troca, "trocar", lambda o, p: (_ for _ in ()).throw(OSError("bloqueado")))
    assert troca.executar_troca(pasta, 123, nova, resultado) == 1
    r = json.loads(resultado.read_text())
    assert r["ok"] is False and "bloqueado" in r["erro"] and abertos == [pasta, pasta]


def test_sem_permissao_na_pasta_explica_o_que_fazer(tmp_path, monkeypatch):
    def sem_permissao(self, *a, **k):
        raise PermissionError("negado")

    monkeypatch.setattr(Path, "mkdir", sem_permissao)
    with pytest.raises(gh.ErroDeAtualizacao, match="C:\\\\OMAC"):
        troca.conferir_permissao(tmp_path / "OMAC")


def test_ambiente_do_omac_novo_e_independente(monkeypatch):
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", "x")
    monkeypatch.setenv("_MEIPASS2", "y")
    env = troca.ambiente_independente()
    assert env["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    assert "_PYI_ARCHIVE_FILE" not in env and "_MEIPASS2" not in env


def test_windows_de_64_bits(monkeypatch):
    monkeypatch.delenv("PROCESSOR_ARCHITEW6432", raising=False)
    monkeypatch.setenv("PROCESSOR_ARCHITECTURE", "x86")
    assert not troca.windows_de_64_bits()
    monkeypatch.setenv("PROCESSOR_ARCHITEW6432", "AMD64")  # programa de 32 bits no Windows de 64
    assert troca.windows_de_64_bits()


# --- 1.20.2: só apaga as pastas que são do atualizador -------------------------------------------


def test_pasta_da_pessoa_com_o_mesmo_nome_nunca_e_apagada(tmp_path):
    pasta = _programa(tmp_path / "OMAC", "1.20.2")
    minha = tmp_path / "OMAC (anterior)"
    minha.mkdir()
    (minha / "planilha importante.xlsx").write_text("meu")
    with pytest.raises(gh.ErroDeAtualizacao, match="não foi criada pelo atualizador"):
        troca.conferir_pastas_livres(pasta)
    # Mesmo que chegue a trocar (por exemplo, pela 1.20.0), a arrumação não apaga a pasta dela.
    nova = _programa(tmp_path / "nova", "1.20.3")
    troca.trocar(nova, pasta)
    assert not troca.arrumar_depois_da_troca(pasta)
    assert (minha / "planilha importante.xlsx").read_text() == "meu"
    assert (tmp_path / "OMAC (trocando)" / "OMAC.exe").read_text() == "1.20.2"  # fica, para ver depois


def test_trocando_que_nao_e_do_atualizador_impede_a_troca(tmp_path):
    pasta = _programa(tmp_path / "OMAC", "1.20.2")
    estranha = tmp_path / "OMAC (trocando)"
    estranha.mkdir()
    (estranha / "foto.jpg").write_text("x")
    with pytest.raises(OSError, match="não foi criada pelo atualizador"):
        troca.trocar(_programa(tmp_path / "nova", "1.20.3"), pasta)
    assert (pasta / "OMAC.exe").read_text() == "1.20.2" and (estranha / "foto.jpg").exists()


def test_pastas_criadas_pela_1_20_0_sem_marcador_ainda_sao_arrumadas(tmp_path):
    """Passagem 1.20.0 → 1.20.2: a "(nova)" foi criada pela 1.20.0 (sem marcador) e a "(anterior)"
    é de uma atualização de antes. Quem troca e arruma já é o código novo."""
    pasta = _programa(tmp_path / "OMAC", "1.20.0")
    _programa(tmp_path / "OMAC (anterior)", "1.19.0")
    nova = _programa(tmp_path / "OMAC (nova)" / "programa" / "OMAC", "1.20.2")
    assert troca.e_do_atualizador(tmp_path / "OMAC (nova)") and troca.e_do_atualizador(tmp_path / "OMAC (anterior)")
    troca.conferir_pastas_livres(pasta)  # nada estranho
    troca.trocar(nova, pasta)
    assert troca.arrumar_depois_da_troca(pasta)
    assert (pasta / "OMAC.exe").read_text() == "1.20.2"
    assert (tmp_path / "OMAC (anterior)" / "OMAC.exe").read_text() == "1.20.0"
    assert (tmp_path / "OMAC (anterior)" / troca.MARCADOR).is_file()
    assert not (tmp_path / "OMAC (nova)").exists() and not (tmp_path / "OMAC (trocando)").exists()


def test_o_conteudo_decide_e_nao_o_marcador(tmp_path):
    p = tmp_path / "OMAC (nova)"
    (p / "programa" / "OMAC" / "_internal").mkdir(parents=True)
    (p / "programa" / "OMAC" / "OMAC.exe").write_text("x")
    (p / "OMAC-64bits.zip.part").write_text("x")
    troca.marcar(p)
    assert troca.e_do_atualizador(p)
    # O caso do Codex: um arquivo da pessoa numa subpasta com o nome que o atualizador usa.
    (p / "programa" / "planilha.xlsx").write_text("meu")
    assert not troca.e_do_atualizador(p)  # mesmo com o marcador
    assert troca.estranhos(p) == ["programa/planilha.xlsx"]


def test_arquivo_da_pessoa_na_pasta_do_programa_impede_a_atualizacao(tmp_path):
    """O outro caso do Codex: a planilha iria para "(trocando)" e seria apagada na atualização seguinte."""
    pasta = _programa(tmp_path / "OMAC", "1.20.2")
    (pasta / "planilha.xlsx").write_text("meu")
    with pytest.raises(gh.ErroDeAtualizacao, match="planilha.xlsx"):
        troca.conferir_pastas_livres(pasta)
    # E se a troca acontecer assim mesmo (pela 1.20.0), a pasta antiga com a planilha nunca é apagada.
    troca.trocar(_programa(tmp_path / "nova", "1.20.3"), pasta)
    assert troca.arrumar_depois_da_troca(pasta) is False
    assert (tmp_path / "OMAC (trocando)" / "planilha.xlsx").read_text() == "meu"

"""Atualizações: versões no GitHub, modos usuário/desenvolvedor (1.20.0) e as decisões da tela."""

import json
from urllib.error import URLError

import pytest

from omac import __version__, sistema
from omac.app import Api
from omac.atualizacao import api as att
from omac.atualizacao import github as gh
from omac.atualizacao import troca


def _asset(bits=64):
    return {"name": f"OMAC-{bits}bits.zip", "browser_download_url": f"https://exemplo/OMAC-{bits}bits.zip",
            "size": 1000, "digest": "sha256:" + "a" * 64}


def _release(tag="v99.0.0", arquivos=(64,), **extra):
    return {
        "tag_name": tag,
        "target_commitish": "1234567890abcdef",
        "published_at": "2026-12-04T12:00:00Z",
        "body": "## What's Changed\n* Nova tela by @alguem in https://exemplo/1\n\n**Full Changelog**: https://exemplo",
        "assets": [_asset(b) for b in arquivos],
        **extra,
    }


def _teste(pr=22, versao="99.1.0", commit="abcdef1234567", publicada="2026-12-04T13:00:00Z"):
    meta = json.dumps({"versao": versao, "pr": pr, "commit": commit, "titulo": "Tela nova"})
    return {"tag_name": f"teste-pr-{pr}", "prerelease": True, "published_at": publicada,
            "body": f"<!-- omac-teste {meta} -->\nVersão de teste do PR #{pr}.", "assets": [_asset(32), _asset(64)]}


# --- Versões ------------------------------------------------------------------------


@pytest.mark.parametrize("texto, esperado", [("v1.3.0", (1, 3, 0)), ("1.10", (1, 10)), ("v1.3.0-beta", None), ("", None)])
def test_numero_da_versao(texto, esperado):
    assert gh.numero_da_versao(texto) == esperado


def test_a_versao_do_app_e_entendida():
    assert gh.numero_da_versao(__version__) >= gh.MINIMA_COM_TROCA  # esta versão já sabe se trocar


def test_compara_como_numero_e_nao_como_texto():
    assert gh.interpretar(_release("v1.10.0"), atual="1.9.0", bits=64).numero == "1.10.0"


@pytest.mark.parametrize("tag", ["v1.3.0", "v1.2.9", "beta", ""])
def test_nao_oferece_a_mesma_versao_nem_uma_mais_antiga(tag):
    assert gh.interpretar(_release(tag), atual="1.3.0", bits=64) is None


def test_so_oferece_quando_o_arquivo_dos_bits_certos_ja_foi_publicado():
    assert gh.interpretar(_release(), atual="1.3.0", bits=64) is not None
    assert gh.interpretar(_release(), atual="1.3.0", bits=32) is None
    assert gh.interpretar({**_release(), "assets": []}, atual="1.3.0", bits=64) is None


@pytest.mark.parametrize("campo", ["draft", "prerelease"])
def test_estavel_ignora_rascunho_e_pre_lancamento(campo):
    assert gh.interpretar({**_release(), campo: True}, atual="1.3.0", bits=64) is None


def test_novidades_so_com_os_titulos():
    assert gh.novidades(_release()["body"]) == ["Nova tela"]
    assert gh.novidades(None) == []


def test_le_o_arquivo_com_tamanho_e_sha256():
    v = gh.ler_release(_release())
    assert v.arquivos[64] == gh.Arquivo("https://exemplo/OMAC-64bits.zip", 1000, "a" * 64)
    assert v.canal == "estavel" and v.commit == "1234567890abcdef"


def test_versao_de_teste_do_pr():
    v = gh.ler_release(_teste())
    assert (v.canal, v.numero, v.pr, v.commit, v.titulo, sorted(v.arquivos)) == (
        "teste", "99.1.0", 22, "abcdef1234567", "Tela nova", [32, 64])
    assert v.novidades == []
    # Pre-release sem os dados do OMAC, ou com outro nome, não é versão de teste.
    assert gh.ler_release({**_teste(), "body": "sem dados"}) is None
    assert gh.ler_release({**_teste(), "tag_name": "v2.0.0-rc"}) is None


def test_modo_desenvolvedor_lista_testes_mais_novos_primeiro_e_a_estavel_mais_nova(monkeypatch):
    lista = [_release("v99.0.0"), _release("v98.0.0"), _teste(21, publicada="2026-12-03T10:00:00Z"), _teste(22)]
    monkeypatch.setattr(gh, "_pedir", lambda url: lista)
    assert [v.tag for v in gh.todas()] == ["teste-pr-22", "teste-pr-21", "v99.0.0"]


def test_sem_internet_vira_erro_amigavel(monkeypatch):
    def falha(*a, **k):
        raise URLError("sem rede")

    monkeypatch.setattr(gh, "urlopen", falha)
    with pytest.raises(gh.ErroDeAtualizacao, match="GitHub"):
        gh.procurar()


# --- API -------------------------------------------------------------------------


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "cfg"))
    monkeypatch.setattr(sistema, "rodando_como_exe", lambda: True)
    monkeypatch.setattr(gh, "procurar", lambda: gh.ler_release(_release()))
    monkeypatch.setattr(gh, "todas", lambda: [gh.ler_release(_teste()), gh.ler_release(_release())])
    monkeypatch.setattr(att, "info_do_build", lambda: {"canal": "estavel", "pr": None, "commit": "", "titulo": ""})
    monkeypatch.setattr(troca, "windows_de_64_bits", lambda: True)
    return Api()


def test_rodando_pelo_python_nao_oferece_atualizacao(api, monkeypatch):
    monkeypatch.setattr(sistema, "rodando_como_exe", lambda: False)
    assert api.atualizacao_procurar(True) == {"indisponivel": True}


def test_modo_usuario_oferece_so_a_estavel(api):
    r = api.atualizacao_procurar()
    assert r["modo"] == "usuario" and [v["tag"] for v in r["versoes"]] == ["v99.0.0"]
    assert r["versao"] == "99.0.0" and r["novidades"] == ["Nova tela"]


def test_mais_tarde_so_volta_a_perguntar_no_dia_seguinte(api):
    api.atualizacao_adiar()
    assert api.atualizacao_procurar() == {}
    assert api.atualizacao_procurar(True)["versao"] == "99.0.0"
    api._cfg["atualizacao_adiada_em"] = "2020-01-01"
    assert api.atualizacao_procurar()["versao"] == "99.0.0"


def test_nao_mostrar_de_novo_vale_ate_sair_uma_estavel_mais_nova(api, monkeypatch):
    api.atualizacao_ignorar("99.0.0")
    assert api.atualizacao_procurar() == {}
    assert api.atualizacao_procurar(True)["versao"] == "99.0.0"  # pedindo na tela, aparece
    monkeypatch.setattr(gh, "procurar", lambda: gh.ler_release(_release("v99.0.1")))
    assert api.atualizacao_procurar()["versao"] == "99.0.1"
    assert "erro" in api.atualizacao_ignorar("qualquer")


def test_modo_desenvolvedor_mostra_testes_e_estavel(api):
    api.salvar_config({"atualizacao_modo": "dev"})
    r = api.atualizacao_procurar()
    assert r["modo"] == "dev" and [v["tag"] for v in r["versoes"]] == ["teste-pr-22", "v99.0.0"]
    assert r["novas"] == ["teste-pr-22", "v99.0.0"]
    assert r["versoes"][0]["commit"] == "abcdef1"  # curto, para a tela


def test_desenvolvedor_nao_avisa_do_commit_que_ja_esta_instalado(api, monkeypatch):
    api.salvar_config({"atualizacao_modo": "dev"})
    monkeypatch.setattr(att, "info_do_build", lambda: {"canal": "teste", "pr": 22, "commit": "abcdef1234567", "titulo": ""})
    assert api.atualizacao_procurar()["novas"] == ["v99.0.0"]


def _no_teste(monkeypatch, *publicadas, pr=30, commit="abcdef1234567"):
    """O OMAC aberto é a versão de teste do PR, e o GitHub tem as `publicadas`."""
    monkeypatch.setattr(att, "info_do_build", lambda: {"canal": "teste", "pr": pr, "commit": commit, "titulo": ""})
    monkeypatch.setattr(gh, "todas", lambda: [gh.ler_release(r) for r in publicadas])


def _situacoes(r):
    return {v["tag"]: v["situacao"] for v in r.get("versoes", [])}


def test_desenvolvedor_separa_a_instalada_e_as_anteriores_das_novas(api, monkeypatch):
    api.salvar_config({"atualizacao_modo": "dev"})
    _no_teste(monkeypatch, _teste(30, __version__), _teste(29, "1.99.0", "1111111aaaa"), _release("v1.98.0"))
    for automatico in ((), (False, True)):  # ao abrir e de fundo: nada novo, nenhum aviso
        assert api.atualizacao_procurar(*automatico) == {}
    r = api.atualizacao_procurar(True)
    assert r["novas"] == []
    assert _situacoes(r) == {"teste-pr-30": "instalada", "teste-pr-29": "anterior", "v1.98.0": "anterior"}


def test_push_novo_no_mesmo_pr_e_novidade(api, monkeypatch):
    api.salvar_config({"atualizacao_modo": "dev"})
    _no_teste(monkeypatch, _teste(30, __version__, "9999999aaaa"))
    assert api.atualizacao_procurar()["novas"] == ["teste-pr-30"]


@pytest.mark.parametrize("modo", ["usuario", "dev"])
def test_quem_esta_no_teste_e_avisado_da_final_com_o_mesmo_numero(api, monkeypatch, modo):
    api.salvar_config({"atualizacao_modo": modo})
    final = _release(f"v{__version__}", (32, 64))
    _no_teste(monkeypatch, final)
    r = api.atualizacao_procurar()
    assert r["novas"] == [f"v{__version__}"] and _situacoes(r) == {f"v{__version__}": "nova"}
    # Com o PR ainda aberto, a estável de mesmo número é de antes do teste.
    _no_teste(monkeypatch, _teste(30, __version__), final)
    assert api.atualizacao_procurar() == {}


def test_usuario_num_teste_so_recebe_estavel(api, monkeypatch):
    _no_teste(monkeypatch, _teste(31, "99.5.0", "2222222aaaa"), _release("v99.0.0", (32, 64)))
    assert _situacoes(api.atualizacao_procurar(True)) == {"v99.0.0": "nova"}


def test_a_estavel_instalada_nao_e_oferecida(api, monkeypatch):
    api.salvar_config({"atualizacao_modo": "dev"})
    monkeypatch.setattr(gh, "todas", lambda: [gh.ler_release(_release(f"v{__version__}"))])
    assert api.atualizacao_procurar() == {}
    assert _situacoes(api.atualizacao_procurar(True)) == {f"v{__version__}": "instalada"}


def test_aviso_de_fundo_aparece_uma_vez_por_commit(api, monkeypatch):
    api.salvar_config({"atualizacao_modo": "dev"})
    r = api.atualizacao_procurar(False, True)
    api.atualizacao_marcar_vistas(r["novas"])
    assert api.atualizacao_procurar(False, True) == {}
    # Novo push no PR: outro commit, avisa de novo.
    monkeypatch.setattr(gh, "todas", lambda: [gh.ler_release(_teste(commit="9999999aaaa")), gh.ler_release(_release())])
    assert api.atualizacao_procurar(False, True)["novas"] == ["teste-pr-22"]


def test_desligado_nao_consulta_ao_abrir(api, monkeypatch):
    def nao_chamar():
        raise AssertionError("não deveria consultar o GitHub")

    monkeypatch.setattr(gh, "procurar", nao_chamar)
    api._cfg["atualizacao_automatica"] = False
    assert api.atualizacao_procurar() == {}


def test_erro_de_internet_so_aparece_quando_pedido(api, monkeypatch):
    def falha():
        raise gh.ErroDeAtualizacao("sem rede")

    monkeypatch.setattr(gh, "procurar", falha)
    assert api.atualizacao_procurar() == {}
    assert api.atualizacao_procurar(True) == {"erro": "sem rede"}


def test_preparar_confere_antes_de_comecar(api):
    assert "Procure" in api.atualizacao_preparar("v99.0.0", 64)["erro"]  # ainda não procurou
    api.atualizacao_procurar(True)
    assert "32 bits" in api.atualizacao_preparar("v99.0.0", 32)["erro"]  # só há o de 64


def test_preparar_recusa_64_bits_em_windows_de_32(api, monkeypatch):
    monkeypatch.setattr(troca, "windows_de_64_bits", lambda: False)
    api.atualizacao_procurar(True)
    assert "32 bits" in api.atualizacao_preparar("v99.0.0", 64)["erro"]


def test_resultado_da_troca_aparece_uma_vez(api):
    from omac import config

    (config.pasta_dados()).mkdir(parents=True, exist_ok=True)
    (config.pasta_dados() / att.ARQUIVO_RESULTADO).write_text(
        json.dumps({"de": "1.20.0", "para": "1.20.1", "ok": True}), encoding="utf-8")
    assert api.atualizacao_resultado() == {"de": "1.20.0", "para": "1.20.1", "ok": True}
    assert api.atualizacao_resultado() == {}


def test_abrir_a_pagina_de_download(api, monkeypatch):
    abertos = []
    monkeypatch.setattr(sistema, "abrir_link", abertos.append)
    api.atualizacao_abrir_pagina()
    assert abertos == [gh.PAGINA_RELEASES]


def test_preparar_recusa_versao_sem_sha256(api, monkeypatch):
    sem_soma = gh.VersaoNova("99.0.0", tag="v99.0.0", arquivos={64: gh.Arquivo("https://exemplo/a.zip", 10)})
    monkeypatch.setattr(gh, "procurar", lambda: sem_soma)
    api.atualizacao_procurar(True)
    assert "SHA-256" in api.atualizacao_preparar("v99.0.0", 64)["erro"]
    assert not api.atualizacao_progresso()  # não chegou a começar

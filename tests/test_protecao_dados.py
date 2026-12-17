"""1.20.2: proteção dos dados (revisão ChatGPT + Codex, dezembro de 2026).

Os testes marcados "ChatGPT" vêm do arquivo de testes da revisão dele (test_omac_integracao.py),
adaptados; os outros cobrem os casos que o Codex levantou no debate.
"""

import json
import zipfile
from pathlib import Path

import pytest

from omac import config
from omac.app import Api
from omac.backup import backup as bk
from omac.dados import armazem, esquema, migracoes


@pytest.fixture
def api(tmp_path, monkeypatch):
    base = tmp_path / "perfil"
    monkeypatch.setenv("APPDATA", str(base))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(base))
    monkeypatch.setattr(config, "pasta_dados", lambda: base / "OMAC")
    return Api()


def cadastrar(api, nome, **extra):
    return api.contatos_salvar({"nome": nome, **extra})["salvo"]["id"]


# --- Migração (achado 1) ----------------------------------------------------------------------


def test_chatgpt_primeira_reabertura_preserva_lembrete_sem_contato(api):
    api.salvar_config({"tema": "escuro"})
    item = api.lembretes_salvar_livre({"titulo": "Conferir material"})["salvo"]
    reaberto = Api()
    assert item["id"] in {x["id"] for x in reaberto.lembretes_livres()["em_aberto"]}


def test_config_atual_sozinha_nao_e_da_1_5(tmp_path):
    (tmp_path / esquema.CONFIG).write_text(json.dumps({"tema": "escuro", "inicio_cartoes": [{"id": "hoje"}]}))
    assert not migracoes.precisa_migrar(tmp_path)


@pytest.mark.parametrize("cfg", [{"lembrete_telefone": "61999990000"}, {"inicio_cartoes": [{"id": "contas"}]}])
def test_config_da_1_5_ainda_migra(tmp_path, cfg):
    (tmp_path / esquema.CONFIG).write_text(json.dumps(cfg))
    assert migracoes.precisa_migrar(tmp_path)


def test_dados_misturados_nao_migram_e_nada_e_apagado(tmp_path):
    (tmp_path / "whatsapp.json").write_text(json.dumps({"contatos": {}}))
    enviadas = {"versao": 1, "inicio": "2026-12-01", "enviadas": {"123": "2026-12-02"}}
    (tmp_path / esquema.NOTAS_ENVIADAS).write_text(json.dumps(enviadas))
    erro = migracoes.preparar(tmp_path)
    assert "misturados" in erro and esquema.NOTAS_ENVIADAS in erro
    assert json.loads((tmp_path / esquema.NOTAS_ENVIADAS).read_text()) == enviadas
    assert not (tmp_path / esquema.CONTATOS).exists()


# --- Gravação conjunta (achado 4) -------------------------------------------------------------


def test_chatgpt_falha_ao_gravar_contato_nao_deixa_tratamento_orfao(api, monkeypatch):
    original = armazem.salvar_json

    def gravar(caminho, dados):
        if caminho.name == esquema.CONTATOS:
            raise OSError("Falha de gravação simulada")
        return original(caminho, dados)

    with monkeypatch.context() as m:
        m.setattr(armazem, "salvar_json", gravar)
        resposta = api.contatos_salvar({"nome": "Paciente Teste", "orto": True, "valor": "250"})
    assert "erro" in resposta
    reaberto = Api()
    assert reaberto.contatos_listar()["contatos"] == []
    assert reaberto._armazem.ler(esquema.TRATAMENTOS)["tratamentos"] == []


def test_falha_no_replace_tambem_desfaz(api, monkeypatch):
    """O caso do Codex: o .tmp é criado, mas o Windows segura o arquivo de destino."""
    import os
    original = os.replace
    vivo = cadastrar(api, "Já Existia")

    def replace(origem, destino):
        if Path(destino).name == esquema.CONTATOS:
            raise PermissionError("arquivo em uso")
        return original(origem, destino)

    with monkeypatch.context() as m:
        m.setattr("omac.dados.arquivo.os.replace", replace)
        assert "erro" in api.contatos_salvar({"nome": "Novo", "orto": True, "valor": "250"})
    reaberto = Api()
    assert [c["id"] for c in reaberto.contatos_listar()["contatos"]] == [vivo]
    assert reaberto._armazem.ler(esquema.TRATAMENTOS)["tratamentos"] == []


def test_atendimento_e_contato_novo_gravam_juntos(api, monkeypatch):
    original = armazem.salvar_json

    def gravar(caminho, dados):
        if caminho.name == esquema.ATENDIMENTOS:
            raise OSError("disco cheio")
        return original(caminho, dados)

    with monkeypatch.context() as m:
        m.setattr(armazem, "salvar_json", gravar)
        r = api.atendimentos_salvar({"nome": "Paciente Novo", "data": "2026-12-10", "valor": "100"})
    assert "erro" in r
    assert Api().contatos_listar()["contatos"] == []


# --- Restaurar (achado 2) ---------------------------------------------------------------------


def preparar_copia(api, tmp_path):
    pasta = tmp_path / "copias"
    pasta.mkdir()
    pessoa = cadastrar(api, "Contato Teste", orto=True, valor="250")
    api.salvar_config({"backup_pasta": str(pasta)})
    return pessoa, Path(api.backup_agora()["arquivo"])


def _regravar(origem: Path, destino: Path, trocar: dict, tirar=(), manifesto=None):
    with zipfile.ZipFile(origem) as z, zipfile.ZipFile(destino, "w") as novo:
        for nome in z.namelist():
            if nome in tirar:
                continue
            conteudo = trocar.get(nome, z.read(nome))
            if nome == bk.MANIFESTO and manifesto:
                conteudo = json.dumps(manifesto(json.loads(conteudo)))
            novo.writestr(nome, conteudo)
    return destino


def test_chatgpt_zip_com_arquivo_declarado_ausente_preserva_base(api, tmp_path):
    pessoa, completo = preparar_copia(api, tmp_path)
    parcial = _regravar(completo, tmp_path / "incompleto.zip", {}, tirar=(esquema.CONTATOS,))
    resposta = api.backup_restaurar(str(parcial))
    assert "incompleto" in resposta.get("erro", "")
    assert pessoa in {c["id"] for c in Api().contatos_listar()["contatos"]}


@pytest.mark.parametrize("trocar, motivo", [
    ({esquema.CONTATOS: "{}"}, "formato"),
    ({esquema.CONTATOS: "não é json"}, "não abre"),
    ({esquema.CONTATOS: json.dumps({"versao": 1, "contatos": [{"nome": "Sem id"}]})}, "formato"),
    ({esquema.CONTATOS: json.dumps({"versao": 1, "contatos": []})}, "apontam para contatos"),
])
def test_zip_estragado_e_recusado_antes_de_mexer(api, tmp_path, trocar, motivo):
    pessoa, completo = preparar_copia(api, tmp_path)
    ruim = _regravar(completo, tmp_path / "ruim.zip", trocar)
    assert motivo in api.backup_restaurar(str(ruim)).get("erro", "")
    assert pessoa in {c["id"] for c in Api().contatos_listar()["contatos"]}


def test_manifesto_repetido_e_recusado(api, tmp_path):
    _, completo = preparar_copia(api, tmp_path)
    ruim = _regravar(completo, tmp_path / "ruim.zip", {},
                     manifesto=lambda m: {**m, "arquivos": [*m["arquivos"], esquema.CONTATOS]})
    assert "repete" in api.backup_restaurar(str(ruim)).get("erro", "")


def test_historico_de_contato_apagado_continua_valendo(api, tmp_path):
    pessoa, _ = preparar_copia(api, tmp_path)
    outra = cadastrar(api, "Vai Ser Apagada")
    api.mensagens_registrar({"tipo": "livre", "contato_id": outra, "texto": "Mensagem fictícia"})
    assert "apagado" in api.contatos_apagar(outra)
    novo = Path(api.backup_agora()["arquivo"])
    assert "erro" not in api.backup_restaurar(str(novo))


def test_restauracao_que_falha_no_meio_devolve_tudo(api, tmp_path, monkeypatch):
    pessoa, completo = preparar_copia(api, tmp_path)
    cadastrar(api, "Depois do Backup")
    antes = {n: (config.pasta_dados() / n).read_bytes() for n in (esquema.CONTATOS, esquema.TRATAMENTOS)}
    import os
    original, vezes = os.replace, []

    def replace(origem, destino):
        vezes.append(destino)
        if Path(destino).name == esquema.TRATAMENTOS:
            raise PermissionError("arquivo em uso")
        return original(origem, destino)

    with monkeypatch.context() as m:  # só este desvio (undo() desfaria também a pasta de dados de teste)
        m.setattr("omac.backup.backup.os.replace", replace)
        assert "devolvidos" in api.backup_restaurar(str(completo)).get("erro", "")
    for nome, conteudo in antes.items():
        assert (config.pasta_dados() / nome).read_bytes() == conteudo


def test_chatgpt_controle_restauracao_completa_recupera_contato(api, tmp_path):
    pessoa, completo = preparar_copia(api, tmp_path)
    api.contatos_salvar({"nome": "Contato Teste"}, pessoa)  # tira a ortodontia para poder apagar
    assert "apagado" in api.contatos_apagar(pessoa)
    assert "erro" not in api.backup_restaurar(str(completo))
    assert pessoa in {c["id"] for c in Api().contatos_listar()["contatos"]}


# --- Cópia antes de atualizar -----------------------------------------------------------------


def test_copia_antes_de_atualizar_nao_e_trocada_no_mesmo_dia(tmp_path):
    from datetime import datetime
    dados = tmp_path / "OMAC"
    dados.mkdir()
    (dados / esquema.CONTATOS).write_text(json.dumps({"versao": 1, "contatos": []}))
    (tmp_path / "antes").mkdir()
    manha = bk.fazer(dados, str(tmp_path / "antes"), datetime(2026, 12, 17, 9, 0, 0), com_hora=True)
    tarde = bk.fazer(dados, str(tmp_path / "antes"), datetime(2026, 12, 17, 15, 30, 0), com_hora=True)
    assert manha != tarde and manha.exists() and tarde.exists()
    assert bk.backups(tmp_path / "antes") == [tarde, manha]

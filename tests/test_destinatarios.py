"""1.21.0: destinatários e identificação (revisão ChatGPT + Codex, dezembro de 2026).

Os marcados "ChatGPT" vêm do arquivo de testes da revisão dele (test_omac_integracao.py)."""

from datetime import date
from types import SimpleNamespace

import pytest

from omac import config
from omac.app import Api
from omac.contatos import cpf


@pytest.fixture
def api(tmp_path, monkeypatch):
    base = tmp_path / "perfil"
    monkeypatch.setenv("APPDATA", str(base))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(base))
    monkeypatch.setattr(config, "pasta_dados", lambda: base / "OMAC")
    return Api()


def cadastrar(api, nome):
    return api.contatos_salvar({"nome": nome})["salvo"]["id"]


# --- 3: destinatário apagado ------------------------------------------------------------------


def test_chatgpt_exclusao_nao_redireciona_lembrete_individual(api):
    geral = cadastrar(api, "Contato Geral")
    escolhido = cadastrar(api, "Contato Individual")
    api.lembretes_definir_destinatario("Contato Geral")
    item = api.lembretes_salvar_livre({"titulo": "Exemplo", "destinatario": "Contato Individual"})["salvo"]
    assert api.lembretes_preparar_livre(item["id"])["contato_id"] == escolhido
    assert "apagado" in api.contatos_apagar(escolhido)
    previa = api.lembretes_preparar_livre(item["id"])
    assert previa.get("contato_id") != geral and "apagado" in previa["erro"]
    assert "apagado" in api.lembretes_enviar("texto", escolhido)["erro"]
    tela = next(x for x in api.lembretes_livres()["em_aberto"] if x["id"] == item["id"])
    assert tela["destinatario_apagado"] and tela["destinatario_nome"] == ""


def test_chatgpt_controle_lembrete_sem_escolha_usa_destinatario_padrao(api):
    geral = cadastrar(api, "Contato Geral")
    api.lembretes_definir_destinatario("Contato Geral")
    item = api.lembretes_salvar_livre({"titulo": "Exemplo"})["salvo"]
    assert api.lembretes_preparar_livre(item["id"])["contato_id"] == geral
    tela = next(x for x in api.lembretes_livres()["em_aberto"] if x["id"] == item["id"])
    assert not tela["destinatario_apagado"]


def test_escolher_de_novo_resolve(api):
    cadastrar(api, "Contato Geral")
    escolhido = cadastrar(api, "Contato Individual")
    item = api.lembretes_salvar_livre({"titulo": "Exemplo", "destinatario": "Contato Individual"})["salvo"]
    api.contatos_apagar(escolhido)
    api.lembretes_salvar_livre({"titulo": "Exemplo", "destinatario": "Contato Geral"}, item["id"])
    assert "erro" not in api.lembretes_preparar_livre(item["id"])


# --- 6: juntar contatos leva o histórico ------------------------------------------------------


def test_chatgpt_fusao_preserva_historico_do_paciente_e_do_destinatario(api):
    manter = cadastrar(api, "Ana Exemplo")
    antigo = cadastrar(api, "Anna Exemplo")
    outro = cadastrar(api, "Outro Exemplo")
    for destino, paciente in [(antigo, outro), (outro, antigo)]:
        r = api.mensagens_registrar({"tipo": "livre", "contato_id": destino,
                                     "paciente_id": paciente, "texto": "Teste fictício"})
        assert "registro" in r
    assert len(api.contatos_ficha(antigo)["mensagens"]) == 2
    assert "juntados" in api.contatos_juntar(manter, antigo)
    reaberto = Api()
    assert len(reaberto.contatos_ficha(manter)["mensagens"]) == 2
    for item in reaberto.mensagens_historico()["itens"]:
        assert antigo not in (item["contato_id"], item["paciente_id"])


# --- C: nota com número repetido -----------------------------------------------------------------


def test_nota_com_numero_repetido_nao_e_enviada(api, monkeypatch):
    notas = [SimpleNamespace(numero=7, arquivo="NFS-e Nº 7 - Ana.pdf"), SimpleNamespace(numero=7, arquivo="NFS-e Nº 7 - Bia.pdf"),
             SimpleNamespace(numero=8, arquivo="NFS-e Nº 8 - Caio.pdf")]
    monkeypatch.setattr(api._servico_notas, "atual", lambda: SimpleNamespace(notas=notas))
    with pytest.raises(ValueError, match="mais de um arquivo"):
        api._nota(7)
    assert api._nota(8).arquivo.endswith("Caio.pdf")


# --- D: CPF de homônimos ---------------------------------------------------------------------------


def _nota(numero, tomador, cpf_tomador, dia):
    return SimpleNamespace(numero=numero, tomador=tomador, cpf_tomador=cpf_tomador, emissao=date(2026, 12, dia),
                           paciente=tomador, dependente=False, cancelada=False, responsavel="",
                           arquivo=f"NFS-e Nº {numero} - {tomador}.pdf")


def test_nomes_iguais_com_cpfs_diferentes_nao_sugerem():
    a, b = "52998224725", "11144477735"
    assert cpf.confere(a) and cpf.confere(b)
    assert cpf.sugestao("José Silva", [_nota(1, "José Silva", a, 1), _nota(2, "Jose Silva", b, 2)]) is None
    assert cpf.sugestao("José Silva", [_nota(1, "José Silva", a, 1), _nota(2, "José Silva", a, 2)])["numero"] == 2


# --- Homônimos: o atendimento alterado fica com o mesmo contato ------------------------------------


def test_alterar_atendimento_mantem_o_contato_escolhido(api):
    r = api.atendimentos_salvar({"nome": "Paciente Exemplo", "data": "2026-12-01", "valor": "100"})
    salvo = next(a for a in r["atendimentos"] if a["nome"] == "Paciente Exemplo")
    contato = salvo["contato_id"]
    # A tela manda o contato de antes; com o mesmo nome, ele vale.
    r = api.atendimentos_salvar({"nome": "Paciente Exemplo", "contato_id": contato, "data": "2026-12-01",
                                 "valor": "120"}, salvo["id"])
    assert next(a for a in r["atendimentos"] if a["id"] == salvo["id"])["contato_id"] == contato
    # Trocar o nome troca o paciente (o id de antes é ignorado).
    r = api.atendimentos_salvar({"nome": "Outra Pessoa", "contato_id": contato, "data": "2026-12-01",
                                 "valor": "120"}, salvo["id"])
    assert next(a for a in r["atendimentos"] if a["id"] == salvo["id"])["contato_id"] != contato

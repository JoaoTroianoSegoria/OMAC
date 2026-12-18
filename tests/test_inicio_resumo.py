import json
from datetime import date
from decimal import Decimal

import pytest

from omac import config, sistema
from omac.app import Api
from omac.dados import esquema
from omac.inicio import registro
from omac.tratamentos import orto as pc
from omac.notas.leitor import Nota
from omac.resumo import ano as resumo
from tests.fabrica import criar_pasta_exemplo

NOV = date(2026, 11, 13)


def _paciente(**campos):
    return pc.completar({"id": "p", "contato_id": "c", "criado_em": "2026-08-10", **campos})


# --- Atendido e histórico ------------------------------------------------------------------


def test_situacao_no_mes():
    p = _paciente(atendidos={"2026-09": "2026-09-05", "2026-11": "2026-11-03"})
    assert pc.situacao_no_mes(p, 2026, 7, NOV) == pc.FORA  # antes do cadastro
    assert pc.situacao_no_mes(p, 2026, 8, NOV) == pc.NAO_VEIO
    assert pc.situacao_no_mes(p, 2026, 9, NOV) == pc.VEIO
    assert pc.situacao_no_mes(p, 2026, 10, NOV) == pc.NAO_VEIO
    assert pc.situacao_no_mes(p, 2026, 11, NOV) == pc.VEIO
    assert pc.situacao_no_mes(p, 2026, 12, NOV) == pc.FORA  # ainda não chegou
    assert pc.situacao_no_mes(_paciente(), 2026, 11, NOV) == pc.FALTA_VIR


def test_mes_marcado_antes_do_cadastro_estende_o_historico():
    p = _paciente(atendidos={"2026-06": "2026-11-13"})
    assert pc.situacao_no_mes(p, 2026, 6, NOV) == pc.VEIO
    assert pc.situacao_no_mes(p, 2026, 7, NOV) == pc.NAO_VEIO


def test_alta_atual_e_alta_que_acabou_aparecem_como_alta():
    p = _paciente(alta_inicio="2026-09-15", alta_fim="2026-12-01")
    assert pc.situacao_no_mes(p, 2026, 8, NOV) == pc.NAO_VEIO
    assert pc.situacao_no_mes(p, 2026, 9, NOV) == pc.DE_ALTA
    assert pc.situacao_no_mes(p, 2026, 11, NOV) == pc.DE_ALTA
    pc.voltar_ao_tratamento(p)
    assert p["altas"] == [{"inicio": "2026-09-15", "fim": "2026-12-01"}]
    assert pc.situacao_no_mes(p, 2026, 10, NOV) == pc.DE_ALTA
    # Quem veio no mês da alta aparece como "veio".
    pc.marcar_atendido(p, "2026-09", True, NOV)
    assert pc.situacao_no_mes(p, 2026, 9, NOV) == pc.VEIO


def test_mudar_de_alta_para_finalizado_guarda_a_alta():
    pacientes = []
    p = pc.salvar(pacientes, "c", {"situacao": "alta", "alta_inicio": "2026-09-01",
                                   "alta_fim": "2026-10-01"}, date(2026, 8, 1))
    pc.salvar(pacientes, "c", {"situacao": "finalizado"}, date(2026, 10, 20))
    assert p["altas"] == [{"inicio": "2026-09-01", "fim": "2026-10-01"}]
    assert pc.situacao_no_mes(p, 2026, 9, NOV) == pc.DE_ALTA
    assert pc.situacao_no_mes(p, 2026, 11, NOV) == pc.TERMINOU  # depois de finalizar


def test_finalizado_nao_conta_mais_como_nao_veio():
    """2.0.0: o mês em que finalizou virava "não veio" quando o paciente não tinha ido nele."""
    p = _paciente(atendidos={"2026-09": "2026-09-05"}, finalizado_em="2026-10-20")
    assert pc.situacao_no_mes(p, 2026, 8, NOV) == pc.NAO_VEIO
    assert pc.situacao_no_mes(p, 2026, 10, NOV) == pc.TERMINOU
    assert pc.situacao_no_mes(p, 2026, 11, NOV) == pc.TERMINOU
    assert pc.situacao_no_mes(p, 2026, 12, NOV) == pc.FORA  # ainda não chegou
    h = pc.historico_do_paciente(p, NOV)
    assert [(m["mes"], m["situacao"]) for m in h["meses"]] == [
        (10, pc.TERMINOU), (9, pc.VEIO), (8, pc.NAO_VEIO)]  # para no mês em que terminou
    assert (h["veio"], h["esperados"], h["finalizado_em"]) == (1, 2, "2026-10-20")


def test_veio_no_mes_em_que_finalizou_continua_veio():
    p = _paciente(atendidos={"2026-11": "2026-11-03"}, finalizado_em="2026-11-03")
    assert pc.situacao_no_mes(p, 2026, 11, NOV) == pc.VEIO


def test_nao_marca_mes_que_nao_chegou():
    with pytest.raises(pc.PacienteInvalido, match="não chegou"):
        pc.marcar_atendido(_paciente(), "2026-12", True, NOV)


def test_historico_do_paciente_conta_so_meses_fechados_ou_marcados():
    p = _paciente(atendidos={"2026-09": "x", "2026-10": "x"})
    h = pc.historico_do_paciente(p, NOV)
    assert [(m["mes"], m["situacao"]) for m in h["meses"]] == [
        (11, pc.FALTA_VIR), (10, pc.VEIO), (9, pc.VEIO), (8, pc.NAO_VEIO)]
    assert (h["veio"], h["esperados"]) == (2, 3)


def test_meses_ate_vira_o_ano():
    assert pc.meses_ate(2027, 2, 4) == [(2026, 11), (2026, 12), (2027, 1), (2027, 2)]


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "cfg"))
    monkeypatch.setattr(sistema, "abrir_link", lambda u: None)
    return Api()


def test_api_atendido_e_historico(api):
    api.contatos_salvar({"nome": "Ana", "orto": True})
    r = api.tratamentos_listar()
    pid = r["ativos"][0]["id"]
    assert r["ativos"][0]["atendido"] is False
    mes = date.today().isoformat()[:7]
    r = api.tratamentos_marcar_atendido(pid, mes, True)
    assert r["ativos"][0]["atendido"] is True
    h = api.tratamentos_historico(date.today().year, date.today().month, 3)
    assert len(h["meses"]) == 3 and h["meses"][-1]["veio"] == 1
    assert h["pacientes"][0]["meses"][-1] == pc.VEIO
    hp = api.tratamentos_historico_paciente(pid)
    assert hp["nome"] == "Ana" and hp["veio"] == 1
    assert "erro" in api.tratamentos_marcar_atendido(pid, "2999-01", True)


def test_historico_do_mes_com_finalizado(api, monkeypatch):
    class Hoje(date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 18)
    monkeypatch.setattr("omac.tratamentos.api.date", Hoje)
    monkeypatch.setattr("omac.contatos.api.date", Hoje)
    api.contatos_salvar({"nome": "Ana", "orto": True})
    caio = api.contatos_salvar({"nome": "Caio", "orto": True})["salvo"]["id"]
    api.contatos_salvar({"nome": "Caio", "orto": True, "situacao": "finalizado", "finalizado_em": "2026-12-10"}, caio)
    ana, pac = api.tratamentos_historico(2026, 12, 6)["pacientes"]
    assert (ana["meses"][-1], ana["finalizado_em"]) == ("falta_vir", "")
    assert (pac["meses"][-1], pac["finalizado_em"]) == ("finalizado", "2026-12-10")
    r = api.tratamentos_historico(2026, 12, 6)
    assert r["meses"][-1]["esperados"] == 1  # só a Ana é esperada
    api.tratamentos_marcar_atendido(ana["id"], "2026-12", True)
    r = api.tratamentos_historico(2026, 12, 6)
    assert r["pacientes"][0]["dia"] == "2026-12-18" and r["contagem"] == [[2026, 12, 1]]


def test_historico_deixa_de_fora_quem_nao_era_paciente_no_periodo(api):
    api.contatos_salvar({"nome": "Ana", "orto": True})
    assert api.tratamentos_historico(2020, 6, 6)["pacientes"] == []


# --- Resumo do ano ----------------------------------------------------------------------


def _nota(numero, valor, competencia):
    return Nota(numero, "X", Decimal(valor), competencia, competencia, f"{numero}.pdf")


def test_resumo_mes_sem_nota_fica_em_branco_e_o_atual_nao_entra_na_media():
    notas = [_nota(1, "100", date(2026, 9, 5)), _nota(2, "300", date(2026, 10, 5)),
             _nota(3, "50", date(2026, 11, 2)), _nota(4, "999", date(2025, 10, 1))]
    r = resumo.montar(2026, NOV, notas, {10: (40000, 15000)}, {11: {"recebido_centavos": 500, "pendente_centavos": 100, "qtd": 2}})
    meses = {m["mes"]: m for m in r["meses"]}
    assert meses[8]["faturamento_centavos"] is None and meses[9]["faturamento_centavos"] == 10000
    assert r["faturamento_centavos"] == 45000  # o ano todo, com o mês atual
    assert r["media_centavos"] == 20000 and r["meses_na_media"] == 2  # setembro e outubro
    assert (r["melhor"], r["pior"]) == (10, 9)
    assert r["sem_notas"] == [1, 2, 3, 4, 5, 6, 7, 8]  # novembro ainda pode ganhar notas
    assert meses[10]["entradas_centavos"] == 40000 and meses[9]["entradas_centavos"] is None
    assert meses[11]["recebido_centavos"] == 500
    assert r["comparacao"] == {"mes": 10, "anterior": 9, "variacao": 200.0}


def test_resumo_sem_pasta_de_notas():
    r = resumo.montar(2026, NOV, None, None, {})
    assert r["notas_lidas"] is False and r["sem_notas"] == [] and r["faturamento_centavos"] is None


def test_resumo_de_ano_que_passou_conta_os_12_meses():
    r = resumo.montar(2025, NOV, [_nota(1, "10", date(2025, 12, 1))], None, {})
    assert r["sem_notas"] == list(range(1, 12)) and r["meses_na_media"] == 1


def test_api_resumo_com_a_pasta_de_exemplo(api, tmp_path):
    pasta = criar_pasta_exemplo(tmp_path / "NFS-e 2026")
    api._cfg.update(pasta_notas=str(pasta), pasta_extratos=str(pasta / "Extratos"))
    api.atendimentos_salvar({"nome": "Ana", "data": "2026-10-05", "valor": "100"})
    r = api.resumo_ano(2026)
    out = r["meses"][9]
    assert out["notas"] > 0 and out["faturamento_centavos"] > 0 and out["entradas_centavos"] is not None
    assert out["pendente_centavos"] == 10000
    assert 2026 in r["anos"]


# --- Início --------------------------------------------------------------------------------


WIDGETS = ["atendimentos", "hoje", "lembretes", "tratamentos", "relatorio", "contatos", "resumo", "modelos"]


def test_registro_tem_os_widgets_da_1_6(api):
    assert [w.id for w in registro.em_ordem()] == WIDGETS
    for w in registro.em_ordem():
        assert callable(getattr(api, w.metodo)), w


def test_api_painel_tem_todos_os_widgets_mesmo_sem_pastas(api):
    r = api.inicio_painel()
    for nome in WIDGETS:
        assert nome in r["widgets"] and "erro" not in r["widgets"][nome], (nome, r["widgets"][nome])
    assert r["widgets"]["lembretes"]["notas_enviar"] == {"sem_pasta": True}
    assert [c["id"] for c in r["cartoes"]] == WIDGETS
    assert r["titulos"]["relatorio"] == "Relatório mensal"
    assert r["data"] == date.today().isoformat()


def test_api_painel_nao_calcula_os_escondidos(api, monkeypatch):
    """1.11.0: escondido não é calculado, salvo o que o "Hoje" usa; o Personalizar pede todos."""
    chamados = []
    original = type(api)._widget_resumo
    monkeypatch.setattr(type(api), "_widget_resumo", lambda self, hoje: chamados.append(1) or original(self, hoje))
    escondidos = {"resumo", "modelos", "contatos"}
    api._cfg.update(inicio_cartoes=[{"id": w, "visivel": w not in escondidos, "largo": False} for w in WIDGETS])
    r = api.inicio_painel()
    assert "resumo" not in r["widgets"] and "modelos" not in r["widgets"] and not chamados
    assert "contatos" in r["widgets"]  # o "Hoje" mostra os contatos para conferir
    assert set(api.inicio_painel(True)["widgets"]) == set(WIDGETS) and chamados

    # Sem o "Hoje" na tela, o escondido dele também não é calculado.
    api._cfg.update(inicio_cartoes=[{"id": w, "visivel": w == "relatorio", "largo": False} for w in WIDGETS])
    assert set(api.inicio_painel()["widgets"]) == {"relatorio"}


def test_api_painel_um_widget_com_erro_nao_derruba_os_outros(api, monkeypatch):
    monkeypatch.setattr(type(api), "_widget_tratamentos", lambda self, hoje: 1 / 0)
    r = api.inicio_painel()["widgets"]
    assert "erro" in r["tratamentos"] and "erro" not in r["lembretes"]


def test_api_painel_pendencias(api):
    caminho = config.pasta_dados() / esquema.LEMBRETES
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps({"versao": 1, "contas": [
        {"nome": "Luz", "dia": 1, "criada_em": "2020-01-01", "pagas": {}}]}), encoding="utf-8")
    r = api.inicio_painel()["widgets"]
    assert r["lembretes"]["nao_pagas_mes_passado"] == ["Luz"]
    assert r["lembretes"]["abertas"][0]["nome"] == "Luz"


def test_api_painel_avisa_do_backup(api):
    assert api.inicio_painel()["widgets"]["hoje"]["backup"]["atrasado"] is True
    api._cfg.update(backup_ultimo=f"{date.today().isoformat()}T10:00:00")
    assert api._widget_hoje(date.today())["backup"] == {"pasta": False, "automatico": False, "dias": 0,
                                                         "erro": "", "arquivos_erro": "", "atrasado": False}


def test_widgets_seguem_a_escolha_da_pessoa():
    padrao = registro.cartoes(config.normalizar({})["inicio_cartoes"])
    assert [c["id"] for c in padrao] == WIDGETS
    escolhidos = registro.cartoes(config.normalizar({"inicio_cartoes": [
        {"id": "resumo", "visivel": False, "largo": False}, {"id": "nao_existe"}, {"id": "resumo"}, "lixo",
    ]})["inicio_cartoes"])
    assert escolhidos[0] == {"id": "resumo", "visivel": False, "largo": False}
    # O que não existe some; os que faltaram entram no fim, na ordem padrão.
    assert [c["id"] for c in escolhidos] == ["resumo", *(w for w in WIDGETS if w != "resumo")]
    assert config.normalizar({"abrir_em": "x"})["abrir_em"] == "inicio"

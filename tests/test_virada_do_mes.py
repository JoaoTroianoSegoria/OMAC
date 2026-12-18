"""1.16.0: na virada do mês, o atendimento pendente (não pago, ou pago sem a nota) passa para a
lista do mês atual; resolvido, ele fica no mês de referência (o do pagamento, se pagou depois)."""

from datetime import date

import pytest

from omac import sistema
from omac.app import Api
from omac.atendimentos import ficha as fc
from omac.nucleo import ApiBase
from tests.fabrica import criar_nota, nome_arquivo


def _a(data="2026-11-10", pago_em="", nota=""):
    return fc.completar({"id": "x", "contato_id": "c", "data": data, "pago_em": pago_em, "nota": nota})


@pytest.mark.parametrize("atendimento, nota, sabe, mes, motivo", [
    # Não pago: vai passando de mês em mês até pagar.
    (_a(), fc.FALTA, True, "2026-12", fc.PENDENTE_NAO_PAGO),
    (_a(data="2026-09-03"), fc.FALTA, True, "2026-12", fc.PENDENTE_NAO_PAGO),
    # Pago no mês, sem a nota: vem junto; com a nota (ou "não precisa"), fica no mês dele.
    (_a(pago_em="2026-11-12"), fc.FALTA, True, "2026-12", fc.PENDENTE_SEM_NOTA),
    (_a(pago_em="2026-11-12"), fc.NOTA_OK, True, "2026-11", ""),
    (_a(pago_em="2026-11-12", nota=fc.NOTA_NAO_PRECISA), fc.NOTA_NAO_PRECISA, True, "2026-11", ""),
    # Pagou em dezembro: o mês de referência passa a ser dezembro.
    (_a(pago_em="2026-12-02"), fc.NOTA_OK, True, "2026-12", fc.PAGO_DEPOIS),
    # Pasta sem as notas desse ano: a nota achada sozinha não dá para saber (não puxa o ano todo)…
    (_a(pago_em="2026-11-12"), fc.FALTA, False, "2026-11", ""),
    # …mas a marcada à mão como "falta" conta.
    (_a(pago_em="2026-11-12", nota=fc.NOTA_FALTA), fc.FALTA, False, "2026-12", fc.PENDENTE_SEM_NOTA),
])
def test_mes_na_ficha(atendimento, nota, sabe, mes, motivo):
    hoje = date(2026, 12, 3)
    pendente = fc.pendencia(atendimento, nota, sabe)
    assert fc.mes_na_ficha(atendimento, pendente, hoje) == mes
    assert fc.de_outro_mes(atendimento, pendente, mes) == motivo


def test_pendente_do_mes_atual_fica_nele():
    hoje = date(2026, 11, 20)
    a = _a()
    assert fc.mes_na_ficha(a, fc.pendencia(a, fc.FALTA), hoje) == "2026-11"
    assert fc.de_outro_mes(a, fc.pendencia(a, fc.FALTA), "2026-11") == ""


# --- Pela API, com a pasta das notas e o dia mudando ---------------------------------------


class Relogio:
    dia = date(2026, 11, 20)


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "cfg"))
    monkeypatch.setattr(sistema, "abrir_link", lambda u: None)
    Relogio.dia = date(2026, 11, 20)
    monkeypatch.setattr(ApiBase, "_hoje", lambda self: Relogio.dia)
    api = Api()
    pasta = tmp_path / "NFS-e 2026"
    pasta.mkdir()
    # Uma nota de outro paciente: a pasta tem notas de 2026, então dá para saber quem está sem nota.
    criar_nota(pasta / nome_arquivo(500, "OUTRA PESSOA", date(2026, 11, 2)), 500, date(2026, 11, 2),
               date(2026, 11, 2), "90.00", tomador="OUTRA PESSOA")
    api._cfg["pasta_notas"] = str(pasta)
    api._pasta = pasta
    return api


def _salvar(api, nome, **campos):
    r = api.atendimentos_salvar({"nome": nome, "data": "2026-11-10", "valor": "200", **campos})
    assert "erro" not in r, r
    return next(a for a in r["atendimentos"] if a["nome"] == nome)


def _nomes(r):
    return [a["nome"] for a in r["atendimentos"]]


def test_virada_leva_os_pendentes_para_o_mes_atual(api):
    _salvar(api, "Ana Pendente")  # não pagou
    _salvar(api, "Bia Semnota", pago=True, forma="pix_pj")  # pagou, falta a nota
    _salvar(api, "Caio Resolvido", pago=True, forma="dinheiro", nota="nao_precisa")
    assert _nomes(api.atendimentos_listar(2026, 11)) == ["Ana Pendente", "Bia Semnota", "Caio Resolvido"]

    Relogio.dia = date(2026, 12, 3)
    nov = api.atendimentos_listar(2026, 11)
    assert _nomes(nov) == ["Caio Resolvido"]
    assert nov["foram_para"] == [{"ano": 2026, "mes": 12, "qtd": 2}]
    dez = api.atendimentos_listar(2026, 12)
    assert _nomes(dez) == ["Ana Pendente", "Bia Semnota"]
    assert [a["de_outro_mes"] for a in dez["atendimentos"]] == [fc.PENDENTE_NAO_PAGO, fc.PENDENTE_SEM_NOTA]
    assert dez["totais"]["nao_pago_centavos"] == 20000 and dez["totais"]["sem_nota"] == 2
    assert dez["meses"] == [(2026, 11, 1), (2026, 12, 2)]
    assert dez["listas"][0]["qtd"] == 2
    # O widget do Início soma os pendentes no mês.
    assert api._widget_atendimentos(Relogio.dia)["qtd"] == 2

    # E continua passando na próxima virada.
    Relogio.dia = date(2027, 1, 5)
    assert _nomes(api.atendimentos_listar(2027, 1)) == ["Ana Pendente", "Bia Semnota"]
    assert _nomes(api.atendimentos_listar(2026, 12)) == []


def test_pagou_no_mes_seguinte_fica_nele(api):
    ana = _salvar(api, "Ana Pendente", nota="nao_precisa")
    Relogio.dia = date(2026, 12, 3)
    r = api.atendimentos_marcar_pago(ana["id"], True, 2026, 12)
    assert "saiu" not in r and _nomes(r) == ["Ana Pendente"]
    assert r["atendimentos"][0]["de_outro_mes"] == fc.PAGO_DEPOIS
    # Mesmo depois de mais uma virada, ele fica em dezembro (pagou lá).
    Relogio.dia = date(2027, 1, 5)
    assert _nomes(api.atendimentos_listar(2026, 12)) == ["Ana Pendente"]
    assert _nomes(api.atendimentos_listar(2027, 1)) == []


def test_inicio_soma_so_os_dias_do_mes_e_separa_a_virada(api):
    _salvar(api, "Ana Atrasada")
    _salvar(api, "Bia Semnota", pago=True)
    Relogio.dia = date(2026, 12, 15)
    _salvar(api, "Caio Exemplo", pago=True, nota="ok")  # de novembro, pagou em dezembro
    _salvar(api, "Davi Exemplo", data="2026-12-01", valor="20,50", pago=True)
    _salvar(api, "Eva Exemplo", data="2026-12-01", valor="10,01", pago=True)
    _salvar(api, "Fabi Exemplo", data="2026-12-10", valor="31,10")
    _salvar(api, "Gabi Exemplo", data="2026-12-15", valor="15", pago=True)

    ficha = api.atendimentos_listar(2026, 12)
    assert ficha["totais"]["recebido_centavos"] == 44551
    widget = api._widget_atendimentos(Relogio.dia)
    assert widget["qtd"] == 7
    assert widget["recebido_centavos"] == 44551  # o mesmo número da tela Atendimentos
    assert widget["sem_nota"] == ficha["totais"]["sem_nota"]
    assert widget["nao_pago_centavos"] == 20000
    dias = widget["dias"]
    assert dias[0] == {"dia": "2026-12-01", "pago": 3051, "falta": 0, "qtd": 2}
    assert dias[9] == {"dia": "2026-12-10", "pago": 0, "falta": 3110, "qtd": 1}
    assert sum(d["qtd"] for d in dias) == 4
    assert sum(d["pago"] for d in dias) == 4551  # sem o que é de novembro
    assert sum(d["falta"] for d in dias) == widget["a_receber_centavos"] == 3110


def test_nota_emitida_volta_para_o_mes_dele(api):
    bia = _salvar(api, "Bia Semnota", pago=True, forma="pix_pj")
    Relogio.dia = date(2026, 12, 3)
    assert _nomes(api.atendimentos_listar(2026, 12)) == ["Bia Semnota"]

    # Marcada à mão como emitida, vista de dezembro: a tela fica em dezembro e diz para onde foi.
    r = api.atendimentos_salvar({"nome": "Bia Semnota", "data": "2026-11-10", "valor": "200", "forma": "pix_pj",
                                 "pago": True, "nota": "ok", "vendo": "2026-12"}, bia["id"])
    assert (r["ano"], r["mes"]) == (2026, 12) and _nomes(r) == []
    assert r["saiu"] == {"nome": "Bia Semnota", "ano": 2026, "mes": 11}
    assert _nomes(api.atendimentos_listar(2026, 11)) == ["Bia Semnota"]


def test_nota_achada_na_pasta_tambem_faz_voltar(api):
    _salvar(api, "Bia Semnota", pago=True, forma="pix_pj")
    Relogio.dia = date(2026, 12, 3)
    assert _nomes(api.atendimentos_listar(2026, 12)) == ["Bia Semnota"]
    # A nota sai em dezembro, com a competência do atendimento (novembro).
    criar_nota(api._pasta / nome_arquivo(501, "BIA SEMNOTA", date(2026, 12, 3), date(2026, 11, 10)), 501,
               date(2026, 11, 10), date(2026, 12, 3), "200.00", tomador="BIA SEMNOTA")
    assert api.notas_conferir()["mudou"]
    api.notas_do_mes(2026, 12)  # a tela relê a pasta quando ela muda
    assert _nomes(api.atendimentos_listar(2026, 12)) == []
    [b] = api.atendimentos_listar(2026, 11)["atendimentos"]
    assert b["nota_situacao"] == fc.NOTA_OK and b["de_outro_mes"] == ""


def test_desmarcar_o_pago_num_mes_passado_manda_para_o_atual(api):
    caio = _salvar(api, "Caio Resolvido", pago=True, forma="dinheiro", nota="nao_precisa")
    Relogio.dia = date(2026, 12, 3)
    r = api.atendimentos_marcar_pago(caio["id"], False, 2026, 11)
    assert _nomes(r) == [] and r["saiu"] == {"nome": "Caio Resolvido", "ano": 2026, "mes": 12}


def test_novo_atendimento_de_mes_passado_nao_pago_aparece_no_atual(api):
    Relogio.dia = date(2026, 12, 3)
    r = api.atendimentos_salvar({"nome": "Davi Atrasado", "data": "2026-11-28", "valor": "100", "vendo": "2026-12"})
    assert (r["ano"], r["mes"]) == (2026, 12) and _nomes(r) == ["Davi Atrasado"] and "saiu" not in r


def test_cada_um_fica_na_sua_lista(api):
    sp = api.atendimentos_lista_criar("São Paulo", 2026, 11)["lista_id"]
    _salvar(api, "Ana Pendente")
    _salvar(api, "Eva Paulista", lista_id=sp)
    Relogio.dia = date(2026, 12, 3)
    r = api.atendimentos_listar(2026, 12, sp)
    assert _nomes(r) == ["Eva Paulista"]
    assert [x["qtd"] for x in r["listas"]] == [1, 1]

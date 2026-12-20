"""1.18.0: pedir avaliação no Google, histórico das mensagens, aba Mensagens e lembretes que terminam."""

from datetime import date, datetime, timedelta
from urllib.parse import unquote

import pytest

from omac import sistema
from omac.app import Api
from omac.dados import esquema
from omac.lembretes import livres as lv
from omac.mensagens import avulsas as av
from omac.mensagens import historico as hs
from omac.nucleo import ApiBase
from omac.whatsapp import catalogo as cat

HOJE = date(2026, 12, 3)
TEL = "5561900000000"
LINK = "https://g.page/r/CTC286ACHeexEAI/review"


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "cfg"))
    abertos = []
    monkeypatch.setattr(sistema, "abrir_link", abertos.append)
    monkeypatch.setattr(ApiBase, "_hoje", lambda self: HOJE)
    a = Api()
    a.abertos = abertos
    a._cfg.update(assistente_nome="", lembrete_fechamento_dia=0)
    return a


def _familia(api):
    """Lucas (sem telefone) com a mãe Fernanda; Ana sozinha."""
    api.contatos_salvar({"nome": "Fernanda Costa", "telefone": "(61) 90000-0000"})
    fernanda = next(c for c in api.contatos_listar()["contatos"] if c["nome"] == "Fernanda Costa")
    api.contatos_salvar({"nome": "Lucas Costa Ribeiro", "telefone": "",
                         "responsaveis": [{"contato_id": fernanda["id"], "papel": "mae"}]})
    api.contatos_salvar({"nome": "Ana Souza", "telefone": "(61) 98888-7777"})
    por_nome = {c["nome"]: c["id"] for c in api.contatos_listar()["contatos"]}
    return por_nome["Lucas Costa Ribeiro"], por_nome["Fernanda Costa"], por_nome["Ana Souza"]


def _atendimento_pago(api, nome="Ana Souza"):
    r = api.atendimentos_salvar({"nome": nome, "tratamento": "Limpeza", "data": "2026-12-01", "valor": "150,00",
                                 "forma": "pix_pj"})
    a = next(x for x in r["atendimentos"] if x["nome"] == nome)
    api.atendimentos_marcar_pago(a["id"], True, 2026, 12, "", "2026-12-01")
    return a["id"]


# --- A mensagem de avaliação -----------------------------------------------------------------


def test_avaliacao_padrao_e_o_texto_do_joao():
    texto = cat.avaliacao({}, "ANA SOUZA", "", "ANA SOUZA")
    assert texto.startswith("Olá, Ana. Tudo bem?\n\nQueria te pedir um favor")
    assert texto.endswith(LINK)
    resp = cat.avaliacao({"assistente_nome": "Exemplo"}, "FERNANDA COSTA", "mãe", "LUCAS COSTA RIBEIRO")
    assert resp.startswith("*Assistente Exemplo:* Olá, Fernanda. Tudo bem?")


def test_avaliacao_nas_configuracoes_e_editavel(api):
    grupos = {g["nome"]: g for g in api.mensagens_modelos()["grupos"]}
    tipos = [m["tipo"] for m in grupos["Atendimentos"]["mensagens"]]
    assert tipos == ["cobranca", "avaliacao"]
    previa = api.mensagens_previa("avaliacao", "responsavel", cat.POR_CHAVE["avaliacao"].padroes["responsavel"])
    assert "Olá, Fernanda" in previa["texto"] and previa["desconhecidas"] == []
    assert "erro" in api.mensagens_salvar("avaliacao", "paciente", "Oi [valor]")  # sem valor nesta mensagem
    api.mensagens_salvar("avaliacao", "paciente", "Oi [primeiro-nome-do-paciente], avalie: link")
    assert cat.avaliacao(api._cfg, "Ana Souza", "", "Ana Souza") == "Oi Ana, avalie: link"


# --- Histórico ---------------------------------------------------------------------------------


def test_registrar_valida_e_guarda_dia_e_hora():
    lista = []
    with pytest.raises(hs.RegistroInvalido):
        hs.registrar(lista, {"tipo": "inventado", "contato_id": "a"}, datetime(2026, 12, 3, 9, 5))
    with pytest.raises(hs.RegistroInvalido):
        hs.registrar(lista, {"tipo": "avaliacao", "contato_id": ""}, datetime(2026, 12, 3, 9, 5))
    item = hs.registrar(lista, {"tipo": "livre", "contato_id": "a", "texto": " oi \r\n"}, datetime(2026, 12, 3, 9, 5))
    assert (item["data"], item["hora"], item["texto"], item["paciente_id"]) == ("2026-12-03", "09:05", "oi", "")


def test_filtros_e_ultima_avaliacao():
    lista = []
    for dia, tipo, contato, paciente in [(1, "avaliacao", "f", "l"), (2, "cobranca", "a", "a"),
                                         (5, "avaliacao", "f", "l"), (3, "livre", "a", "a")]:
        hs.registrar(lista, {"tipo": tipo, "contato_id": contato, "paciente_id": paciente},
                     datetime(2026, 12, dia, 10, 0))
    assert [x["data"][-2:] for x in hs.filtrar(lista)] == ["05", "03", "02", "01"]
    assert [x["data"][-2:] for x in hs.filtrar(lista, de="2026-12-02", ate="2026-12-03")] == ["03", "02"]
    # A pessoa vale como quem recebeu ou como o paciente do assunto.
    assert len(hs.filtrar(lista, pessoa="l")) == 2 and len(hs.filtrar(lista, pessoa="f")) == 2
    assert len(hs.filtrar(lista, tipo="avaliacao", pessoa="a")) == 0
    assert hs.ultimas_por_paciente(lista, "avaliacao") == {"l": "2026-12-05"}


def test_api_do_historico(api):
    lucas, fernanda, ana = _familia(api)
    r = api.mensagens_registrar({"tipo": "avaliacao", "contato_id": fernanda, "paciente_id": lucas, "papel": "mãe",
                                 "texto": "Olá"})
    reg = r["registro"]
    api.mensagens_registrar({"tipo": "livre", "contato_id": ana, "paciente_id": ana, "texto": "Oi"})
    h = api.mensagens_historico({})
    assert h["total"] == 2 and [x["titulo"] for x in h["itens"]] == ["Mensagem livre", "Pedir avaliação no Google"]
    item = h["itens"][1]
    assert (item["para"], item["papel"], item["de"]) == ("Fernanda Costa", "mãe", "Lucas Costa Ribeiro")
    assert {p["nome"] for p in h["pessoas"]} == {"Fernanda Costa", "Lucas Costa Ribeiro", "Ana Souza"}
    assert [t["tipo"] for t in h["tipos"]] == ["avaliacao", "livre"]
    assert len(api.mensagens_historico({"pessoa": lucas, "de": "lixo"})["itens"]) == 1
    api.mensagens_desfazer_registro(reg["id"])
    assert api.mensagens_historico({})["total"] == 1
    assert esquema.MENSAGENS_ENVIADAS in esquema.DO_BACKUP


def test_ficha_mostra_as_mensagens(api):
    lucas, fernanda, _ = _familia(api)
    api.mensagens_registrar({"tipo": "cobranca", "contato_id": fernanda, "paciente_id": lucas, "papel": "mãe"})
    assert [m["tipo"] for m in api.contatos_ficha(lucas)["mensagens"]] == ["cobranca"]
    assert [m["tipo"] for m in api.contatos_ficha(fernanda)["mensagens"]] == ["cobranca"]


def test_contato_apagado_continua_no_historico(api):
    _, _, ana = _familia(api)
    api.mensagens_registrar({"tipo": "livre", "contato_id": ana, "paciente_id": ana})
    api.contatos_apagar(ana)
    [item] = api.mensagens_historico({})["itens"]
    assert item["para"] == hs.APAGADO


# --- Atendimentos: pedir avaliação ---------------------------------------------------------------


def test_linha_paga_mostra_quando_a_avaliacao_foi_pedida(api):
    lucas, fernanda, _ = _familia(api)
    aid = _atendimento_pago(api, "Lucas Costa Ribeiro")
    linha = next(a for a in api.atendimentos_listar(2026, 12)["atendimentos"] if a["id"] == aid)
    assert linha["situacao"] == "pago" and linha["avaliacao_em"] == ""
    r = api.atendimentos_preparar_avaliacao(aid)
    assert r["contato_id"] == lucas and r["escolhido"] == fernanda and r["pedida_em"] == ""
    mae = next(d for d in r["destinos"] if d["contato_id"] == fernanda)
    assert mae["papel"] == "mãe" and mae["mensagem"].startswith("Olá, Fernanda. Tudo bem?")
    assert api.atendimentos_avaliar(aid, fernanda, "(61) 90000-0000", mae["mensagem"]) == {}
    assert LINK in unquote(api.abertos[-1])
    api.mensagens_registrar({"tipo": "avaliacao", "contato_id": fernanda, "paciente_id": lucas, "papel": "mãe"})
    linha = next(a for a in api.atendimentos_listar(2026, 12)["atendimentos"] if a["id"] == aid)
    assert linha["avaliacao_em"] == date.today().isoformat()
    assert api.atendimentos_preparar_avaliacao(aid)["pedida_em"] == date.today().isoformat()


def test_tratamentos_dizem_qual_mensagem_cada_botao_manda(api):
    api.contatos_salvar({"orto": True, "nome": "Bia Lima", "telefone": "(61) 90000-0000", "valor": "180,00"})
    tid = api.tratamentos_listar()["ativos"][0]["id"]
    r = api.tratamentos_preparar_mensagens(tid)
    assert r["chaves"] == {"agendar": "agendar", "cobrar": "pix_manutencao", "retorno": "retorno"}
    assert r["contato_id"]


# --- Aba Mensagens ---------------------------------------------------------------------------


def test_topicos_da_aba(api):
    r = api.mensagens_avulsas()
    assert [t["tipo"] for t in r["topicos"]] == ["avaliacao", "agendar", "confirmar", "retorno", "livre"]
    livre = r["topicos"][-1]
    assert livre["titulo"] == "Mensagem livre" and livre["versoes"][0]["modelo"] == av.PADROES_DA_LIVRE["paciente"]
    assert "mes-atual" not in {v["nome"] for v in livre["variaveis"]}


def test_texto_mudado_vale_so_para_este_envio(api):
    lucas, fernanda, _ = _familia(api)
    modelos = {"responsavel": "Oi [primeiro-nome-do-responsavel], e o [primeiro-nome-do-paciente]? [xyz]"}
    r = api.mensagens_preparar_avulsa("avaliacao", modelos, lucas)
    por_id = {d["contato_id"]: d for d in r["destinos"]}
    assert por_id[fernanda]["mensagem"] == "Oi Fernanda, e o Lucas? [xyz]"
    assert por_id[lucas]["mensagem"].startswith("Olá, Lucas. Tudo bem?")  # a versão do paciente não mudou
    assert r["desconhecidas"] == ["xyz"] and r["escolhido"] == fernanda
    assert not api._cfg.get("mensagens", {}).get("avaliacao")  # Configurações intactas
    p = api.mensagens_previa_avulsa("avaliacao", modelos, lucas, "")
    assert p["destino"]["contato_id"] == fernanda and p["texto"].startswith("Oi Fernanda")


def test_confirmar_sem_dia_avisa_e_livre_vazia_nao_vai(api):
    _, _, ana = _familia(api)
    assert api.mensagens_preparar_avulsa("confirmar", {}, ana)["sem_consulta"] is True
    assert "erro" in api.mensagens_preparar_avulsa("cobranca", {}, ana)  # precisa de um atendimento
    r = api.mensagens_preparar_avulsa("livre", {"paciente": "Oi [primeiro-nome-do-paciente], tudo certo?"}, ana)
    assert r["destinos"][0]["mensagem"] == "Oi Ana, tudo certo?"
    assert "erro" in api.mensagens_abrir_avulsa(ana, ana, "(61) 98888-7777", "  ")


def test_abrir_avulsa_guarda_o_telefone_e_a_escolha(api):
    lucas, fernanda, _ = _familia(api)
    assert api.mensagens_abrir_avulsa(lucas, fernanda, "(61) 97777-6666", "Oi") == {}
    assert api.abertos[-1].startswith("whatsapp://send?phone=5561977776666")
    lucas_c = next(c for c in api.contatos_listar()["contatos"] if c["id"] == lucas)
    assert lucas_c["envia_para"] == fernanda


# --- Lembretes: "Ao marcar Feito: Termina" --------------------------------------------------------


def _item(**campos):
    base = {"id": "x", "titulo": "T", "observacao": "", "feito_em": "", "criado_em": "2026-11-01",
            "desde": "2026-11-01", "repetir": "dia", "dia_semana": 0, "dia_mes": 1, "data": "", "destinatario": "",
            "termina_ao_fazer": True}
    return {**base, **campos}


def test_todo_dia_que_termina_aparece_ate_ser_feito():
    item = _item()
    assert lv.pendente(item, HOJE) and lv.quando(item) == "todo dia, até ser feito"
    assert lv.pendente(item, HOJE + timedelta(days=3))  # sem fazer, continua todo dia
    lv.marcar_feito(item, True, HOJE)
    amanha = HOJE + timedelta(days=1)
    assert not lv.pendente(item, amanha) and lv.terminado(item)
    assert lv.feitos([item]) == [item] and lv.programados([item], amanha) == []
    lv.marcar_feito(item, False, HOJE)  # Desfazer: volta
    assert lv.pendente(item, amanha) and not lv.terminado(item)


def test_volta_na_proxima_vez_continua_como_antes():
    item = _item(termina_ao_fazer=False)
    lv.marcar_feito(item, True, HOJE)
    assert lv.pendente(item, HOJE + timedelta(days=1)) and not lv.terminado(item)
    assert lv.quando(item) == "todo dia"


def test_termina_so_vale_nos_que_repetem(api):
    r = api.lembretes_salvar_livre({"titulo": "Sem repetir", "termina_ao_fazer": True})
    assert r["salvo"]["termina_ao_fazer"] is False
    r = api.lembretes_salvar_livre({"titulo": "Data", "repetir": "data", "data": (date.today() + timedelta(days=30)).isoformat(),
                                    "termina_ao_fazer": True})
    assert r["salvo"]["termina_ao_fazer"] is False
    item = api.lembretes_salvar_livre({"titulo": "Ligar para o laboratório", "repetir": "semana",
                                       "dia_semana": date.today().weekday(), "termina_ao_fazer": True})["salvo"]
    assert item["termina_ao_fazer"] is True
    assert [x["titulo"] for x in api.lembretes_do_dia()["livres"]] == ["Ligar para o laboratório"]
    r = api.lembretes_marcar_feito(item["id"], True)
    assert [x["titulo"] for x in r["feitos"]] == ["Ligar para o laboratório"]
    assert all(x["id"] != item["id"] for x in r["programados"] + r["em_aberto"])


def test_lembretes_antigos_ficam_com_volta_na_proxima_vez(api):
    with api._armazem.editar("lembretes.json") as d:
        d["livres"] = [{"id": "v", "titulo": "Da 1.17", "observacao": "", "criado_em": "2026-11-17", "feito_em": "",
                        "repetir": "dia", "desde": "2026-11-17"}]
    api._armazem.esquecer()  # como ao abrir a 1.18.0: lê o arquivo gravado pela 1.17.0
    [item] = api.lembretes_livres()["em_aberto"]
    assert item["termina_ao_fazer"] is False

"""1.21.0: destinatários e identificação (revisão ChatGPT + Codex, dezembro de 2026).

Os marcados "ChatGPT" vêm do arquivo de testes da revisão dele (test_omac_integracao.py)."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from omac import config, sistema
from omac.app import Api
from omac.atendimentos import ficha as fc
from omac.contatos import cpf
from omac.notas.leitor import Nota
from tests.fabrica import criar_nota, nome_arquivo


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


def test_nota_com_numero_repetido_nao_e_enviada(api):
    notas = [SimpleNamespace(numero=7, arquivo="NFS-e Nº 7 - Ana.pdf"), SimpleNamespace(numero=7, arquivo="NFS-e Nº 7 - Bia.pdf"),
             SimpleNamespace(numero=8, arquivo="NFS-e Nº 8 - Caio.pdf")]
    with pytest.raises(ValueError, match="mais de um arquivo"):
        api._nota(7, notas)
    assert api._nota(8, notas).arquivo.endswith("Caio.pdf")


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


# --- 2ª rodada do Codex: mandar para a pessoa certa --------------------------------------------

CPF_A, CPF_B = "529.982.247-25", "111.444.777-35"


@pytest.fixture
def com_notas(api, tmp_path, monkeypatch):
    monkeypatch.setattr(sistema, "copiar_arquivos", lambda cs: True)
    monkeypatch.setattr(sistema, "colar_sozinho_disponivel", lambda: False)
    monkeypatch.setattr("omac.whatsapp.mensagens.abrir_conversa", lambda *a, **k: None)
    pasta = tmp_path / "NFS-e"
    pasta.mkdir()
    dia = date(2026, 12, 2)

    def nota(numero, nome, cpf_tomador, valor="100"):
        return criar_nota(pasta / nome_arquivo(numero, nome, dia), numero, dia, dia, valor, tomador=nome,
                          cpf_tomador=cpf_tomador)

    api._cfg.update(pasta_notas=str(pasta))
    api.nota_pdf, api.pasta_notas = nota, pasta
    return api


def test_pdf_trocado_depois_da_previa_nao_e_enviado(com_notas):
    api = com_notas
    arquivo = api.nota_pdf(901, "ANA EXEMPLO", CPF_A)
    previa = api.notas_preparar_lote([901])
    criar_nota(arquivo, 901, date(2026, 12, 2), date(2026, 12, 2), "345", tomador="BIA EXEMPLO", cpf_tomador=CPF_B)
    r = api.notas_enviar_lote([901], "", "", "ANA EXEMPLO", "61900000000", "oi", False, previa["conferencia"])
    assert "mudaram" in r["erro"]


def test_homonimos_nao_sao_escolhidos_sozinhos(com_notas):
    api = com_notas
    api.contatos_salvar({"nome": "Ana Souza", "telefone": "61900000000"})
    api.nota_pdf(901, "ANA SOUZA", CPF_A)
    api.nota_pdf(902, "ANA SOUZA", CPF_B)
    r = api.notas_preparar_lote([901])
    assert r["homonimos"] and r["contato_id"] == "" and r["destinos"] == []
    # Escolhendo o contato, vale a escolha.
    contato = r["contatos"][0]["id"]
    assert api.notas_preparar_lote([901], contato)["contato_id"] == contato


def test_numero_repetido_nao_liga_atendimento():
    dia = date(2026, 12, 2)
    ana = fc.completar({"id": "a1", "contato_id": "c1", "data": "2026-12-02", "valor_centavos": 10000,
                        "pago_em": "2026-12-02", "nota": ""})
    notas = [Nota(7, "ANA EXEMPLO", Decimal("100"), dia, dia, "a.pdf"),
             Nota(7, "BIA EXEMPLO", Decimal("345"), date(2026, 12, 11), date(2026, 12, 11), "b.pdf")]
    assert fc.ligar_notas([ana], {"a1": "Ana Exemplo"}, notas) == {}
    assert fc.ligar_notas([ana], {"a1": "Ana Exemplo"}, notas[:1]) == {"a1": 7}


def test_marcar_enviada_recusa_numero_repetido(com_notas):
    api = com_notas
    for numero, nome in ((7, "ANA EXEMPLO"), (7, "BIA EXEMPLO"), (8, "CAIO EXEMPLO")):
        api.nota_pdf(numero, nome, CPF_A)
    assert "mais de um arquivo" in api.notas_marcar_enviada(7)["erro"]
    assert "mais de um arquivo" in api.notas_marcar_enviadas([7, 8])["erro"]
    assert api.notas_marcar_enviada(8) == {}
    assert api.notas_marcar_enviada(7, False) == {}  # desfazer continua possível


# --- 3ª rodada do Codex ----------------------------------------------------------------------


def test_preparar_de_novo_rele_a_pasta_que_mudou(com_notas):
    """O caso do Codex: o PDF de Ana vira o de Bia com o mesmo nome; preparar de novo já mostra Bia."""
    api = com_notas
    arquivo = api.nota_pdf(901, "ANA EXEMPLO", CPF_A)
    assert api.notas_preparar_lote([901])["notas"][0]["valor_centavos"] == 10000
    criar_nota(arquivo, 901, date(2026, 12, 2), date(2026, 12, 2), "345", tomador="BIA EXEMPLO", cpf_tomador=CPF_B)
    previa = api.notas_preparar_lote([901])  # o que está no PDF agora (o valor vem de dentro dele)
    assert previa["notas"][0]["valor_centavos"] == 34500
    # O arquivo ainda diz Ana, mas o PDF é de Bia: ninguém é escolhido sozinho.
    assert previa["destinos"] == [] and previa["nome"] == ""
    assert previa["outro_tomador"] == {"numero": 901, "tomador": "BIA EXEMPLO", "responsavel": "ANA EXEMPLO"}
    assert api.notas_preparar_lote([901], "", "BIA EXEMPLO")["destinos"][0]["nome"] == "BIA EXEMPLO"


def test_duplicata_nova_depois_da_previa_bloqueia_envio_e_marcacao(com_notas):
    api = com_notas
    api.nota_pdf(901, "ANA EXEMPLO", CPF_A)
    previa = api.notas_preparar_lote([901])
    criar_nota(api.pasta_notas / nome_arquivo(901, "BIA EXEMPLO", date(2026, 12, 3)), 901, date(2026, 12, 3),
               date(2026, 12, 3), "345", tomador="BIA EXEMPLO", cpf_tomador=CPF_B)
    r = api.notas_enviar_lote([901], "", "", "ANA EXEMPLO", "61900000000", "oi", False, previa["conferencia"])
    assert "mais de um arquivo" in r["erro"]
    assert "mais de um arquivo" in api.notas_marcar_enviada(901)["erro"]


def test_cache_percebe_troca_no_mesmo_segundo(tmp_path):
    import os

    from omac.notas.pasta import Cache
    arquivo = tmp_path / "a.pdf"
    arquivo.write_bytes(b"1234")
    os.utime(arquivo, ns=(0, 1_700_000_000_000_000_000))
    antes = Cache._assinatura(arquivo)
    arquivo.write_bytes(b"5678")  # mesmo tamanho, meio segundo depois (mesmo segundo)
    os.utime(arquivo, ns=(0, 1_700_000_000_500_000_000))
    assert Cache._assinatura(arquivo) != antes


# --- 4ª rodada do Codex ----------------------------------------------------------------------


def test_cpf_do_pdf_de_outra_pessoa_nao_e_sugerido():
    dia = date(2026, 12, 2)
    a = "52998224725"
    trocada = Nota(901, "ANA EXEMPLO", Decimal("1"), dia, dia, "a.pdf", responsavel="ANA EXEMPLO",
                   tomador="BIA EXEMPLO", cpf_tomador=a)
    assert cpf.sugestao("Ana Exemplo", [trocada]) is None
    assert cpf.sugestao("Bia Exemplo", [trocada])["cpf"] == a
    # Sobrenome a mais no PDF é a mesma pessoa.
    completa = Nota(902, "ANA EXEMPLO", Decimal("1"), dia, dia, "b.pdf", responsavel="ANA EXEMPLO",
                    tomador="ANA SOUZA EXEMPLO", cpf_tomador=a)
    assert cpf.sugestao("Ana Exemplo", [completa])["cpf"] == a


def test_preparar_le_a_pasta_uma_vez_so(com_notas, monkeypatch):
    from omac.notas import servico
    api = com_notas
    for n in range(901, 907):
        api.nota_pdf(n, "ANA EXEMPLO", CPF_A)
    api.notas_preparar_lote([901])
    vezes = []
    original = servico._impressao
    monkeypatch.setattr(servico, "_impressao", lambda p: vezes.append(1) or original(p))
    assert len(api.notas_preparar_lote(list(range(901, 907)))["notas"]) == 6
    assert len(vezes) == 2  # antes e depois de montar, com qualquer quantidade de notas


def test_pasta_que_muda_durante_a_preparacao_nao_mistura_leituras(com_notas, monkeypatch):
    api = com_notas
    arquivo = api.nota_pdf(901, "ANA EXEMPLO", CPF_A)
    original, vezes = api._conferencia, []

    def conferir(notas):
        if not vezes:  # o PDF é trocado entre a leitura e a conferência
            criar_nota(arquivo, 901, date(2026, 12, 2), date(2026, 12, 2), "345", tomador="BIA EXEMPLO",
                       cpf_tomador=CPF_B)
        vezes.append(1)
        return original(notas)

    monkeypatch.setattr(api, "_conferencia", conferir)
    previa = api.notas_preparar_lote([901])
    assert len(vezes) == 2
    assert previa["notas"][0]["valor_centavos"] == 34500 and previa["outro_tomador"]


def test_releitura_do_envio_avisa_que_a_lista_da_tela_ficou_velha(com_notas):
    api = com_notas
    api.nota_pdf(901, "ANA EXEMPLO", CPF_A)
    api.notas_do_mes(2026, 12)
    assert api.notas_conferir() == {"mudou": False}
    api.nota_pdf(902, "BIA EXEMPLO", CPF_B)
    api.notas_preparar_lote([901])  # releu sem avisar a tela
    assert api.notas_conferir() == {"mudou": True}
    assert "mudaram" in api.exportar(2026, 12, "csv")["erro"]
    r = api.notas_do_mes(2026, 12)
    assert [n["numero"] for n in r["novas"]] == [902]  # o aviso de nota nova não se perde
    assert api.notas_conferir() == {"mudou": False}


def test_marcar_confere_os_pdfs_que_foram_enviados(com_notas):
    api = com_notas
    arquivo = api.nota_pdf(901, "ANA EXEMPLO", CPF_A)
    previa = api.notas_preparar_lote([901])
    criar_nota(arquivo, 901, date(2026, 12, 2), date(2026, 12, 2), "345", tomador="BIA EXEMPLO", cpf_tomador=CPF_B)
    assert "mudaram" in api.notas_marcar_enviadas([901], True, previa["conferencia"])["erro"]
    agora = api.notas_preparar_lote([901])["conferencia"]
    assert api.notas_marcar_enviadas([901], True, agora) == {}
    arquivo.unlink()
    assert "Não encontrei" in api.notas_marcar_enviadas([901])["erro"]
    assert api.notas_marcar_enviadas([901], False) == {}


# --- 5ª rodada do Codex ----------------------------------------------------------------------


def _trocar_durante_a_leitura(monkeypatch, gatilho, trocar):
    """Depois de ler o PDF `gatilho` (e antes de guardar o resultado), chama `trocar` uma vez."""
    from omac.notas import pasta
    original, feito = pasta.ler_nota, []

    def ler(caminho, regras):
        nota = original(caminho, regras)
        if caminho.name == gatilho.name and not feito:
            feito.append(1)
            trocar()
        return nota

    monkeypatch.setattr(pasta, "ler_nota", ler)
    return feito


def test_pdf_trocado_durante_a_leitura_nao_fica_no_cache(com_notas, monkeypatch):
    api = com_notas
    dia = date(2026, 12, 2)
    arquivo = api.nota_pdf(901, "ANA EXEMPLO", CPF_A)
    feito = _trocar_durante_a_leitura(monkeypatch, arquivo, lambda: criar_nota(
        arquivo, 901, dia, dia, "345", tomador="BIA EXEMPLO", cpf_tomador=CPF_B))
    previa = api.notas_preparar_lote([901])
    assert feito
    assert previa["outro_tomador"]["tomador"] == "BIA EXEMPLO" and previa["destinos"] == []
    assert previa["notas"][0]["valor_centavos"] == 34500


def test_cancelada_movida_nao_esconde_outro_pdf_trocado(com_notas, monkeypatch):
    api = com_notas
    dia = date(2026, 12, 2)
    ana = api.nota_pdf(901, "ANA EXEMPLO", CPF_A)
    cancelada = criar_nota(api.pasta_notas / nome_arquivo(902, "CAIO EXEMPLO", dia), 902, dia, dia, "100",
                           tomador="CAIO EXEMPLO", situacao="NFS-e Cancelada")
    feito = _trocar_durante_a_leitura(monkeypatch, cancelada, lambda: criar_nota(
        ana, 901, dia, dia, "345", tomador="BIA EXEMPLO", cpf_tomador=CPF_B))
    r = api.notas_do_mes(2026, 12)
    assert feito and r["canceladas_movidas"] == [cancelada.name]
    assert api.notas_conferir() == {"mudou": True}
    assert api.notas_do_mes(2026, 12)["total_centavos"] == 34500
    assert api.notas_conferir() == {"mudou": False}  # a cancelada movida, sozinha, não conta


def test_cancelada_trocada_durante_a_leitura_nao_e_movida(com_notas, monkeypatch):
    api = com_notas
    dia = date(2026, 12, 2)
    arquivo = criar_nota(api.pasta_notas / nome_arquivo(901, "ANA EXEMPLO", dia), 901, dia, dia, "100",
                         tomador="ANA EXEMPLO", situacao="NFS-e Cancelada")
    _trocar_durante_a_leitura(monkeypatch, arquivo, lambda: criar_nota(
        arquivo, 901, dia, dia, "345", tomador="ANA EXEMPLO", cpf_tomador=CPF_A))
    assert api.notas_do_mes(2026, 12)["canceladas_movidas"] == []
    assert arquivo.exists()
    assert api.notas_do_mes(2026, 12)["total_centavos"] == 34500


# --- 6ª rodada do Codex ----------------------------------------------------------------------


def _falhar_assinatura(monkeypatch, arquivo, vezes):
    """As consultas de assinatura de `arquivo` de número `vezes` (1, 2, ...) dão PermissionError."""
    from omac.notas.pasta import Cache
    original, conta = Cache._assinatura, []

    def assinatura(caminho):
        if caminho.name == arquivo.name:
            conta.append(1)
            if vezes is None or len(conta) in vezes:
                raise PermissionError(13, "Permissão negada")
        return original(caminho)

    monkeypatch.setattr(Cache, "_assinatura", staticmethod(assinatura))
    return conta


def test_cancelada_trocada_com_falha_de_acesso_nao_move_a_nota_ativa(com_notas, monkeypatch):
    api = com_notas
    dia = date(2026, 12, 2)
    arquivo = criar_nota(api.pasta_notas / nome_arquivo(901, "ANA EXEMPLO", dia), 901, dia, dia, "100",
                         tomador="ANA EXEMPLO", situacao="NFS-e Cancelada")
    _trocar_durante_a_leitura(monkeypatch, arquivo, lambda: criar_nota(
        arquivo, 901, dia, dia, "345", tomador="ANA EXEMPLO", cpf_tomador=CPF_A))
    _falhar_assinatura(monkeypatch, arquivo, {2})  # a conferência depois de ler
    r = api.notas_do_mes(2026, 12)
    assert r["canceladas_movidas"] == [] and r["notas"] == [] and arquivo.exists()
    assert "Não consegui ler" in r["avisos"][0]["mensagem"]
    assert api.notas_conferir() == {"mudou": True}
    assert api.notas_do_mes(2026, 12)["total_centavos"] == 34500


def test_duplicata_sem_acesso_continua_bloqueando(com_notas, monkeypatch):
    api = com_notas
    api.nota_pdf(901, "ANA EXEMPLO", CPF_A)
    bia = api.nota_pdf(901, "BIA EXEMPLO", CPF_B)
    assert "mais de um arquivo" in api.notas_preparar_lote([901])["erro"]
    bia.touch()  # obriga a reler
    with monkeypatch.context() as m:
        _falhar_assinatura(m, bia, None)  # preso por outro programa
        assert "Não consegui abrir" in api.notas_preparar_lote([901])["erro"]
        assert "Não consegui abrir" in api.notas_marcar_enviadas([901])["erro"]
    assert "mais de um arquivo" in api.notas_preparar_lote([901])["erro"]


def test_pdf_que_nao_abre_bloqueia_mas_pdf_estragado_nao(com_notas, monkeypatch):
    from omac import pdf
    api = com_notas
    api.nota_pdf(901, "ANA EXEMPLO", CPF_A)
    outro = api.pasta_notas / "outro.pdf"
    outro.write_bytes(b"isto nao e um pdf")
    assert "erro" not in api.notas_preparar_lote([901])  # estragado sempre: só avisa no relatório
    outro.write_bytes(b"mudou de novo")
    original = pdf.Path.read_bytes
    with monkeypatch.context() as m:
        m.setattr(pdf.Path, "read_bytes",
                  lambda p: (_ for _ in ()).throw(PermissionError(13, "preso")) if p.name == "outro.pdf" else original(p))
        assert "outro.pdf" in api.notas_preparar_lote([901])["erro"]
    assert "erro" not in api.notas_preparar_lote([901])


def test_pdf_que_volta_a_abrir_nao_e_nota_nova(com_notas, monkeypatch):
    api = com_notas
    ana = api.nota_pdf(901, "ANA EXEMPLO", CPF_A)
    api.notas_do_mes(2026, 12)
    ana.touch()
    with monkeypatch.context() as m:
        _falhar_assinatura(m, ana, None)
        assert api.notas_do_mes(2026, 12)["notas"] == []
    r = api.notas_do_mes(2026, 12)
    assert len(r["notas"]) == 1 and r["novas"] == []


# --- 7ª rodada do Codex ----------------------------------------------------------------------


def test_leitura_incompleta_nao_tira_conclusoes(com_notas, monkeypatch):
    api = com_notas
    api.nota_pdf(901, "ANA EXEMPLO", CPF_A, "100")
    bia = api.nota_pdf(902, "ANA EXEMPLO", CPF_B, "345")
    ana = api.contatos_salvar({"nome": "Ana Exemplo"})["salvo"]["id"]
    atendimento = {"nome": "Ana Exemplo", "data": "2026-12-02", "valor": "100", "pago_em": "2026-12-02"}
    api.atendimentos_salvar(atendimento)

    def retrato():
        v = api._vista_cpf(ana)
        ligadas = [i["nota_numero"] for i in api._organizar(api._atendimentos(), date(2026, 12, 18))["por_id"].values()]
        return v["proximo_numero"], [p.get("sugestao") for p in v["pessoas"]], ligadas

    assert retrato() == (903, [None], [901])
    api.notas_do_mes(2026, 12)
    bia.touch()
    with monkeypatch.context() as m:
        _falhar_assinatura(m, bia, None)
        api.notas_do_mes(2026, 12)
        assert "incompleta" in api.exportar(2026, 12, "csv")["erro"]
        assert retrato() == (None, [None], [None])
        ficha = api._lista_ficha(2026, 12, "")
        assert ficha["nota_presa"] == bia.name  # a ficha diz qual é
        # Não vira "falta": o botão Emitir levaria a uma nota em duplicidade.
        assert ficha["atendimentos"][0]["nota_situacao"] == "conferir" and ficha["totais"]["sem_nota"] == 0
        assert bia.name in api.atendimentos_exportar(2026, 12)["erro"]
    assert retrato() == (903, [None], [901])  # abriu de novo: volta sozinho


def test_cpf_nao_e_sugerido_com_homonimo_sem_acesso(com_notas, monkeypatch):
    api = com_notas
    api.nota_pdf(901, "ANA EXEMPLO", CPF_A)
    outra = api.nota_pdf(902, "ANA EXEMPLO", CPF_B)
    assert cpf.sugestao("Ana Exemplo", api._notas_lidas()) is None
    outra.touch()
    with monkeypatch.context() as m:
        _falhar_assinatura(m, outra, None)
        api.notas_do_mes(2026, 12)
        assert cpf.sugestao("Ana Exemplo", api._servico_notas.ultima().notas)  # sozinha, sugeriria a errada
        assert cpf.sugestao("Ana Exemplo", api._notas_lidas()) is None


# --- 8ª rodada do Codex ----------------------------------------------------------------------


def test_marcacao_a_mao_vale_com_a_pasta_fora_do_ar(com_notas):
    api = com_notas
    nomes = {"Ana Auto": "", "Bia Marcada": "ok", "Caio Falta": "falta", "Duda Dispensa": "nao_precisa"}
    for nome, marcada in nomes.items():
        r = api.atendimentos_salvar({"nome": nome, "data": "2026-12-02", "valor": "100", "pago_em": "2026-12-02",
                                     "nota": marcada})
        assert "erro" not in r

    def situacoes():
        return {a["nome"]: a["nota_situacao"] for a in api._lista_ficha(2026, 12, "")["atendimentos"]}

    esperado = {"Ana Auto": "falta", "Bia Marcada": "ok", "Caio Falta": "falta", "Duda Dispensa": "nao_precisa"}
    assert situacoes() == esperado
    api.pasta_notas.rename(api.pasta_notas.with_name("outro nome"))
    assert situacoes() == {**esperado, "Ana Auto": "conferir"}
    api._cfg["pasta_notas"] = ""  # sem pasta escolhida: como sempre foi
    assert situacoes() == esperado


def test_notas_a_enviar_diz_que_a_lista_pode_estar_incompleta(com_notas, monkeypatch):
    api = com_notas
    ana = api.nota_pdf(901, "ANA EXEMPLO", CPF_A)
    with api._enviadas() as d:
        d["inicio"] = "2026-01-01"
    assert len(api.notas_a_enviar()["notas"]) == 1
    ana.touch()
    with monkeypatch.context() as m:
        _falhar_assinatura(m, ana, None)
        r = api.notas_a_enviar()
        assert r["notas"] == [] and r["sem_acesso"] == ana.name
    assert api.notas_a_enviar()["sem_acesso"] == ""

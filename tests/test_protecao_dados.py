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
from omac.dados import esquema, migracoes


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


@pytest.fixture
def falhar(monkeypatch):
    """falhar("escrever", "contatos.json.tmp") ou falhar("trocar", "tratamentos.json", vezes=1)."""
    import os

    from omac.dados import arquivo
    escrever_original, trocar_original = arquivo._escrever_firme, os.replace

    def ligar(etapa, nome, vezes=None):
        restam = [vezes]

        def deve():
            if restam[0] is None:
                return True
            restam[0] -= 1
            return restam[0] >= 0

        if etapa == "escrever":
            def escrever(caminho, dados):
                if caminho.name == nome and deve():
                    raise OSError(28, "No space left on device")
                return escrever_original(caminho, dados)
            monkeypatch.setattr(arquivo, "_escrever_firme", escrever)
        else:
            def trocar(origem, destino):
                if Path(destino).name == nome and deve():
                    raise PermissionError(13, "arquivo em uso")
                return trocar_original(origem, destino)
            monkeypatch.setattr("omac.dados.arquivo.os.replace", trocar)
    return ligar


def _sem_sobras(pasta):
    return [p.name for p in pasta.iterdir() if p.name.endswith((".tmp", ".antes"))]


def test_chatgpt_falha_ao_gravar_contato_nao_deixa_tratamento_orfao(api, falhar):
    falhar("escrever", "contatos.json.tmp")
    resposta = api.contatos_salvar({"nome": "Paciente Teste", "orto": True, "valor": "250"})
    assert "erro" in resposta
    reaberto = Api()
    assert reaberto.contatos_listar()["contatos"] == []
    assert reaberto._armazem.ler(esquema.TRATAMENTOS)["tratamentos"] == []
    assert _sem_sobras(config.pasta_dados()) == []


def test_disco_cheio_no_segundo_arquivo_nao_muda_nada(api, falhar):
    """O caso do Codex: mudar o nome e tirar a orto (contatos e tratamentos mudam), e o disco enche
    no segundo temporário."""
    pessoa = cadastrar(api, "Com Orto", orto=True, valor="250")
    falhar("escrever", "tratamentos.json.tmp")
    assert "erro" in api.contatos_salvar({"nome": "Outro Nome"}, pessoa)
    reaberto = Api()
    assert [c["nome"] for c in reaberto.contatos_listar()["contatos"]] == ["Com Orto"]
    assert len(reaberto._armazem.ler(esquema.TRATAMENTOS)["tratamentos"]) == 1
    assert _sem_sobras(config.pasta_dados()) == []


def test_troca_que_falha_no_segundo_arquivo_desfaz_o_primeiro(api, falhar):
    vivo = cadastrar(api, "Já Existia")
    falhar("trocar", "tratamentos.json", vezes=1)  # contatos.json já foi trocado quando isso falha
    assert "erro" in api.contatos_salvar({"nome": "Novo", "orto": True, "valor": "250"})
    reaberto = Api()
    assert [c["id"] for c in reaberto.contatos_listar()["contatos"]] == [vivo]
    assert reaberto._armazem.ler(esquema.TRATAMENTOS)["tratamentos"] == []
    assert _sem_sobras(config.pasta_dados()) == []


def test_se_nem_desfazer_der_certo_o_omac_para_de_gravar(api, falhar):
    cadastrar(api, "Já Existia")
    falhar("trocar", "contatos.json")  # falha sempre: troca e também a volta
    r = api.contatos_salvar({"nome": "Novo", "orto": True, "valor": "250"})
    assert "não deu para desfazer" in r["erro"]
    assert api._armazem.bloqueio
    assert "erro" in api.contatos_salvar({"nome": "Outro"})


def test_antes_que_sobrou_de_troca_que_valeu_e_apagado_ao_abrir(tmp_path):
    """O caso do Codex: sem diário a troca valeu; o ".antes" nunca volta por cima (ressuscitaria dados)."""
    from omac.dados.arquivo import recuperar_pendentes
    (tmp_path / "tratamentos.json.antes").write_text("velho")
    (tmp_path / "contatos.json").write_text("novo")
    assert recuperar_pendentes(tmp_path) == ""
    assert not (tmp_path / "tratamentos.json").exists() and not (tmp_path / "tratamentos.json.antes").exists()
    assert (tmp_path / "contatos.json").read_text() == "novo"


def test_troca_que_nem_desfez_e_desfeita_inteira_ao_abrir(api, falhar, monkeypatch):
    """O caso do Codex: contatos trocado, tratamentos falha e a volta de contatos também falha."""
    pessoa = cadastrar(api, "Com Orto", orto=True, valor="250")
    pasta = config.pasta_dados()
    antes = {n: (pasta / n).read_bytes() for n in (esquema.CONTATOS, esquema.TRATAMENTOS)}
    import os
    original = os.replace

    def replace(origem, destino):
        if Path(destino).name == esquema.TRATAMENTOS or Path(origem).name == "contatos.json.antes":
            raise PermissionError(13, "arquivo em uso")
        return original(origem, destino)

    with monkeypatch.context() as m:
        m.setattr("omac.dados.arquivo.os.replace", replace)
        assert "não deu para desfazer" in api.contatos_salvar({"nome": "Outro Nome"}, pessoa)["erro"]
        assert api._armazem.bloqueio
        assert (pasta / "troca-pendente.json").exists()
        # Enquanto o arquivo segue preso, abrir de novo também não consegue: só mostra.
        assert Api()._armazem.bloqueio
    reaberto = Api()  # liberado: desfaz tudo
    assert not reaberto._armazem.bloqueio
    for nome, conteudo in antes.items():
        assert (pasta / nome).read_bytes() == conteudo
    assert not (pasta / "troca-pendente.json").exists() and _sem_sobras(pasta) == []


def test_atendimento_e_contato_novo_gravam_juntos(api, falhar):
    falhar("escrever", "atendimentos.json.tmp")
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
    assert "repetidos" in api.backup_restaurar(str(ruim)).get("erro", "")


def test_historico_de_contato_apagado_continua_valendo(api, tmp_path):
    pessoa, _ = preparar_copia(api, tmp_path)
    outra = cadastrar(api, "Vai Ser Apagada")
    api.mensagens_registrar({"tipo": "livre", "contato_id": outra, "texto": "Mensagem fictícia"})
    assert "apagado" in api.contatos_apagar(outra)
    novo = Path(api.backup_agora()["arquivo"])
    assert "erro" not in api.backup_restaurar(str(novo))


def test_restauracao_que_falha_no_meio_devolve_tudo(api, tmp_path, falhar):
    _, completo = preparar_copia(api, tmp_path)
    cadastrar(api, "Depois do Backup")
    pasta = config.pasta_dados()
    antes = {n: (pasta / n).read_bytes() for n in (esquema.CONTATOS, esquema.TRATAMENTOS, esquema.CONFIG)}
    falhar("trocar", "tratamentos.json", vezes=1)
    assert "continuam como estavam" in api.backup_restaurar(str(completo)).get("erro", "")
    for nome, conteudo in antes.items():
        assert (pasta / nome).read_bytes() == conteudo
    assert _sem_sobras(pasta) == []


def test_restauracao_que_nem_desfaz_e_arrumada_ao_abrir(api, tmp_path, falhar, monkeypatch):
    _, completo = preparar_copia(api, tmp_path)
    novo = cadastrar(api, "Depois do Backup")
    pasta = config.pasta_dados()
    antes = (pasta / esquema.TRATAMENTOS).read_bytes()
    falhar("trocar", "tratamentos.json")  # falha sempre: nem volta
    assert "não deu para desfazer" in api.backup_restaurar(str(completo))["erro"]
    monkeypatch.undo()
    monkeypatch.setattr(config, "pasta_dados", lambda: pasta)
    reaberto = Api()  # ao abrir, o tratamentos.json.antes volta para o lugar
    assert (pasta / esquema.TRATAMENTOS).read_bytes() == antes
    assert novo in {c["id"] for c in reaberto.contatos_listar()["contatos"]}


def test_backup_com_arquivo_fora_do_manifesto_e_recusado(api, tmp_path):
    """O caso do Codex: o manifesto só lista config.json e o zip tem contatos.json."""
    pessoa, completo = preparar_copia(api, tmp_path)
    ruim = _regravar(completo, tmp_path / "ruim.zip", {}, manifesto=lambda m: {**m, "arquivos": [esquema.CONFIG]})
    assert "não lista" in api.backup_restaurar(str(ruim)).get("erro", "")
    assert pessoa in {c["id"] for c in Api().contatos_listar()["contatos"]}


def test_entrada_repetida_dentro_do_zip_e_recusada(api, tmp_path):
    pessoa, completo = preparar_copia(api, tmp_path)
    ruim = tmp_path / "ruim.zip"
    import warnings
    with zipfile.ZipFile(completo) as z, zipfile.ZipFile(ruim, "w") as novo, warnings.catch_warnings():
        warnings.simplefilter("ignore")  # o zipfile avisa do nome repetido: é o que o teste quer
        for nome in z.namelist():
            novo.writestr(nome, z.read(nome))
        novo.writestr(esquema.CONTATOS, json.dumps({"versao": 1, "contatos": []}))
    assert "repetidos" in api.backup_restaurar(str(ruim)).get("erro", "")


@pytest.mark.parametrize("nome, conteudo", [
    (esquema.CONFIG, {"tema": []}),
    (esquema.ATENDIMENTOS, {"versao": esquema.ARQUIVOS[esquema.ATENDIMENTOS]["versao"],
                            "atendimentos": [{"id": "a", "contato_id": "X"}]}),
    (esquema.TRATAMENTOS, {"versao": esquema.ARQUIVOS[esquema.TRATAMENTOS]["versao"],
                           "tratamentos": [{"contato_id": "X"}]}),
    (esquema.MENSAGENS_ENVIADAS, {"versao": 1, "enviadas": [{}]}),
    (esquema.REGRAS, {}),
    (esquema.REGRAS, {"regras": [{}]}),
    (esquema.MENSAGENS_ENVIADAS, {"versao": 1, "enviadas": [{"id": "m", "contato_id": "X"}]}),
    (esquema.LEMBRETES, {"versao": esquema.ARQUIVOS[esquema.LEMBRETES]["versao"], "contas": [{}], "livres": []}),
    (esquema.LEMBRETES, {"versao": esquema.ARQUIVOS[esquema.LEMBRETES]["versao"],
                         "contas": [{"nome": "Luz", "dia": 0}], "livres": []}),
    (esquema.ATENDIMENTOS, {"versao": esquema.ARQUIVOS[esquema.ATENDIMENTOS]["versao"],
                            "atendimentos": [{"id": "a", "contato_id": "X", "data": "ontem"}]}),
    (esquema.MODELOS, {"versao": 1, "modelos": [{"id": "a1b2c3d4e5f6", "arquivo": "a1b2c3d4e5f6.pdf"}]}),
    (esquema.MODELOS, {"versao": 1, "modelos": [{"id": "a1b2c3d4e5f6", "titulo": "T", "arquivo": "../../x.pdf"}]}),
    (esquema.CONTATOS, {"versao": 1, "contatos": [{"id": "X", "nome": "A"}, {"id": "X", "nome": "B"}]}),
])
def test_conteudo_que_o_omac_nao_usa_e_recusado(api, tmp_path, nome, conteudo):
    pessoa, completo = preparar_copia(api, tmp_path)
    with zipfile.ZipFile(completo) as z:
        m = json.loads(z.read(bk.MANIFESTO))
        dados_contatos = z.read(esquema.CONTATOS)
    if nome == esquema.CONTATOS:
        trocar = {nome: json.dumps(conteudo)}
    else:  # um contato "X" no backup, para só o arquivo testado estar errado
        contatos = json.loads(dados_contatos)
        contatos["contatos"].append({"id": "X", "nome": "Fictício"})
        trocar = {nome: json.dumps(conteudo), esquema.CONTATOS: json.dumps(contatos)}
    lista = m["arquivos"] if nome in m["arquivos"] else [*m["arquivos"], nome]
    ruim = _regravar(completo, tmp_path / "ruim.zip", trocar, manifesto=lambda mm: {**mm, "arquivos": lista})
    if nome not in m["arquivos"]:
        with zipfile.ZipFile(ruim, "a") as z:
            z.writestr(nome, trocar[nome])
    erro = api.backup_restaurar(str(ruim)).get("erro", "")
    assert "defeito" in erro and f"“{nome}”" in erro and "mais nova" not in erro
    assert pessoa in {c["id"] for c in Api().contatos_listar()["contatos"]}


def test_backup_sem_contatos_nao_ressuscita_a_1_5(api, tmp_path):
    """O caso do Codex: sobras da 1.5 na pasta + backup só com a configuração."""
    _, completo = preparar_copia(api, tmp_path)
    pasta = config.pasta_dados()
    (pasta / "whatsapp.json").write_text(json.dumps({"contatos": {"1": {"nome": "Antigo da 1.5"}}}))
    so_config = _regravar(completo, tmp_path / "so-config.zip", {},
                          tirar=[n for n in esquema.DO_BACKUP if n != esquema.CONFIG],
                          manifesto=lambda m: {**m, "arquivos": [esquema.CONFIG]})
    assert "erro" not in api.backup_restaurar(str(so_config))
    reaberto = Api()
    assert not reaberto._armazem.bloqueio
    assert reaberto.contatos_listar()["contatos"] == []


def test_duas_restauracoes_no_mesmo_segundo_guardam_separado(tmp_path):
    from datetime import datetime
    dados = tmp_path / "OMAC"
    dados.mkdir()
    (dados / esquema.CONTATOS).write_text(json.dumps({"versao": 1, "contatos": []}))
    (tmp_path / "copias").mkdir()
    zip_ = bk.fazer(dados, str(tmp_path / "copias"), datetime(2026, 12, 17, 9, 0, 0))
    agora = datetime(2026, 12, 17, 10, 0, 0)
    a = bk.restaurar(zip_, dados, agora)["guardados_em"]
    b = bk.restaurar(zip_, dados, agora)["guardados_em"]
    assert a != b


def test_manutencao_com_tratamentos_preso_nao_salva_o_atendimento(api, falhar):
    """O caso do Codex: o atendimento salvava e a marcação falhava; salvar de novo duplicava."""
    cadastrar(api, "Paciente Orto", orto=True, valor="250")
    falhar("escrever", "tratamentos.json.tmp")
    r = api.atendimentos_salvar({"nome": "Paciente Orto", "tratamento": "Manutenção", "data": "2026-12-01",
                                 "valor": "250"})
    assert "erro" in r
    assert Api()._armazem.ler(esquema.ATENDIMENTOS)["atendimentos"] == []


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


def test_manifesto_sem_versao_ou_repetido_e_recusado(api, tmp_path):
    pessoa, completo = preparar_copia(api, tmp_path)
    sem_versao = _regravar(completo, tmp_path / "a.zip", {}, manifesto=lambda m: {k: v for k, v in m.items()
                                                                                 if k != "versao"})
    assert "não é um backup" in api.backup_restaurar(str(sem_versao))["erro"]
    import warnings
    dois = _regravar(completo, tmp_path / "b.zip", {})
    with zipfile.ZipFile(dois, "a") as z, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        z.writestr(bk.MANIFESTO, json.dumps({"app": "OMAC", "versao": "1.20.2", "arquivos": [esquema.CONFIG]}))
    assert "erro" in api.backup_restaurar(str(dois))
    assert pessoa in {c["id"] for c in Api().contatos_listar()["contatos"]}


def test_restauracao_incompleta_bloqueia_e_backup_nao_e_feito(api, tmp_path, falhar):
    _, completo = preparar_copia(api, tmp_path)
    falhar("trocar", "tratamentos.json")
    assert "não deu para desfazer" in api.backup_restaurar(str(completo))["erro"]
    assert api._armazem.bloqueio
    assert "erro" in api.contatos_salvar({"nome": "Não pode gravar"})
    antes = sorted((tmp_path / "copias").iterdir())
    assert "erro" in api.backup_agora()  # um zip pela metade tomaria o lugar dos bons
    assert sorted((tmp_path / "copias").iterdir()) == antes


def test_restauracao_que_valeu_nao_ressuscita_o_que_saiu(api, tmp_path, monkeypatch):
    """O caso do Codex: o backup não tem um arquivo e o antivírus segura o ".antes" dele."""
    pessoa, completo = preparar_copia(api, tmp_path)
    so_contatos = _regravar(completo, tmp_path / "so.zip", {},
                            tirar=[n for n in esquema.DO_BACKUP if n not in (esquema.CONTATOS, esquema.CONFIG)],
                            manifesto=lambda m: {**m, "arquivos": [esquema.CONTATOS, esquema.CONFIG]})
    original = Path.unlink

    def unlink(self, missing_ok=False):
        if self.name.endswith(".antes") and self.exists():
            raise PermissionError(13, "antivírus")
        return original(self, missing_ok=missing_ok)

    with monkeypatch.context() as m:
        m.setattr(Path, "unlink", unlink)
        assert "erro" not in api.backup_restaurar(str(so_contatos))
    assert (config.pasta_dados() / "tratamentos.json.antes").exists()
    reaberto = Api()
    assert reaberto._armazem.ler(esquema.TRATAMENTOS)["tratamentos"] == []
    assert not (config.pasta_dados() / "tratamentos.json.antes").exists()


def test_configuracao_espera_a_restauracao(api):
    """A configuração grava com a mesma trava: não desfaz uma restauração em andamento."""
    import threading
    pronto = threading.Event()
    with api._armazem.trava():
        t = threading.Thread(target=lambda: (api.salvar_config({"tema": "escuro"}), pronto.set()))
        t.start()
        assert not pronto.wait(0.2)  # esperando a trava
    t.join(5)
    assert pronto.is_set() and api._cfg["tema"] == "escuro"


# --- 3ª revisão do Codex ----------------------------------------------------------------------


def test_so_um_omac_aberto_por_pasta(tmp_path):
    import subprocess
    import sys

    from omac import sistema
    assert sistema.travar_instancia(tmp_path) == ""
    outro = subprocess.run([sys.executable, "-c", "import sys; from omac import sistema; "
                            "sys.exit(3 if sistema.travar_instancia(sys.argv[1]) == sistema.JA_ABERTO else 0)",
                            str(tmp_path)],
                           cwd=Path(__file__).parent.parent, check=False)
    assert outro.returncode == 3


def test_so_leitura_nao_grava_configuracao_nem_regras(api):
    regra = {"sentido": "saida", "quando": "PADARIA", "operacao": "Comida"}
    assert "erro" not in api.extrato_salvar_regra(regra)  # a regra em si é boa
    api._armazem.bloqueio = "uma troca ficou pela metade"
    assert api.salvar_config({"tema": "escuro"})["erro"] == "uma troca ficou pela metade"
    assert api.extrato_salvar_regra({**regra, "quando": "MERCADO"})["erro"] == "uma troca ficou pela metade"
    reaberto = Api()
    quandos = [r["quando"] for r in reaberto._regras()]
    assert reaberto._cfg["tema"] != "escuro" and "PADARIA" in quandos and "MERCADO" not in quandos


def test_limpeza_dos_modelos_nao_roda_no_so_leitura(api):
    pasta = config.pasta_dados() / esquema.PASTA_MODELOS
    pasta.mkdir(parents=True)
    (pasta / "a1b2c3d4e5f6.pdf").write_bytes(b"%PDF")  # parece sem uso no meio de uma troca
    api._armazem.bloqueio = "uma troca ficou pela metade"
    api.modelos_listar()
    assert (pasta / "a1b2c3d4e5f6.pdf").exists()


def test_arquivo_que_sumiu_na_troca_mantem_so_leitura(tmp_path):
    from omac.dados.arquivo import DIARIO, recuperar_pendentes
    (tmp_path / DIARIO).write_text(json.dumps({"trocas": [{"arquivo": "contatos.json", "tinha": True}]}))
    assert "pela metade" in recuperar_pendentes(tmp_path)
    assert (tmp_path / DIARIO).exists()


def test_limpeza_so_apaga_antes_do_omac(tmp_path):
    from omac.dados.arquivo import recuperar_pendentes
    (tmp_path / "minha-planilha.xlsx.antes").write_text("meu")
    (tmp_path / "fotos").mkdir()
    (tmp_path / "fotos" / "x.jpg.antes").write_text("meu")
    (tmp_path / "contatos.json.antes").write_text("sobra")
    recuperar_pendentes(tmp_path)
    assert (tmp_path / "minha-planilha.xlsx.antes").exists() and (tmp_path / "fotos" / "x.jpg.antes").exists()
    assert not (tmp_path / "contatos.json.antes").exists()


@pytest.mark.parametrize("versao", ["1.5.0", "1.20.2"])
def test_backup_sem_contatos_de_qualquer_versao_nao_traz_a_1_5(api, tmp_path, versao):
    _, completo = preparar_copia(api, tmp_path)
    (config.pasta_dados() / "whatsapp.json").write_text(json.dumps({"contatos": {"1": {"nome": "Antigo"}}}))
    so_config = _regravar(completo, tmp_path / "c.zip", {}, tirar=[n for n in esquema.DO_BACKUP if n != esquema.CONFIG],
                          manifesto=lambda m: {**m, "arquivos": [esquema.CONFIG], "versao": versao})
    assert "erro" not in api.backup_restaurar(str(so_config))
    assert Api().contatos_listar()["contatos"] == []


@pytest.mark.parametrize("trocar", [
    lambda d: d["contatos"][0].update(responsaveis=[{}]),
    lambda d: d["contatos"][0].update(responsaveis="mãe"),
])
def test_responsavel_estragado_e_recusado(api, tmp_path, trocar):
    pessoa, completo = preparar_copia(api, tmp_path)
    with zipfile.ZipFile(completo) as z:
        dados = json.loads(z.read(esquema.CONTATOS))
    trocar(dados)
    ruim = _regravar(completo, tmp_path / "r.zip", {esquema.CONTATOS: json.dumps(dados)})
    assert "defeito" in api.backup_restaurar(str(ruim))["erro"]


def test_versao_estragada_no_manifesto_e_recusada(api, tmp_path):
    _, completo = preparar_copia(api, tmp_path)
    ruim = _regravar(completo, tmp_path / "v.zip", {}, manifesto=lambda m: {**m, "versao": "1.5.0danificada"})
    assert "não é um backup" in api.backup_restaurar(str(ruim))["erro"]


# --- 4ª revisão do Codex ----------------------------------------------------------------------


def test_data_em_outro_formato_iso_e_recusada():
    assert bk._campo_bom("2026-12-17", bk.DATA)
    assert not bk._campo_bom("2026-W01-1", bk.DATA) and not bk._campo_bom("20261217", bk.DATA)


def test_backup_automatico_bloqueado_diz_o_motivo(api, tmp_path):
    pasta = tmp_path / "copias"
    pasta.mkdir()
    api.salvar_config({"backup_pasta": str(pasta), "backup_automatico": True})
    api._armazem.bloqueio = "uma troca ficou pela metade"
    r = api.backup_verificar()
    assert r["falhou"] and "uma troca ficou pela metade" in r["erro"]
    assert list(pasta.iterdir()) == []


def test_antes_alheio_na_pasta_dos_modelos_fica(tmp_path):
    from omac.dados.arquivo import recuperar_pendentes
    modelos = tmp_path / esquema.PASTA_MODELOS
    modelos.mkdir()
    (modelos / "meu contrato.docx.antes").write_text("meu")
    (modelos / "a1b2c3d4e5f6.pdf.antes").write_text("sobra")
    recuperar_pendentes(tmp_path)
    assert (modelos / "meu contrato.docx.antes").exists() and not (modelos / "a1b2c3d4e5f6.pdf.antes").exists()


def test_regras_sao_lidas_dentro_da_trava(api):
    """A regra nova é calculada sobre o que está gravado na hora de gravar, não antes."""
    import threading
    regra = {"sentido": "saida", "quando": "PADARIA", "operacao": "Comida"}
    pronto = threading.Event()
    with api._armazem.trava():
        t = threading.Thread(target=lambda: (api.extrato_salvar_regra(regra), pronto.set()))
        t.start()
        assert not pronto.wait(0.2)
        from omac.extrato import regras as rg
        rg.salvar(config.caminho_regras(), [*api._regras(), rg.validar({**regra, "quando": "MERCADO"})])
    t.join(5)
    quandos = [r["quando"] for r in api._regras()]
    assert "PADARIA" in quandos and "MERCADO" in quandos


# --- 5ª revisão do Codex ----------------------------------------------------------------------


@pytest.mark.parametrize("alca, erro, espera", [
    (None, 5, "erro 5 do Windows"),   # ACCESS_DENIED: não abre
    (42, 183, "já está aberto"),      # ALREADY_EXISTS: não abre e solta a alça
    (42, 0, ""),                      # o primeiro: abre
])
def test_mutex_do_windows(monkeypatch, tmp_path, alca, erro, espera):
    """O kernel32 do Windows simulado (funções comuns aceitam restype/argtypes)."""
    import ctypes
    from types import SimpleNamespace

    from omac import sistema
    fechados = []

    def criar(*_):
        return alca

    def fechar(a):
        fechados.append(a)

    monkeypatch.setattr(sistema.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "WinDLL", lambda *a, **k: SimpleNamespace(CreateMutexW=criar, CloseHandle=fechar),
                        raising=False)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: erro, raising=False)
    monkeypatch.setattr(sistema, "_TRAVA_INSTANCIA", None)
    motivo = sistema.travar_instancia(tmp_path)
    assert (espera in motivo) if espera else motivo == ""
    assert fechados == ([42] if erro == 183 else [])


def test_extensoes_dos_modelos_batem():
    from omac.modelos import modelos as md
    assert set(md.TIPOS) == set(esquema.EXTENSOES_DE_MODELO)


def test_limpeza_dos_modelos_so_com_nome_de_modelo(tmp_path):
    from omac.dados.arquivo import recuperar_pendentes
    modelos = tmp_path / esquema.PASTA_MODELOS
    modelos.mkdir()
    for nome in ("contatos.json.antes", "abcdef012345.xlsx.antes", "abcdef012345.pdf.antes"):
        (modelos / nome).write_text("x")
    recuperar_pendentes(tmp_path)
    assert sorted(p.name for p in modelos.iterdir()) == ["abcdef012345.xlsx.antes", "contatos.json.antes"]

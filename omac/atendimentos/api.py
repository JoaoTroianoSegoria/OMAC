"""Parte da API que cuida da ficha de atendimentos (antes "Pagamentos")."""

from __future__ import annotations

from datetime import date

from ..contatos import contatos as ct
from ..dados import esquema
from ..inicio.registro import widget
from ..mensagens import historico as hs
from ..nucleo import ApiBase, seguro
from ..texto import nome_limpo, normalizar
from ..tratamentos import orto
from ..whatsapp import catalogo as cat
from . import exportar as exp
from . import ficha as fc
from . import listas as lst


class AtendimentosApi(ApiBase):
    def _atendimentos(self) -> list[dict]:
        return self._armazem.ler(esquema.ATENDIMENTOS)["atendimentos"]

    def _organizar(self, atendimentos: list[dict], hoje: date) -> dict:
        """De cada atendimento: a nota ligada, a situação da nota e o mês em que aparece na ficha.

        As notas são ligadas todas de uma vez (todas as listas e meses): a competência pode ser do
        mês do atendimento ou do pagamento (1.17.0), e cada nota vale para um atendimento só.
        Devolve {"por_id": {id: {...}}, "notas_lidas": bool, "notas_sem_ler": bool (há pasta, mas
        não deu para ler tudo), "nota_presa": o PDF que não abriu, "valores": {número: centavos}, "competencias": {número: "AAAA-MM-DD"}}.
        """
        leitura = self._servico_notas.completa()
        notas = None if leitura is None else leitura.notas
        sem_ler = notas is None and bool(self._cfg["pasta_notas"])
        nomes = ct.nomes(self._armazem.ler(esquema.CONTATOS)["contatos"])
        anos_com_notas = {n.competencia.year for n in notas or []}
        ligadas = fc.ligar_notas(atendimentos, {a["id"]: nomes.get(a["contato_id"], "") for a in atendimentos},
                                 notas) if notas else {}
        por_id = {}
        for a in atendimentos:
            numero = ligadas.get(a["id"])
            nota = fc.situacao_da_nota(a, numero, sem_ler)
            pendente = fc.pendencia(a, nota, int(a["data"][:4]) in anos_com_notas)
            por_id[a["id"]] = {"nota_numero": numero, "nota_situacao": nota, "pendente": pendente,
                               "mes": fc.mes_na_ficha(a, pendente, hoje)}
        ultima = self._servico_notas.ultima()
        presos = ultima.sem_acesso if sem_ler and ultima else []
        return {"por_id": por_id, "notas_lidas": notas is not None, "notas_sem_ler": sem_ler,
                "nota_presa": presos[0] if presos else "",
                "valores": {n.numero: int(round(n.valor * 100)) for n in notas or []},
                "competencias": {n.numero: n.competencia.isoformat() for n in notas or []}}

    def _vista_ficha(self, atendimentos: list[dict], ano: int, mes: int, org: dict, hoje: date,
                     da_lista=None) -> list[dict]:
        """Os atendimentos que aparecem na ficha do mês, prontos para a tela: os do mês e os
        pendentes de meses antes (no mês atual) ou pagos depois (no mês do pagamento).
        `da_lista(a)` escolhe quais vão para a tela."""
        chave = f"{ano:04d}-{mes:02d}"
        nomes = ct.nomes(self._armazem.ler(esquema.CONTATOS)["contatos"])
        avaliacoes = hs.ultimas_por_paciente(self._mensagens_enviadas(), cat.AVALIACAO)
        lista = []
        for a in atendimentos:
            info = org["por_id"][a["id"]]
            if info["mes"] != chave or (da_lista and not da_lista(a)):
                continue
            numero = info["nota_numero"]
            competencia = org["competencias"].get(numero, "")
            confirmado = bool(a["pago_em"]) and a["pago_confirmado"]
            lista.append({
                **a,
                "nome": nomes.get(a["contato_id"], "(contato apagado)"),
                "situacao": fc.situacao(a, hoje),
                "forma_texto": fc.forma_por_extenso(a),
                "nota_numero": numero,
                "nota_valor_centavos": org["valores"].get(numero),
                "nota_situacao": info["nota_situacao"],
                "de_outro_mes": fc.de_outro_mes(a, info["pendente"], chave),
                "avaliacao_em": avaliacoes.get(a["contato_id"], ""),  # 1.18.0: último pedido de avaliação
                # Dia do pagamento (1.17.0): pago sem a data escolhida, e a nota que diz outro dia.
                "pago_sem_data": bool(a["pago_em"]) and not a["pago_confirmado"],
                "nota_competencia": competencia if _dia_valido(a, competencia, hoje) else "",
                "nota_outra_data": competencia if confirmado and competencia != a["pago_em"]
                and _dia_valido(a, competencia, hoje) else "",
            })
        lista.sort(key=lambda a: (a["data"], normalizar(a["nome"])))
        return lista

    def _lista_ficha(self, ano: int, mes: int, lista_id: str = "") -> dict:
        hoje = self._hoje()
        dados = self._armazem.ler(esquema.ATENDIMENTOS)
        atendimentos = dados["atendimentos"]
        listas = lst.todas(dados)
        lista_id = lst.certa(lista_id, listas)
        org = self._organizar(atendimentos, hoje)
        lista = self._vista_ficha(atendimentos, ano, mes, org, hoje, lambda a: lst.da(a, listas) == lista_id)
        chave = f"{ano:04d}-{mes:02d}"
        mes_de = lambda a: org["por_id"][a["id"]]["mes"]  # noqa: E731
        da_lista = lst.filtrar(atendimentos, listas, lista_id)
        # Os deste mês que estão em outra lista do mês (pendentes ou pagos depois): a faixa avisa.
        foram: dict[str, int] = {}
        for a in da_lista:
            if a["data"][:7] == chave and mes_de(a) != chave:
                foram[mes_de(a)] = foram.get(mes_de(a), 0) + 1
        contatos = self._armazem.ler(esquema.CONTATOS)["contatos"]
        nomes = ct.nomes(contatos)
        tratamentos = self._armazem.ler(esquema.TRATAMENTOS)["tratamentos"]
        return {
            "ano": ano,
            "mes": mes,
            "lista_id": lista_id,
            "listas": [{**item, "qtd": sum(mes_de(a) == chave for a in lst.filtrar(atendimentos, listas, item["id"])),
                        "total": len(lst.filtrar(atendimentos, listas, item["id"]))} for item in listas],
            "atendimentos": lista,
            "totais": fc.totais(lista),
            "meses": _contar_meses(mes_de(a) for a in da_lista),
            "foram_para": [{"ano": int(m[:4]), "mes": int(m[5:7]), "qtd": n} for m, n in sorted(foram.items())],
            "sem_data": {"qtd": sum(a["pago_sem_data"] for a in lista),
                         "com_nota": sum(a["pago_sem_data"] and bool(a["nota_competencia"]) for a in lista)},
            "nomes": sorted(nomes.values(), key=normalizar),
            # Paciente de orto em tratamento escolhido no campo já vem com a manutenção e o valor.
            "orto": {nomes[t["contato_id"]]: t["valor_centavos"] for t in tratamentos
                     if t["contato_id"] in nomes and orto.situacao(t) == orto.ATIVO},
            "notas_lidas": org["notas_lidas"],
            "notas_sem_ler": org["notas_sem_ler"],
            "nota_presa": org["nota_presa"],
            "sem_nota_por_padrao": sorted(fc.SEM_NOTA_POR_PADRAO),
        }

    def _mes_do_atendimento(self, atendimento_id: str) -> str:
        """"AAAA-MM" da lista em que o atendimento aparece agora ("" se não existe)."""
        atendimentos = self._atendimentos()
        info = self._organizar(atendimentos, self._hoje())["por_id"].get(atendimento_id)
        return info["mes"] if info else ""

    def _lista_com_saida(self, atendimento_id: str, ano: int, mes: int, lista_id: str, nome: str = "") -> dict:
        """A lista do mês aberto; se o atendimento mexido foi para a lista de outro mês, diz qual."""
        r = self._lista_ficha(ano, mes, lista_id)
        agora = self._mes_do_atendimento(atendimento_id)
        if agora and agora != f"{ano:04d}-{mes:02d}":
            r["saiu"] = {"nome": nome, "ano": int(agora[:4]), "mes": int(agora[5:7])}
        return r

    def _editar_ficha(self, mudar) -> None:
        with self._armazem.editar(esquema.ATENDIMENTOS) as d:
            atendimentos = d["atendimentos"]
            mudar(atendimentos)

    @seguro
    def atendimentos_listar(self, ano: int, mes: int, lista_id: str = ""):
        return self._lista_ficha(int(ano), int(mes), lista_id)

    # --- Listas (Brasília, São Paulo…) -----------------------------------------------------

    def _mudar_listas(self, mudar) -> str:
        with self._armazem.editar(esquema.ATENDIMENTOS) as d:
            return mudar(d)

    @seguro
    def atendimentos_lista_criar(self, nome: str, ano: int, mes: int):
        nova = self._mudar_listas(lambda d: lst.criar(d, nome)["id"])
        return self._lista_ficha(int(ano), int(mes), nova)

    @seguro
    def atendimentos_lista_renomear(self, lista_id: str, nome: str, ano: int, mes: int):
        self._mudar_listas(lambda d: lst.renomear(d, lista_id, nome))
        return self._lista_ficha(int(ano), int(mes), lista_id)

    @seguro
    def atendimentos_lista_apagar(self, lista_id: str, ano: int, mes: int):
        self._mudar_listas(lambda d: lst.apagar(d, lista_id))
        return self._lista_ficha(int(ano), int(mes))

    @seguro
    def atendimentos_salvar(self, dados: dict, atendimento_id: str | None = None):
        """O paciente é escolhido pelo nome: um nome que não existe vira contato novo.

        Devolve a lista do mês em que o atendimento salvo aparece, que pode ser outro mês.
        `dados["vendo"]` ("AAAA-MM", a lista aberta na tela): quem estava nela e só resolveu a
        pendência (pagou, nota emitida) não leva a tela junto; a resposta diz para onde ele foi.
        """
        hoje = self._hoje()
        if not " ".join(str(dados.get("nome") or "").split()):
            return {"erro": "Diga o nome do paciente."}
        fc.validar(dados)  # antes de criar um contato para um atendimento que nem vai ser salvo
        salvo = {}
        vendo = str(dados.get("vendo") or "")
        antes_data = fc.buscar(self._atendimentos(), atendimento_id)["data"][:7] if atendimento_id else ""
        antes_mes = self._mes_do_atendimento(atendimento_id) if atendimento_id else ""
        # Contato (novo, se for o caso), atendimento e o Atendido da ortodontia gravam juntos: um erro
        # não deixa só parte (e salvar de novo não duplica o atendimento).
        with self._armazem.editar_juntos(esquema.CONTATOS, esquema.ATENDIMENTOS, esquema.TRATAMENTOS) as (dc, d, dt):
            contato = self._contato_do_atendimento(dc["contatos"], dados, hoje)
            atendimentos, listas = d["atendimentos"], lst.todas(d)
            if atendimento_id:
                atendimento = fc.alterar(atendimentos, atendimento_id, contato["id"], dados, hoje)
            else:
                atendimento = fc.adicionar(atendimentos, contato["id"], dados, hoje)
            # Sem "lista_id" (uma tela antiga), o alterado fica onde estava e o novo vai para a primeira.
            if "lista_id" in dados or not atendimento_id:
                atendimento["lista_id"] = lst.certa(dados.get("lista_id"), listas)
            salvo.update(atendimento, lista_id=lst.da(atendimento, listas))
            marcado = self._atendido_pela_ficha(dt["tratamentos"], contato["id"], salvo, hoje)
        agora = self._mes_do_atendimento(salvo["id"])
        fica = bool(vendo) and antes_mes == vendo and salvo["data"][:7] == antes_data
        destino = vendo if fica else agora
        r = self._lista_ficha(int(destino[:4]), int(destino[5:7]), salvo["lista_id"])
        if fica and agora != vendo:
            r["saiu"] = {"nome": contato["nome"], "ano": int(agora[:4]), "mes": int(agora[5:7])}
        return {**r, "atendido_marcado": contato["nome"] if marcado else ""}

    @staticmethod
    def _contato_do_atendimento(contatos: list[dict], dados: dict, hoje: date) -> dict:
        """O contato que a tela mandou (`contato_id`, ao alterar um atendimento) se o nome continua
        o dele; senão, pelo nome. Nomes iguais sem acento são a mesma pessoa ("José Silva" =
        "Jose Silva"): é proposital, as fichas vêm de planilhas digitadas à mão. Dois pacientes
        homônimos se diferenciam pelo nome (um sobrenome a mais)."""
        escolhido = next((c for c in contatos if c["id"] == dados.get("contato_id")), None)
        if escolhido and normalizar(escolhido["nome"]) == normalizar(nome_limpo(dados.get("nome"))):
            return escolhido
        return ct.obter(contatos, dados.get("nome"), "", hoje)

    @staticmethod
    def _atendido_pela_ficha(tratamentos: list[dict], contato_id: str, atendimento: dict, hoje: date) -> bool:
        """Atendimento de manutenção de quem está em Tratamentos: marca o Atendido do mês, com o dia
        do atendimento. Só marca (nunca desmarca) e não mexe em mês já marcado. Mexe em
        `tratamentos` (gravado junto com o atendimento)."""
        if "MANUTENCAO" not in normalizar(atendimento.get("tratamento") or ""):
            return False
        dia = atendimento["data"]
        if dia > hoje.isoformat():
            return False
        t = orto.do_contato(tratamentos, contato_id)
        if t is None or orto.situacao(t) == orto.FINALIZADO or dia[:7] in t["atendidos"]:
            return False
        t["atendidos"] = {**t["atendidos"], dia[:7]: dia}
        return True

    # --- Cobrar pelo WhatsApp (só quem ainda não pagou) -------------------------------------

    @seguro
    def atendimentos_preparar_cobranca(self, atendimento_id: str):
        """O paciente e cada responsável, com a mensagem de cobrança de cada um."""
        a = fc.buscar(self._armazem.ler(esquema.ATENDIMENTOS)["atendimentos"], atendimento_id)
        contatos = self._lista_de_contatos()
        paciente = ct.buscar(contatos, a["contato_id"])
        dia = date.fromisoformat(a["data"])
        destinos = [{**d, "mensagem": cat.cobranca(self._cfg, d["nome"], d["papel"], paciente["nome"], dia,
                                                    a.get("tratamento", ""), a.get("valor_centavos"))}
                    for d in ct.destinos(contatos, paciente)]
        precisa_pix = any(cat.usa(self._cfg, cat.COBRANCA, v, "chave-pix") for v in (cat.PACIENTE, cat.RESPONSAVEL))
        return {"id": a["id"], "contato_id": paciente["id"], "nome": paciente["nome"], "data": a["data"], "tratamento": a.get("tratamento", ""),
                "valor_centavos": a.get("valor_centavos"), "destinos": destinos,
                "escolhido": ct.destino_escolhido(contatos, paciente)["contato_id"],
                "sem_pix": precisa_pix and not self._cfg.get("chave_pix", "").strip()}

    @seguro
    def atendimentos_cobrar(self, atendimento_id: str, destino_id: str, telefone: str, mensagem: str):
        a = fc.buscar(self._armazem.ler(esquema.ATENDIMENTOS)["atendimentos"], atendimento_id)
        return self._mensagem_para(a["contato_id"], destino_id, telefone, mensagem) or {}

    # --- Pedir avaliação no Google (1.18.0, quem já pagou) -----------------------------------

    @seguro
    def atendimentos_preparar_avaliacao(self, atendimento_id: str):
        """O paciente e cada responsável, com o pedido de avaliação de cada um."""
        a = fc.buscar(self._atendimentos(), atendimento_id)
        contatos = self._lista_de_contatos()
        paciente = ct.buscar(contatos, a["contato_id"])
        destinos = [{**d, "mensagem": cat.avaliacao(self._cfg, d["nome"], d["papel"], paciente["nome"])}
                    for d in ct.destinos(contatos, paciente)]
        return {"id": a["id"], "contato_id": paciente["id"], "nome": paciente["nome"], "destinos": destinos,
                "escolhido": ct.destino_escolhido(contatos, paciente)["contato_id"],
                "pedida_em": hs.ultimas_por_paciente(self._mensagens_enviadas(), cat.AVALIACAO).get(paciente["id"], "")}

    @seguro
    def atendimentos_avaliar(self, atendimento_id: str, destino_id: str, telefone: str, mensagem: str):
        a = fc.buscar(self._atendimentos(), atendimento_id)
        return self._mensagem_para(a["contato_id"], destino_id, telefone, mensagem) or {}

    @seguro
    def atendimentos_marcar_pago(self, atendimento_id: str, pago: bool, ano: int, mes: int, lista_id: str = "",
                                 dia: str = ""):
        """`dia` (1.17.0): o dia do pagamento escolhido na confirmação (ou para dar a data a quem está sem)."""
        hoje = self._hoje()
        self._editar_ficha(lambda lista: fc.marcar_pago(fc.buscar(lista, atendimento_id), bool(pago), hoje, dia))
        a = fc.buscar(self._atendimentos(), atendimento_id)
        nome = self._nomes_dos_contatos().get(a["contato_id"], "")
        return self._lista_com_saida(atendimento_id, int(ano), int(mes), lista_id, nome)

    @seguro
    def atendimentos_usar_datas_das_notas(self, ano: int, mes: int, lista_id: str = ""):
        """Os pagos sem a data do pagamento (antes da 1.17.0) da lista aberta ganham a competência da
        nota de cada um. Quem não tem nota continua sem data, para escolher na linha."""
        ano, mes = int(ano), int(mes)
        datas = {a["id"]: a["nota_competencia"] for a in self._lista_ficha(ano, mes, lista_id)["atendimentos"]
                 if a["pago_sem_data"] and a["nota_competencia"]}
        hoje = self._hoje()

        def mudar(lista):
            for a in lista:
                if a["id"] in datas:
                    fc.marcar_pago(a, True, hoje, datas[a["id"]])

        if datas:
            self._editar_ficha(mudar)
        return {**self._lista_ficha(ano, mes, lista_id), "datas_usadas": len(datas)}

    @seguro
    def atendimentos_apagar(self, atendimento_id: str, ano: int, mes: int, lista_id: str = ""):
        apagado = {}

        def mudar(lista):
            a = fc.buscar(lista, atendimento_id)
            lista.remove(a)
            apagado.update(a)

        self._editar_ficha(mudar)
        nome = self._nomes_dos_contatos().get(apagado["contato_id"], "")
        return {**self._lista_ficha(int(ano), int(mes), lista_id), "apagado": apagado, "apagado_nome": nome}

    @seguro
    def atendimentos_restaurar(self, atendimento: dict, ano: int, mes: int, lista_id: str = ""):
        self._editar_ficha(lambda lista: fc.restaurar(lista, atendimento))
        return self._lista_ficha(int(ano), int(mes), lista_id)

    @seguro
    def atendimentos_exportar(self, ano: int, mes: int, lista_id: str = ""):
        """A planilha (para imprimir) é da lista aberta. Com mais de uma lista, o nome dela vai no
        nome do arquivo e no alto da folha impressa."""
        ano, mes = int(ano), int(mes)
        dados = self._armazem.ler(esquema.ATENDIMENTOS)
        listas = lst.todas(dados)
        lista_id = lst.certa(lista_id, listas)
        hoje = self._hoje()
        org = self._organizar(dados["atendimentos"], hoje)
        lista = self._vista_ficha(dados["atendimentos"], ano, mes, org, hoje, lambda a: lst.da(a, listas) == lista_id)
        if any(a["nota_situacao"] == fc.CONFERIR for a in lista):
            qual = f"o PDF “{org['nota_presa']}”" if org["nota_presa"] else "a pasta das notas"
            return {"erro": f"Não consegui ler {qual}, e a coluna das notas sairia errada. Confira e exporte de novo."}
        nome_lista = lst.nome_de(listas, lista_id) if len(listas) > 1 else ""
        destino = self._dialogo_salvar(exp.nome_sugerido(ano, mes, nome_lista), "xlsx", "Planilha do Excel")
        if destino is None:
            return {"cancelado": True}
        try:
            salvo = exp.exportar(lista, destino, ano, mes, nome_lista)
        except PermissionError:
            return {"erro": "Não consegui salvar: o arquivo está aberto no Excel? Feche e tente de novo."}
        self._mudar_cfg({"pasta_saida": str(salvo.parent)})
        return {"caminho": str(salvo), "qtd": len(lista)}

    # --- Widget do Início --------------------------------------------------------------------

    @widget("atendimentos", "Atendimentos do mês", ordem=40)
    def _widget_atendimentos(self, hoje: date) -> dict:
        # A ficha do mês já traz os pendentes dos meses antes (1.16.0): eles entram nos totais.
        atendimentos = self._atendimentos()
        lista = self._vista_ficha(atendimentos, hoje.year, hoje.month, self._organizar(atendimentos, hoje), hoje)
        return {**fc.totais(lista), "qtd": len(lista)}


def _contar_meses(chaves) -> list[tuple[int, int, int]]:
    """[(ano, mês, quantidade)] das listas com atendimento, do mês mais antigo ao mais novo."""
    contagem: dict[str, int] = {}
    for chave in chaves:
        contagem[chave] = contagem.get(chave, 0) + 1
    return [(int(c[:4]), int(c[5:7]), n) for c, n in sorted(contagem.items())]


def _dia_valido(atendimento: dict, dia: str, hoje: date) -> bool:
    """O dia serve como dia do pagamento: nem antes do atendimento, nem depois de hoje."""
    return bool(dia) and atendimento["data"] <= dia <= hoje.isoformat()

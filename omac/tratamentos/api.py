"""Parte da API que cuida dos tratamentos de ortodontia (antes "Agendamentos").

O nome e o telefone vêm do contato; aqui ficam só a manutenção, a situação, o confere,
o atendido de cada mês e o histórico. Criar, alterar e apagar é pela janela de contato.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

from ..contatos import contatos as ct
from ..dados import esquema
from ..inicio.registro import widget
from ..nucleo import ApiBase, seguro
from ..texto import normalizar
from ..whatsapp import catalogo as cat
from . import mensagens as msg
from . import orto


class TratamentosApi(ApiBase):
    def _tratamentos_e_contatos(self) -> tuple[list[dict], dict[str, dict]]:
        tratamentos = self._armazem.ler(esquema.TRATAMENTOS)["tratamentos"]
        contatos = {c["id"]: c for c in self._armazem.ler(esquema.CONTATOS)["contatos"]}
        # Um tratamento sem contato (arquivo mexido à mão) não pode derrubar a tela.
        return [t for t in tratamentos if t["contato_id"] in contatos], contatos

    def _vista_tratamentos(self) -> dict:
        hoje = date.today()
        tratamentos, contatos = self._tratamentos_e_contatos()
        lista_contatos = list(contatos.values())

        def vista(t: dict) -> dict:
            c = contatos[t["contato_id"]]
            return {**t, "nome": c["nome"], "telefone": c["telefone"], "situacao": orto.situacao(t),
                    "destino": ct.destino_escolhido(lista_contatos, c),
                    # Todos os responsáveis, para a lista mostrar (não só quem recebe as mensagens).
                    "responsaveis": [{"contato_id": d["contato_id"], "nome": d["nome"], "papel": d["papel"]}
                                     for d in ct.destinos(lista_contatos, c)[1:]]}

        ordenados = sorted(tratamentos, key=lambda t: normalizar(contatos[t["contato_id"]]["nome"]))
        mes, proximo = hoje.isoformat()[:7], orto.proximo_mes(hoje)
        na_situacao = lambda s: [t for t in ordenados if orto.situacao(t) == s]  # noqa: E731
        return {
            "ano": hoje.year,
            "mes": hoje.month,
            "proximo_mes": proximo,
            "ativos": [{**vista(t), "agendado": orto.agendado_no_mes(t, hoje), "atendido": orto.atendido_no_mes(t, hoje),
                        "agendado_antes": orto.agendado_antes(t, hoje), "consulta": orto.consulta_no_mes(t, mes),
                        "proximo": {"agendado": t["agendado_para"] == proximo,
                                    "consulta": orto.consulta_no_mes(t, proximo)}}
                       for t in na_situacao(orto.ATIVO)],
            # A alta que acaba primeiro aparece primeiro.
            "altas": [{**vista(t), "terminou": orto.alta_terminou(t, hoje)}
                      for t in sorted(na_situacao(orto.ALTA), key=lambda t: t["alta_fim"])],
            "finalizados": [vista(t) for t in na_situacao(orto.FINALIZADO)],
        }

    def _mudar_tratamento(self, tratamento_id: str, mudar) -> dict:
        with self._armazem.editar(esquema.TRATAMENTOS) as d:
            mudar(orto.buscar(d["tratamentos"], tratamento_id))
        return self._vista_tratamentos()

    @seguro
    def tratamentos_listar(self):
        return self._vista_tratamentos()

    @seguro
    def tratamentos_voltar_ao_tratamento(self, tratamento_id: str):
        return self._mudar_tratamento(tratamento_id, orto.voltar_ao_tratamento)

    @seguro
    def tratamentos_marcar(self, tratamento_id: str, agendado: bool, dia: str = ""):
        """O Agendado deste mês; `dia` (AAAA-MM-DD, opcional) é o dia da consulta."""
        return self._mudar_tratamento(tratamento_id,
                                      lambda t: orto.marcar_agendado(t, bool(agendado), date.today(), dia))

    @seguro
    def tratamentos_agendar_proximo(self, tratamento_id: str, agendado: bool, dia: str = ""):
        """Deixa o mês seguinte já agendado: quando ele chegar, o Agendado vem marcado."""
        return self._mudar_tratamento(tratamento_id,
                                      lambda t: orto.agendar_proximo(t, bool(agendado), date.today(), dia))

    @seguro
    def tratamentos_marcar_atendido(self, tratamento_id: str, mes: str, atendido: bool):
        """`mes` é "AAAA-MM". Devolve a lista e o histórico, que mudam juntos."""
        return self._mudar_tratamento(
            tratamento_id, lambda t: orto.marcar_atendido(t, str(mes)[:7], bool(atendido), date.today()))

    @seguro
    def tratamentos_historico(self, ano: int, mes: int, quantos: int = 6):
        """O mês pedido e os anteriores (`quantos` ao todo): uma linha por paciente, com a situação em cada
        mês, o dia em que veio no mês pedido e se já tinha finalizado nele. `contagem` é da roda dos meses."""
        hoje = date.today()
        meses = orto.meses_ate(int(ano), int(mes), max(1, min(int(quantos), 12)))
        chave = orto.chave_do_mes(*meses[-1])
        tratamentos, contatos = self._tratamentos_e_contatos()
        linhas = []
        for t in sorted(tratamentos, key=lambda t: normalizar(contatos[t["contato_id"]]["nome"])):
            celulas = [orto.situacao_no_mes(t, a, m, hoje) for a, m in meses]
            # Fica de fora quem não era paciente em nenhum desses meses, ou já tinha finalizado em todos.
            if any(c not in (orto.FORA, orto.TERMINOU) for c in celulas) or (
                    t["finalizado_em"][:7] in [orto.chave_do_mes(a, m) for a, m in meses]):
                linhas.append({"id": t["id"], "nome": contatos[t["contato_id"]]["nome"],
                               "situacao": orto.situacao(t), "meses": celulas, "dia": orto.dia_que_veio(t, chave),
                               "finalizado_em": t["finalizado_em"] if orto.finalizado_no_mes(t, chave) else ""})
        colunas = []
        for i, (a, m) in enumerate(meses):
            do_mes = [linha["meses"][i] for linha in linhas]
            colunas.append({"ano": a, "mes": m, "chave": orto.chave_do_mes(a, m),
                            "veio": do_mes.count(orto.VEIO),
                            "esperados": sum(c in (orto.VEIO, orto.NAO_VEIO, orto.FALTA_VIR) for c in do_mes)})
        vieram = Counter(m for t in tratamentos for m in t["atendidos"])
        return {"meses": colunas, "pacientes": linhas, "hoje": orto.chave_do_mes(hoje.year, hoje.month),
                "contagem": [[int(m[:4]), int(m[5:7]), n] for m, n in sorted(vieram.items())]}

    @seguro
    def tratamentos_historico_paciente(self, tratamento_id: str):
        tratamentos, contatos = self._tratamentos_e_contatos()
        t = orto.buscar(tratamentos, tratamento_id)
        return {"id": t["id"], "nome": contatos[t["contato_id"]]["nome"],
                **orto.historico_do_paciente(t, date.today())}

    # --- Mensagens -------------------------------------------------------------------------

    @seguro
    def tratamentos_preparar_mensagens(self, tratamento_id: str):
        """Uma lista de destinos (o paciente e cada responsável), cada um com as mensagens.

        Quem já foi agendado ou atendido neste mês ganha duas opções de manutenção: a deste mês e a do
        mês seguinte, que já vem escolhida (menos se a consulta deste mês ainda vai acontecer)."""
        tratamentos, contatos = self._tratamentos_e_contatos()
        t = orto.buscar(tratamentos, tratamento_id)
        paciente = contatos[t["contato_id"]]
        hoje = date.today()
        proximo = orto.proximo_mes(hoje)
        consulta, do_proximo = orto.proxima_consulta(t, hoje), orto.consulta_no_mes(t, proximo)
        atendido = orto.atendido_no_mes(t, hoje)
        duas = orto.situacao(t) != orto.FINALIZADO and (
            atendido or orto.agendado_no_mes(t, hoje) or t["agendado_para"] == proximo)
        if duas and do_proximo:
            consulta = ""  # a consulta marcada é a do mês seguinte
        destinos = []
        for d in ct.destinos(list(contatos.values()), paciente):
            responsavel = d["nome"] if d["papel"] else ""
            destinos.append({**d, "mensagens": msg.todas(self._cfg, paciente["nome"], hoje, t["valor_centavos"],
                                                         responsavel, consulta, duas, do_proximo)})
        # Para o histórico (1.18.0): qual mensagem do catálogo cada botão manda.
        chaves = {msg.AGENDAR: cat.CONFIRMAR if consulta else cat.AGENDAR,
                  msg.COBRAR: cat.PIX_MANUTENCAO, msg.RETORNO: cat.RETORNO}
        if duas:
            chaves[msg.AGENDAR_PROXIMO] = cat.CONFIRMAR if do_proximo else cat.AGENDAR_PROXIMO
        return {"id": t["id"], "contato_id": paciente["id"], "nome": paciente["nome"], "destinos": destinos,
                "chaves": chaves, "tipos": msg.opcoes(hoje, duas),
                "tipo": msg.AGENDAR_PROXIMO if duas and (atendido or not consulta) else msg.AGENDAR,
                "escolhido": ct.destino_escolhido(list(contatos.values()), paciente)["contato_id"]}

    @seguro
    def tratamentos_enviar(self, tratamento_id: str, destino_id: str, telefone: str, mensagem: str):
        """Guarda o telefone no contato que recebe e lembra a escolha para a próxima vez."""
        tratamentos, _ = self._tratamentos_e_contatos()
        t = orto.buscar(tratamentos, tratamento_id)
        erro = self._mensagem_para(t["contato_id"], destino_id, telefone, mensagem)
        return erro or self._vista_tratamentos()

    # --- Widget do Início --------------------------------------------------------------------

    @widget("tratamentos", "Tratamentos", ordem=30)
    def _widget_tratamentos(self, hoje: date) -> dict:
        anterior = hoje.replace(day=1) - timedelta(days=1)
        tratamentos, contatos = self._tratamentos_e_contatos()
        ativos = [t for t in tratamentos if orto.situacao(t) == orto.ATIVO]
        altas = [t for t in tratamentos if orto.situacao(t) == orto.ALTA]
        semana = (hoje + timedelta(days=7)).isoformat()
        hoje_iso = hoje.isoformat()
        return {
            "ativos": len(ativos),
            # Quem tem consulta hoje e ainda não foi atendido no mês (quem já veio não precisa de aviso).
            "consultas_hoje": [contatos[t["contato_id"]]["nome"] for t in ativos
                               if t["consulta_em"] == hoje_iso and not orto.atendido_no_mes(t, hoje)],
            "agendados": sum(orto.agendado_no_mes(t, hoje) for t in ativos),
            "atendidos": sum(orto.atendido_no_mes(t, hoje) for t in ativos),
            "altas_terminadas": sum(orto.alta_terminou(t, hoje) for t in altas),
            "altas_acabando": [{"nome": contatos[t["contato_id"]]["nome"], "alta_fim": t["alta_fim"]}
                               for t in sorted(altas, key=lambda t: t["alta_fim"])
                               if hoje.isoformat() <= t["alta_fim"] <= semana],
            "nao_vieram_mes_passado": sum(orto.situacao_no_mes(t, anterior.year, anterior.month, hoje) == orto.NAO_VEIO
                                          for t in tratamentos),
        }

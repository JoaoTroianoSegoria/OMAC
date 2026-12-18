"""As mensagens que podem ser mandadas para o paciente ou para o responsável.

Os textos ficam no catálogo (Configurações → Mensagens): cada um tem a versão para o próprio
paciente e a versão para o responsável (que cita o paciente pelo primeiro nome).
"""

from __future__ import annotations

from datetime import date

from ..planilha import MESES
from ..whatsapp import catalogo as cat
from ..whatsapp import variaveis as vr

# As opções da janela de mensagem de Tratamentos
AGENDAR = "agendar"
AGENDAR_PROXIMO = "agendar_proximo"  # só para quem já foi agendado ou atendido neste mês
COBRAR = "cobrar"
RETORNO = "retorno"


def opcoes(hoje: date, duas: bool) -> list[dict]:
    """Os botões da janela. `duas`: a manutenção deste mês e a do mês seguinte, com o nome do mês."""
    manutencao = [{"id": AGENDAR, "rotulo": "Agendar manutenção"}]
    if duas:
        manutencao = [{"id": AGENDAR, "rotulo": f"Manutenção de {MESES[hoje.month - 1].lower()}"},
                      {"id": AGENDAR_PROXIMO, "rotulo": f"Manutenção de {MESES[hoje.month % 12].lower()}"}]
    return [*manutencao, {"id": COBRAR, "rotulo": "Cobrar manutenção"}, {"id": RETORNO, "rotulo": "Agendar retorno"}]


def todas(cfg: dict, nome: str, hoje: date, valor_centavos: int | None, responsavel: str = "",
          consulta: str = "", duas: bool = False, consulta_do_proximo: str = "") -> dict[str, str]:
    """Com o dia da consulta já marcado, "agendar" confirma o dia em vez de pedir um.
    `duas`: também a manutenção do mês seguinte (com o dia dela, se já estiver marcado).
    Sem chave Pix (e com o texto pedindo a chave), "cobrar" vem vazio para a tela pedir a chave."""
    versao = cat.RESPONSAVEL if responsavel else cat.PACIENTE
    v = vr.valores_tratamento(cfg.get("assistente_nome", ""), responsavel or nome, nome, hoje, consulta,
                              valor_centavos, cfg.get("chave_pix", ""))
    sem_pix = not v["chave-pix"] and cat.usa(cfg, cat.PIX_MANUTENCAO, versao, "chave-pix")
    textos = {
        AGENDAR: cat.montar(cfg, cat.CONFIRMAR if consulta else cat.AGENDAR, versao, v),
        COBRAR: "" if sem_pix else cat.montar(cfg, cat.PIX_MANUTENCAO, versao, v),
        RETORNO: cat.montar(cfg, cat.RETORNO, versao, v),
    }
    if duas:
        v = {**v, "dia-da-consulta": vr.data_da_consulta(consulta_do_proximo) if consulta_do_proximo else ""}
        textos[AGENDAR_PROXIMO] = cat.montar(
            cfg, cat.CONFIRMAR if consulta_do_proximo else cat.AGENDAR_PROXIMO, versao, v)
    return textos

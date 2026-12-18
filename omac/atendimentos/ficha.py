"""Ficha de atendimentos: a versão do papel impresso todo mês.

Colunas: paciente | tratamento | data | valor | forma de pagamento | dividido | pago | nota.
O paciente é um contato (`contato_id`); o nome fica só em contatos.json.

"Pago" nunca é apagado nem reescrito na virada do mês: a situação sai das datas.
Marcado é "sim"; em branco é "aguardando" enquanto o mês do atendimento não acabou;
depois disso vira "não". Se pagar depois, é só marcar.
"""

from __future__ import annotations

import uuid
from calendar import monthrange
from datetime import date

from .. import texto as tx
from ..dados import esquema

FORMAS = {
    "pix_pj": "Pix PJ",
    "pix_pf": "Pix PF",
    "dinheiro": "Dinheiro",
    "debito": "Débito",
    "credito": "Crédito",
}
PARCELAS_MAX = 12
TRATAMENTOS_PADRAO = ["Limpeza", "Manutenção", "Botox"]

# Nota: "" = falta (ou achada sozinha na pasta), "ok" = emitida (marcada à mão), "nao_precisa".
NOTA_OK = "ok"
NOTA_NAO_PRECISA = "nao_precisa"
NOTA_FALTA = "falta"  # marcada à mão: falta, mesmo que o automático ache uma nota
NOTAS = {"", NOTA_OK, NOTA_NAO_PRECISA, NOTA_FALTA}  # "" = automático
# Formas em que a nota costuma não ser emitida: já sugerem "não precisa" (dá para trocar).
SEM_NOTA_POR_PADRAO = {"dinheiro", "pix_pf"}

PAGO = "pago"
AGUARDANDO = "aguardando"
NAO_PAGO = "nao_pago"

class AtendimentoInvalido(ValueError):
    """Faltou a data, ou um valor, forma ou parcela não dá para entender."""


def completar(atendimento: dict) -> dict:
    return esquema.completar_item(esquema.ATENDIMENTOS, atendimento)


def _data(texto) -> str:
    if not texto:
        raise AtendimentoInvalido("Preencha a data do atendimento.")
    try:
        return date.fromisoformat(str(texto)).isoformat()
    except ValueError as e:
        raise AtendimentoInvalido("A data do atendimento não existe.") from e


def data_valida(atendimento: dict) -> bool:
    dia = atendimento.get("data")
    try:
        return _data(dia) == dia
    except AtendimentoInvalido:
        return False


def validar(dados: dict) -> dict:
    try:
        valor = tx.valor_em_centavos(dados.get("valor"))
    except tx.ValorInvalido as e:
        raise AtendimentoInvalido(str(e)) from e
    forma = dados.get("forma") or ""
    if forma and forma not in FORMAS:
        raise AtendimentoInvalido("Escolha a forma de pagamento.")
    parcelas = 1
    if forma == "credito":
        try:
            parcelas = int(dados.get("parcelas") or 1)
        except (TypeError, ValueError):
            parcelas = 0
        if not 1 <= parcelas <= PARCELAS_MAX:
            raise AtendimentoInvalido(f"No crédito, divida de 1 a {PARCELAS_MAX} vezes.")
    nota = dados.get("nota") or ""
    if nota not in NOTAS:
        raise AtendimentoInvalido("Escolha a situação da nota.")
    return {
        "tratamento": tx.nome_limpo(dados.get("tratamento")),
        "data": _data(dados.get("data")),
        "valor_centavos": valor,
        "forma": forma,
        "parcelas": parcelas,
        "nota": nota,
    }


# --- Situação ------------------------------------------------------------------------


def situacao(atendimento: dict, hoje: date) -> str:
    if atendimento["pago_em"]:
        return PAGO
    return NAO_PAGO if atendimento["data"][:7] < hoje.isoformat()[:7] else AGUARDANDO


def dia_do_pagamento(texto, data_do_atendimento: str, hoje: date) -> str:
    """O dia do pagamento escolhido: nem antes do atendimento, nem depois de hoje."""
    try:
        dia = date.fromisoformat(str(texto or ""))
    except ValueError as e:
        raise AtendimentoInvalido("Escolha a data do pagamento.") from e
    if dia > hoje:
        raise AtendimentoInvalido("A data do pagamento não pode ser depois de hoje.")
    if dia.isoformat() < data_do_atendimento:
        atendido = date.fromisoformat(data_do_atendimento).strftime("%d/%m/%Y")
        raise AtendimentoInvalido(f"A data do pagamento não pode ser antes do atendimento ({atendido}).")
    return dia.isoformat()


def marcar_pago(atendimento: dict, pago: bool, hoje: date, dia: str | None = None) -> None:
    """`dia` (1.17.0): o dia do pagamento escolhido na tela. Sem ele (tela antiga), vale o dia em que
    foi marcado, como antes, e o atendimento fica "sem data" até alguém confirmar."""
    if not pago:
        atendimento.update(pago_em="", pago_confirmado=False)
    elif dia:
        atendimento.update(pago_em=dia_do_pagamento(dia, atendimento["data"], hoje), pago_confirmado=True)
    else:
        atendimento.update(pago_em=hoje.isoformat(), pago_confirmado=False)


def forma_por_extenso(atendimento: dict) -> str:
    forma = FORMAS.get(atendimento["forma"], "")
    if atendimento["forma"] == "credito":
        parcelas = atendimento["parcelas"]
        return f"{forma} {parcelas}x" if parcelas > 1 else f"{forma} à vista"
    return forma


# --- Nota emitida ----------------------------------------------------------------------


mesmo_paciente = tx.mesma_pessoa


def nota_do_atendimento(atendimento: dict, nome: str, notas: list) -> int | None:
    """Número da nota de um atendimento sozinho (o mesmo de `ligar_notas` com uma lista de um)."""
    return ligar_notas([atendimento], {atendimento["id"]: nome}, notas).get(atendimento["id"])


def ligar_notas(atendimentos: list[dict], nomes: dict[str, str], notas: list) -> dict[str, int]:
    """Qual nota é de qual atendimento: {atendimento_id: número}. Cada nota vale para um só.

    Mesmo paciente, com a competência no mês do atendimento ou no do pagamento (1.17.0: a nota sai com
    a data do pagamento), preferindo o pago e depois o do mesmo mês. Então, nesta ordem (cada etapa para
    todas as notas antes da próxima, para uma reserva não roubar o atendimento de um valor exato):
    1. o atendimento com o mesmo valor da nota (o pago antes, e o mais antigo);
    2. dois a quatro atendimentos cuja soma é o valor da nota (a nota do valor total);
    3. valor diferente (desconto...): o primeiro atendimento pago sem nota, senão o primeiro sem nota.
    Marcado à mão como "não precisa" ou "falta" não recebe nota.
    """
    from collections import Counter
    from itertools import combinations

    # Número em mais de um PDF (1.21.0): não dá para saber qual é o certo, então não liga nenhum
    # (ligar o errado mostraria o valor e a data de outro paciente). A pasta já avisa.
    repetidos = {num for num, qtd in Counter(n.numero for n in notas).items() if qtd > 1}
    notas = [n for n in notas if n.numero not in repetidos]

    # Os nomes são normalizados uma vez só, e os atendimentos de cada nota achados uma vez só
    # (as três etapas só tiram os já ligados): a ficha olha todos os meses (1.16.0).
    # Mesma pessoa sempre começa com o mesmo primeiro nome: cada nota só olha os desse nome nos
    # meses dela (o do atendimento e o do pagamento).
    palavras = {a["id"]: tx.normalizar(nomes.get(a["id"], "")).split() for a in atendimentos}
    por_nome_e_mes: dict[tuple[str, str], list[dict]] = {}
    for a in atendimentos:
        if palavras[a["id"]] and a["nota"] not in (NOTA_NAO_PRECISA, NOTA_FALTA):
            for mes in {a["data"][:7], a["pago_em"][:7]} - {""}:
                por_nome_e_mes.setdefault((palavras[a["id"]][0], mes), []).append(a)
    da_nota: dict[int, list[dict]] = {}

    def candidatos(nota):
        if nota.numero not in da_nota:
            mes, dela = nota.competencia.isoformat()[:7], tx.normalizar(nota.paciente).split()
            mesmo_nome = por_nome_e_mes.get((dela[0], mes), []) if dela else []
            lista = [a for a in mesmo_nome if tx.mesmas_palavras(palavras[a["id"]], dela)]
            da_nota[nota.numero] = sorted(lista, key=lambda a: (not a["pago_em"], a["data"][:7] != mes,
                                                                a["data"], a["id"]))
        return [a for a in da_nota[nota.numero] if a["id"] not in ligados]

    ligados: dict[str, int] = {}
    sobra = sorted(notas, key=lambda n: n.numero)

    def ligar(nota, escolhidos):
        for a in escolhidos:
            ligados[a["id"]] = nota.numero
        sobra.remove(nota)

    centavos = lambda n: int(round(n.valor * 100))
    for nota in list(sobra):
        iguais = [a for a in candidatos(nota) if a["valor_centavos"] == centavos(nota)]
        if iguais:
            ligar(nota, iguais[:1])
    for nota in list(sobra):
        com_valor = [a for a in candidatos(nota) if a["valor_centavos"]][:8]
        achou = next((grupo for k in range(2, min(4, len(com_valor)) + 1) for grupo in combinations(com_valor, k)
                      if sum(a["valor_centavos"] for a in grupo) == centavos(nota)), None)
        if achou:
            ligar(nota, list(achou))
    for nota in list(sobra):
        resto = candidatos(nota)
        if resto:
            ligar(nota, resto[:1])
    return ligados


FALTA = "falta"
CONFERIR = "conferir"  # 1.21.0: a pasta das notas não pôde ser lida inteira; a nota pode já existir


def situacao_da_nota(atendimento: dict, numero_achado: int | None, sem_ler: bool = False) -> str:
    """"ok", "nao_precisa", "falta" ou "conferir". A marcação à mão vale mais; "" (automático) segue
    a pasta. `sem_ler`: as notas não puderam ser lidas, então não dá para dizer que falta."""
    marcada = atendimento["nota"]
    if marcada == NOTA_OK:
        return NOTA_OK
    if marcada == NOTA_NAO_PRECISA:
        return NOTA_NAO_PRECISA
    if marcada == NOTA_FALTA:
        return FALTA
    if sem_ler:
        return CONFERIR
    return NOTA_OK if numero_achado else FALTA


# --- Mês em que aparece (1.16.0) -----------------------------------------------------
#
# Pendente = não pago, ou pago sem a nota (quando a nota é necessária). Na virada do mês o
# pendente passa para a lista do mês atual, e vai passando até resolver. Resolvido, ele fica no
# mês de referência: o do pagamento, se pagou depois; senão, o do atendimento. Nada é gravado:
# sai das datas, como a situação "não pago".

PENDENTE_NAO_PAGO = "nao_pago"
PENDENTE_SEM_NOTA = "sem_nota"
PAGO_DEPOIS = "pago_depois"


def mes_de_referencia(atendimento: dict) -> str:
    """"AAAA-MM" do atendimento, ou do pagamento quando ele foi pago num mês depois."""
    mes, pago = atendimento["data"][:7], atendimento["pago_em"][:7]
    return max(mes, pago) if pago else mes


def pendencia(atendimento: dict, nota_situacao: str, sabe_da_nota: bool = True) -> str:
    """"nao_pago", "sem_nota" ou "" (resolvido). `sabe_da_nota` False (pasta das notas sem esse
    ano, ou sem pasta): a nota achada sozinha não dá para saber, e só a marcada à mão como
    "falta" conta, para a virada do ano não puxar o ano todo para a lista."""
    if not atendimento["pago_em"]:
        return PENDENTE_NAO_PAGO
    if nota_situacao == FALTA and (sabe_da_nota or atendimento["nota"] == NOTA_FALTA):
        return PENDENTE_SEM_NOTA
    return ""


def mes_na_ficha(atendimento: dict, pendente: str, hoje: date) -> str:
    """"AAAA-MM" da lista em que o atendimento aparece."""
    referencia, atual = mes_de_referencia(atendimento), hoje.isoformat()[:7]
    return atual if pendente and referencia < atual else referencia


def de_outro_mes(atendimento: dict, pendente: str, mes: str) -> str:
    """Por que ele está na lista de `mes`, se é de um mês antes: "nao_pago", "sem_nota" ou "pago_depois"."""
    if atendimento["data"][:7] >= mes:
        return ""
    return pendente or PAGO_DEPOIS


# --- Lista ---------------------------------------------------------------------------


def buscar(atendimentos: list[dict], atendimento_id: str) -> dict:
    for a in atendimentos:
        if a["id"] == atendimento_id:
            return a
    raise AtendimentoInvalido("Não encontrei esse atendimento. Ele pode ter sido excluído.")


def adicionar(atendimentos: list[dict], contato_id: str, dados: dict, hoje: date) -> dict:
    novo = completar({**validar(dados), "id": uuid.uuid4().hex, "contato_id": contato_id})
    marcar_pago(novo, bool(dados.get("pago")), hoje, dados.get("pago_dia"))
    atendimentos.append(novo)
    return novo


def alterar(atendimentos: list[dict], atendimento_id: str, contato_id: str, dados: dict, hoje: date) -> dict:
    atendimento = buscar(atendimentos, atendimento_id)
    atendimento.update(validar(dados), contato_id=contato_id)
    # Quem já estava pago mantém o dia, a não ser que a tela mande outro.
    pago, dia = bool(dados.get("pago")), dados.get("pago_dia")
    if pago != bool(atendimento["pago_em"]) or (pago and dia and (dia != atendimento["pago_em"]
                                                                or not atendimento["pago_confirmado"])):
        marcar_pago(atendimento, pago, hoje, dia)
    return atendimento


def restaurar(atendimentos: list[dict], atendimento: dict) -> None:
    """Desfaz uma exclusão."""
    if not any(a["id"] == atendimento.get("id") for a in atendimentos):
        atendimentos.append(completar(atendimento))


def do_mes(atendimentos: list[dict], ano: int, mes: int) -> list[dict]:
    prefixo = f"{ano:04d}-{mes:02d}"
    return sorted((a for a in atendimentos if a["data"][:7] == prefixo), key=lambda a: a["data"])


def meses(atendimentos: list[dict]) -> list[tuple[int, int, int]]:
    """[(ano, mês, quantidade)] dos meses com atendimento, do mais antigo ao mais novo."""
    contagem: dict[tuple[int, int], int] = {}
    for a in atendimentos:
        chave = (int(a["data"][:4]), int(a["data"][5:7]))
        contagem[chave] = contagem.get(chave, 0) + 1
    return [(a, m, n) for (a, m), n in sorted(contagem.items())]


def totais(lista: list[dict]) -> dict:
    """Soma por situação. `lista` já vem com "situacao" e "nota_situacao" de cada atendimento."""
    soma = {PAGO: 0, AGUARDANDO: 0, NAO_PAGO: 0}
    for a in lista:
        soma[a["situacao"]] += a["valor_centavos"] or 0
    return {
        "recebido_centavos": soma[PAGO],
        "a_receber_centavos": soma[AGUARDANDO],
        "nao_pago_centavos": soma[NAO_PAGO],
        "nao_pagos": sum(a["situacao"] == NAO_PAGO for a in lista),
        "sem_nota": sum(a["nota_situacao"] == FALTA for a in lista),
    }


def resumo_do_inicio(lista: list[dict], hoje: date) -> dict:
    """Os totais da ficha do mês e, dia a dia (pela data do atendimento), o que foi pago e o que falta."""
    dias = {}
    for numero in range(1, monthrange(hoje.year, hoje.month)[1] + 1):
        data = hoje.replace(day=numero).isoformat()
        dias[data] = {"dia": data, "pago": 0, "falta": 0, "qtd": 0}
    for a in lista:
        dia = dias.get(a["data"])
        if dia is None:
            continue
        dia["qtd"] += 1
        dia["pago" if a["situacao"] == PAGO else "falta"] += a["valor_centavos"] or 0

    # Os totais são os mesmos de Atendimentos: incluem os de meses anteriores, que não têm dia aqui.
    return {**totais(lista), "qtd": len(lista), "dias": list(dias.values())}

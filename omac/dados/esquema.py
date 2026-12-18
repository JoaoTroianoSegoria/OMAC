"""Os arquivos de dados do OMAC: nome, versão atual e conteúdo de um arquivo novo.

Regras (valem para qualquer arquivo novo):
- todo arquivo tem "versao"; mudar o formato = subir a versão + um passo em migracoes.py;
- campo novo com valor padrão não precisa de migração (o padrão completa o que faltar);
- ligação entre arquivos é sempre por id; o nome de uma pessoa só existe em contatos.json;
- um assunto por arquivo, e nada é regravado na virada do mês (a situação sai das datas).
"""

from __future__ import annotations

import copy
import re

CONTATOS = "contatos.json"
TRATAMENTOS = "tratamentos.json"
ATENDIMENTOS = "atendimentos.json"
LEMBRETES = "lembretes.json"
NOTAS_ENVIADAS = "notas-enviadas.json"
COMANDOS = "comandos.json"
MODELOS = "modelos.json"
MENSAGENS_ENVIADAS = "mensagens-enviadas.json"

CONFIG = "config.json"
REGRAS = "regras-extrato.json"
CACHE_NOTAS = "cache-notas.json"

ARQUIVOS: dict[str, dict] = {
    # {"id", "nome", "telefone", "cpf", "responsaveis": [{"contato_id", "papel"}], "envia_para", "nota_para",
    #  "criado_em", "nascimento"}. O CPF fica só com os 11 números; "nota_para" é de quem foi o último CPF
    #  usado na nota; "nascimento" é AAAA-MM-DD ("" = não informado).
    # "a_conferir": nomes parecidos ou telefones diferentes que a migração não juntou sozinha.
    CONTATOS: {"versao": 1, "conteudo": "Os contatos", "padrao": {"contatos": [], "a_conferir": []}},
    # Ortodontia: {"id", "contato_id", "valor_centavos", situação, altas, atendidos, "criado_em"...}
    TRATAMENTOS: {"versao": 1, "conteudo": "Os pacientes de ortodontia", "padrao": {"tratamentos": []}},
    # Ficha: {"id", "contato_id", "tratamento", "data", "valor_centavos", "forma", "parcelas", "pago_em", "nota",
    #  "lista_id", "pago_confirmado"}. "pago_em" é o dia do pagamento; "pago_confirmado" False = o dia em que a
    #  caixa foi marcada (antes da 1.17.0, ou sem escolher a data), que a tela pede para confirmar. Listas (1.14.0): [{"id", "nome"}]; vazia = só a "Lista 1" (id ""), ver atendimentos/listas.py.
    ATENDIMENTOS: {"versao": 1, "conteudo": "Os atendimentos da ficha", "padrao": {"atendimentos": [], "listas": []}},
    LEMBRETES: {"versao": 1, "conteudo": "As contas e os lembretes",
                "padrao": {"ultima_abertura": "", "destinatario": "", "contas": [], "livres": []}},
    NOTAS_ENVIADAS: {"versao": 1, "conteudo": "As notas já enviadas", "padrao": {"inicio": "", "enviadas": {}}},
    COMANDOS: {"versao": 1, "conteudo": "Os comandos", "padrao": {"categorias": []}},
    # Os arquivos ficam em modelos/<arquivo> (ver omac/modelos/modelos.py).
    MODELOS: {"versao": 1, "conteudo": "Os modelos", "padrao": {"modelos": []}},
    # Histórico do WhatsApp (1.18.0): cada mensagem que a pessoa confirmou que enviou ("Enviei").
    MENSAGENS_ENVIADAS: {"versao": 1, "conteudo": "As mensagens enviadas", "padrao": {"enviadas": []}},
}

# Campos de cada item das listas, com o valor padrão: {arquivo: {lista: campos}}. Quem foi
# gravado antes de um campo existir ganha o padrão ao ler (armazem.py), sem migração.
ITENS: dict[str, dict[str, dict]] = {
    CONTATOS: {"contatos": {"telefone": "", "cpf": "", "responsaveis": [], "envia_para": "", "nota_para": "",
                            "criado_em": "", "nascimento": ""}},
    TRATAMENTOS: {"tratamentos": {
        "valor_centavos": None, "agendado_em": "", "finalizado_em": "", "alta_inicio": "", "alta_fim": "",
        "agendado_para": "",  # "AAAA-MM": mês que já ficou agendado antes de chegar (1.12.0)
        "consulta_em": "",  # "AAAA-MM-DD": dia da próxima consulta, se foi informado (1.12.0)
        "atendidos": {},  # "AAAA-MM" → dia em que foi marcado como atendido
        "altas": [],  # altas que já acabaram: [{"inicio", "fim"}], para o histórico
        "criado_em": "",  # primeiro mês do histórico
    }},
    ATENDIMENTOS: {"atendimentos": {"tratamento": "", "valor_centavos": None, "forma": "", "parcelas": 1,
                                    "pago_em": "", "nota": "", "lista_id": "", "pago_confirmado": False}},
    # Contas: {"nome", "dia", "pagas": {"AAAA-MM": dia}, "criada_em"} (criada_em é preenchida em contas.py).
    # Livres: {"id", "titulo", "observacao", "criado_em", "feito_em"} ("" = em aberto) e a repetição:
    # "repetir" (nao | dia | semana | mes | data), "dia_semana" (0 = segunda), "dia_mes", "data",
    # "desde" (de quando contam as vezes) e "destinatario" (contato_id; "" = quem recebe os das contas).
    # "termina_ao_fazer" (1.18.0, só nos que repetem): marcado como feito, não volta mais.
    LEMBRETES: {"contas": {"pagas": {}}, "livres": {
        "observacao": "", "criado_em": "", "feito_em": "", "repetir": "nao", "dia_semana": 0, "dia_mes": 1,
        "data": "", "desde": "", "destinatario": "",
        "termina_ao_fazer": False}},  # 1.18.0: o que repete para de vez quando é marcado como feito
    # Categorias: {"id", "nome", "comandos": [{"id", "nome", "texto"}]}.
    COMANDOS: {"categorias": {"comandos": []}},
    # Modelos: {"id", "titulo", "arquivo", "nome_original", "criado_em"}.
    MODELOS: {"modelos": {"nome_original": "", "criado_em": ""}},
    # {"id", "data" (AAAA-MM-DD), "hora" (HH:MM), "tipo" (chave do catálogo ou "livre"), "contato_id" (quem recebeu),
    #  "paciente_id" (de quem é o assunto; "" nos lembretes), "papel" ("" = o próprio; "mãe"...), "texto"}.
    MENSAGENS_ENVIADAS: {"enviadas": {"hora": "", "paciente_id": "", "papel": "", "texto": ""}},
}


def completar_item(arquivo: str, item: dict, lista: str | None = None) -> dict:
    """O item com os campos que faltarem (cópia: o padrão nunca é alterado por um item).

    `lista` só é preciso quando o arquivo tem mais de uma lista.
    """
    listas = ITENS[arquivo]
    padrao = listas[lista] if lista else next(iter(listas.values()))
    return {**copy.deepcopy(padrao), **item}


# A subpasta dos arquivos dos modelos e as extensões que o OMAC guarda (modelos/modelos.py).
PASTA_MODELOS = "modelos"
EXTENSOES_DE_MODELO = (".pdf", ".docx", ".doc", ".odt", ".rtf", ".txt", ".png", ".jpg", ".jpeg")
# Nome de um arquivo de modelo guardado pelo OMAC: id + extensão conhecida. Nada de pastas no meio.
RE_ARQUIVO_DE_MODELO = re.compile(r"^[0-9a-f]{12}(" + "|".join(re.escape(e) for e in EXTENSOES_DE_MODELO) + r")$")

# O que vai no backup. O cache das notas fica de fora: ele é refeito lendo os PDFs.
DO_BACKUP = [CONFIG, *ARQUIVOS, REGRAS]

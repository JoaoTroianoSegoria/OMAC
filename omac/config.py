"""Configurações do usuário, salvas em %APPDATA%\\OMAC (ou ~/.config/omac)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import sistema
from .dados.arquivo import DadosIlegiveis, ler_json, salvar_json

VERSAO = 2  # 2 = 1.6.0 (sem o telefone dos lembretes, que virou contato)

PADRAO = {
    "versao": VERSAO,
    "pasta_notas": "",
    "pasta_extratos": "",
    "visual": "bonito",  # "bonito" (liquid glass) | "otimizado"
    "tema": "sistema",  # "sistema" | "claro" | "escuro"
    "cor": "verde",  # "verde" | "azul"
    "escala_fonte": 1.0,  # 1.0 a 2.0
    "alto_contraste": False,
    "reduzir_movimento": False,
    "roda_lente": "vidro",  # bolinha do mês na roda: "vidro" (2.0.1) | "solida" (a da 2.0.0)
    "formato": "xlsx",  # "xlsx" | "csv"
    "pasta_saida": "",
    "assistente_nome": "",  # assina as mensagens: "*Assistente Fulano:*"
    "whatsapp_destino": "app",  # "app" (instalado) | "web" (navegador)
    "colar_sozinho": False,  # experimental: o OMAC aperta Ctrl+V na conversa (só o app do WhatsApp)
    "lembrete_fechamento_dia": 1,  # dia do mês para lembrar do fechamento; 0 = desligado
    "chave_pix": "",  # vai na mensagem de cobrança da manutenção
    "tratamentos": ["Limpeza", "Manutenção", "Botox"],  # sugestões da ficha de atendimentos
    "avisos_recolhidos": [],  # faixas minimizadas: "notas", "extrato"
    "atualizacao_automatica": True,  # procura versão nova ao abrir (instalar é sempre opcional)
    "atualizacao_adiada_em": "",  # dia em que a pessoa clicou em "Mais tarde" (pergunta no dia seguinte)
    "atualizacao_modo": "usuario",  # "usuario": só estáveis | "dev": também as de teste (PRs) — 1.20.0
    "atualizacao_ignorada": "",  # "Não mostrar de novo": versão estável ignorada (volta a avisar numa mais nova)
    "atualizacao_vistas": [],  # modo dev: "tag@commit" já avisados (não repete o aviso)
    "site_nota": "",  # site onde a nota é emitida (botão na janela "Emitir nota")
    # Como os arquivos das notas são nomeados; do nome só saem o número e quem recebe a nota.
    "formato_arquivo": "NFS-e Nº [numero-da-nota] - [nome-do-paciente] - [data-de-emissao]",
    "servico_esperado": "tratamento odontológico",  # a descrição da nota deve ter isso; "" = não avisa
    # O mesmo para a nota de um dependente; diz também onde está o nome dele (1.15.0).
    "servico_dependente": "tratamento odontológico referente ao(a) dependente [nome-do-dependente]",
    # Textos das mensagens com [variáveis] (whatsapp/catalogo.py): {"agendar": {"paciente": "", "responsavel": ""}}.
    # "" = o padrão. Antes da 1.13.0 eram mensagem_nota, mensagem_notas e mensagem_cobranca (um texto só).
    "mensagens": {},
    "emissao_categoria": "",  # id da categoria de Comandos que aparece na janela Emitir
    "ocultar_valores_minutos": 5,  # esconde os valores de novo depois de X minutos parado; 0 = não
    "abrir_em": "inicio",  # tela ao abrir (1.19.0: qualquer uma do menu; "notas"/"extrato" = abas do Relatório)
    "relatorio_mes_anterior_ate": 15,  # até esse dia o Relatório mensal abre no mês anterior; 0 = sempre o atual
    "inicio_cartoes": [],  # ordem e escolhas dos widgets do Início (vazio = padrão)
    "menu": [],  # grupos do menu lateral: [{"nome": "Financeiro", "itens": ["relatorio", ...]}]; vazio = padrão
    "notas_automatico": True,  # ao voltar para o OMAC, confere se chegou nota nova na pasta
    # Backup
    "backup_pasta": "",
    "backup_automatico": False,
    "backup_frequencia": "semana",  # "dia" | "semana" | "mes"
    "backup_dia_semana": 0,  # 0 = segunda ... 6 = domingo
    "backup_dia_mes": 1,  # 1 a 28
    "backup_arquivos": False,  # guardar também as notas e os extratos
    "backup_ultimo": "",  # data e hora do último backup (o .zip dos dados) que deu certo
    "backup_erro": "",  # o que deu errado na última tentativa automática
    "backup_arquivos_ultimo": "",  # a última cópia completa das notas e dos extratos (1.21.1)
    "backup_arquivos_erro": "",  # por que a última cópia das notas e dos extratos não foi completa
}

_VALIDOS = {
    "visual": {"bonito", "otimizado"},
    "roda_lente": {"vidro", "solida"},
    "tema": {"sistema", "claro", "escuro"},
    "cor": {"verde", "azul"},
    "formato": {"xlsx", "csv"},
    "whatsapp_destino": {"app", "web"},
    "atualizacao_modo": {"usuario", "dev"},
    "abrir_em": {"inicio", "notas", "extrato", "resumo", "atendimentos", "tratamentos", "contatos",
                 "lembretes", "modelos", "textos"},
    "backup_frequencia": {"dia", "semana", "mes"},
}


def pasta_dados() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        return base / "OMAC"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "omac"


def caminho_cache() -> Path:
    return pasta_dados() / "cache-notas.json"


def caminho_cache_extratos() -> Path:
    """Leitura dos PDFs de extrato guardada (descartável, fora do backup, como o cache das notas)."""
    return pasta_dados() / "cache-extratos.json"


def caminho_regras() -> Path:
    return pasta_dados() / "regras-extrato.json"


def carregar() -> dict:
    cfg = dict(PADRAO)
    try:
        lidos = ler_json(pasta_dados() / "config.json", "As configurações")
    except DadosIlegiveis:
        lidos = {}  # configuração estragada: volta ao padrão (os dados ficam em outros arquivos)
    if lidos is None and sistema.pc_modesto():
        cfg["visual"] = "otimizado"  # primeira vez num PC fraco: já começa no modo otimizado
    cfg.update(lidos or {})
    return normalizar(cfg)


def salvar(cfg: dict) -> dict:
    cfg = normalizar(cfg)
    salvar_json(pasta_dados() / "config.json", cfg)
    return cfg


def juntar(cfg: dict, novas: dict) -> dict:
    """`cfg` com as mudanças. Trocou a pasta do backup, das notas ou dos extratos: o que a situação do
    backup dizia era das pastas de antes, e não vale mais (1.21.1)."""
    trocou = {k for k in ("backup_pasta", "pasta_notas", "pasta_extratos") if novas.get(k, cfg[k]) != cfg[k]}
    zerar = {}
    if trocou:
        zerar.update(backup_arquivos_ultimo="", backup_arquivos_erro="")
    if "backup_pasta" in trocou:
        zerar.update(backup_ultimo="", backup_erro="")
    return {**cfg, **zerar, **novas}


def normalizar(cfg: dict) -> dict:
    limpo = {k: cfg.get(k, v) for k, v in PADRAO.items()}
    for chave, opcoes in _VALIDOS.items():
        if limpo[chave] not in opcoes:
            limpo[chave] = PADRAO[chave]
    try:
        limpo["escala_fonte"] = min(2.0, max(1.0, float(limpo["escala_fonte"])))
    except (TypeError, ValueError):
        limpo["escala_fonte"] = 1.0
    limpo["versao"] = VERSAO
    for chave in ("alto_contraste", "reduzir_movimento", "atualizacao_automatica",
                  "backup_automatico", "backup_arquivos", "colar_sozinho", "notas_automatico"):
        limpo[chave] = bool(limpo[chave])
    for chave in ("pasta_notas", "pasta_extratos", "pasta_saida",
                  "assistente_nome", "chave_pix", "atualizacao_adiada_em", "site_nota",
                  "formato_arquivo", "servico_esperado", "servico_dependente",
                  "emissao_categoria",
                  "backup_pasta", "backup_ultimo", "backup_erro",
                  "backup_arquivos_ultimo", "backup_arquivos_erro"):
        limpo[chave] = str(limpo[chave] or "")
    try:
        limpo["lembrete_fechamento_dia"] = min(28, max(0, int(limpo["lembrete_fechamento_dia"])))
    except (TypeError, ValueError):
        limpo["lembrete_fechamento_dia"] = PADRAO["lembrete_fechamento_dia"]
    if not limpo["formato_arquivo"].strip():
        limpo["formato_arquivo"] = PADRAO["formato_arquivo"]
    limpo["ocultar_valores_minutos"] = _inteiro(limpo["ocultar_valores_minutos"], 0, 60, 5)
    limpo["relatorio_mes_anterior_ate"] = _inteiro(limpo["relatorio_mes_anterior_ate"], 0, 28, 15)
    limpo["backup_dia_semana"] = _inteiro(limpo["backup_dia_semana"], 0, 6, 0)
    limpo["backup_dia_mes"] = _inteiro(limpo["backup_dia_mes"], 1, 28, 1)
    limpo["tratamentos"] = _lista_de_nomes(limpo["tratamentos"], PADRAO["tratamentos"])
    limpo["inicio_cartoes"] = _cartoes(limpo["inicio_cartoes"])
    limpo["menu"] = _menu(limpo["menu"])
    limpo["mensagens"] = _mensagens(cfg)
    vistas = limpo["atualizacao_vistas"]
    limpo["atualizacao_vistas"] = [str(v) for v in vistas][-30:] if isinstance(vistas, list) else []
    limpo["atualizacao_ignorada"] = str(limpo["atualizacao_ignorada"] or "")
    recolhidos = limpo["avisos_recolhidos"]
    limpo["avisos_recolhidos"] = [str(r) for r in recolhidos] if isinstance(recolhidos, list) else []
    return limpo


_MENSAGENS_ANTIGAS = {"mensagem_nota": "nota", "mensagem_notas": "notas", "mensagem_cobranca": "cobranca"}


def _mensagens(cfg: dict) -> dict:
    """{tipo: {versão: texto}} só com textos. Config de antes da 1.13.0: o texto único que a pessoa
    tinha mudado passa a valer para as duas versões (paciente e responsável), como antes."""
    valor = cfg.get("mensagens")
    if not isinstance(valor, dict):
        valor = {}
        for antiga, tipo in _MENSAGENS_ANTIGAS.items():
            texto = str(cfg.get(antiga) or "").strip()
            if texto:
                valor[tipo] = {"paciente": texto, "responsavel": texto}
    limpo = {}
    for tipo, versoes in valor.items():
        if isinstance(versoes, dict):
            textos = {str(v): str(t) for v, t in versoes.items() if isinstance(t, str) and t.strip()}
            if textos:
                limpo[str(tipo)] = textos
    return limpo


def _lista_de_nomes(valor, padrao: list[str]) -> list[str]:
    """Sem nomes vazios nem repetidos (ignorando maiúsculas e acentos). Lista vazia é escolha da pessoa."""
    from .texto import nome_limpo, normalizar

    if not isinstance(valor, list):
        return list(padrao)
    vistos, limpos = set(), []
    for item in valor:
        nome = nome_limpo(item)
        if nome and normalizar(nome) not in vistos:
            vistos.add(normalizar(nome))
            limpos.append(nome)
    return limpos


def _inteiro(valor, menor: int, maior: int, padrao: int) -> int:
    try:
        return min(maior, max(menor, int(valor)))
    except (TypeError, ValueError):
        return padrao


def _cartoes(valor) -> list[dict]:
    """Só confere o formato. Quais widgets existem quem sabe é o Início (inicio/registro.py)."""
    escolhidos, vistos = [], set()
    for item in valor if isinstance(valor, list) else []:
        if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"] not in vistos:
            vistos.add(item["id"])
            escolhidos.append({"id": item["id"], "visivel": bool(item.get("visivel", True)),
                               "largo": bool(item.get("largo", False))})
    return escolhidos


def _menu(valor) -> list[dict]:
    """Só confere o formato: quais telas existem quem sabe é a interface (nucleo.js), que
    completa o que faltar. Cada tela fica em um grupo só; nome de grupo vazio vira só a linha."""
    grupos, vistos = [], set()
    for grupo in valor if isinstance(valor, list) else []:
        if not isinstance(grupo, dict) or len(grupos) >= 12:
            continue
        itens = []
        for item in grupo.get("itens") if isinstance(grupo.get("itens"), list) else []:
            if isinstance(item, str) and item and item not in vistos:
                vistos.add(item)
                itens.append(item)
        nome = " ".join(str(grupo.get("nome") or "").split())[:30]
        grupos.append({"nome": nome, "itens": itens})
    return grupos

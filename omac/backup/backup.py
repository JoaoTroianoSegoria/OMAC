"""Backup dos dados do OMAC: só copia, nunca apaga nada do que é da pessoa.

- O zip `OMAC-backup-AAAA-MM-DD.zip` leva os arquivos de dados (esquema.DO_BACKUP), os arquivos
  dos modelos (modelos/<id>.<extensão>) e um manifesto.json (versão do app, data e lista de
  arquivos). Ficam os 12 mais novos.
- Opcional: espelho das notas e dos extratos em <pasta>/Notas e <pasta>/Extratos, copiando
  só arquivo novo ou alterado. Nada é apagado do espelho.
- Restaurar guarda os dados atuais em `antes-de-restaurar/` antes de trocar, e recusa um
  backup feito por uma versão mais nova do app.
- 1.20.2: antes de trocar qualquer coisa, o backup inteiro é conferido (`conferir`): todo arquivo
  que o manifesto lista tem que estar no zip, abrir, ter o formato certo e as ligações por id
  certas. Um zip incompleto ou estragado é recusado. A troca é de todos os arquivos ou de nenhum
  (dados/arquivo.gravar_juntos).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import zipfile
from calendar import monthrange
from datetime import date, datetime, timedelta
from pathlib import Path

from .. import __version__, config
from ..dados import esquema, migracoes
from ..dados.arquivo import TrocaIncompleta, gravar_juntos
from ..extrato import regras
from ..modelos import modelos as md

GUARDAR = 12
MANIFESTO = "manifesto.json"
# Com a hora (1.20.2), só nas cópias de antes de atualizar: OMAC-backup-AAAA-MM-DD_HH-MM-SS.zip
PADRAO_NOME = re.compile(r"^OMAC-backup-(\d{4}-\d{2}-\d{2})(?:_\d{2}-\d{2}-\d{2})?\.zip$")
PASTA_ANTES = "antes-de-restaurar"


class BackupInvalido(ValueError):
    """Pasta que não dá para usar, ou zip que não é um backup do OMAC."""


def versao_em_numeros(versao: str) -> tuple[int, ...]:
    return tuple(int(p) for p in re.findall(r"\d+", str(versao))[:3]) or (0,)


# --- Quando fazer -----------------------------------------------------------------------


def ultima_data_marcada(cfg: dict, hoje: date) -> date:
    """O dia mais recente (até hoje) em que um backup estava marcado para acontecer."""
    if cfg["backup_frequencia"] == "dia":
        return hoje
    if cfg["backup_frequencia"] == "semana":
        return hoje - timedelta(days=(hoje.weekday() - cfg["backup_dia_semana"]) % 7)
    dia = cfg["backup_dia_mes"]
    neste = date(hoje.year, hoje.month, min(dia, monthrange(hoje.year, hoje.month)[1]))
    if neste <= hoje:
        return neste
    anterior = hoje.replace(day=1) - timedelta(days=1)
    return date(anterior.year, anterior.month, min(dia, monthrange(anterior.year, anterior.month)[1]))


def vencidos(cfg: dict, agora: datetime) -> tuple[bool, bool]:
    """O que o automático tem para fazer: (o .zip dos dados, a cópia das notas e dos extratos).
    Separados (1.21.1): tentar de novo só a cópia não pode gerar .zip novo a cada dia, que tiraria
    os antigos da pasta. Se o dia marcado caiu com o computador desligado, faz na próxima abertura."""
    if not cfg["backup_automatico"] or not cfg["backup_pasta"]:
        return False, False
    marcada = ultima_data_marcada(cfg, agora.date())
    arquivos = cfg["backup_arquivos"] and (bool(cfg["backup_arquivos_erro"])
                                           or _antes_de(cfg["backup_arquivos_ultimo"], marcada))
    return _antes_de(cfg["backup_ultimo"], marcada), arquivos


def esta_na_hora(cfg: dict, agora: datetime) -> bool:
    return any(vencidos(cfg, agora))


def _antes_de(feito: str, marcada: date) -> bool:
    try:
        return datetime.fromisoformat(feito).date() < marcada
    except ValueError:  # nunca feito
        return True


def dias_desde(cfg: dict, hoje: date) -> int | None:
    if not cfg["backup_ultimo"]:
        return None
    try:
        return (hoje - datetime.fromisoformat(cfg["backup_ultimo"]).date()).days
    except ValueError:
        return None


# --- Fazer ----------------------------------------------------------------------------------


def _pasta_de_backup(pasta: str) -> Path:
    if not pasta:
        raise BackupInvalido("Escolha a pasta do backup primeiro.")
    destino = Path(pasta)
    if not destino.is_dir():
        raise BackupInvalido(f"Não encontrei a pasta do backup “{pasta}”. O pendrive ou o HD está conectado?")
    return destino


def _arquivos_de_modelos(pasta_dados: Path) -> list[str]:
    pasta = pasta_dados / md.PASTA
    if not pasta.is_dir():
        return []
    return sorted(f"{md.PASTA}/{p.name}" for p in pasta.iterdir() if p.is_file() and md.RE_GUARDADO.match(p.name))


def _e_de_modelo(nome: str) -> bool:
    pasta, _, arquivo = nome.partition("/")
    return pasta == md.PASTA and bool(md.RE_GUARDADO.match(arquivo))


def fazer(pasta_dados: Path, pasta_backup: str, agora: datetime, com_hora: bool = False) -> Path:
    destino = _pasta_de_backup(pasta_backup)
    arquivos = [n for n in esquema.DO_BACKUP if (pasta_dados / n).is_file()] + _arquivos_de_modelos(pasta_dados)
    manifesto = {"app": "OMAC", "versao": __version__, "data": agora.isoformat(timespec="seconds"),
                 "arquivos": arquivos}
    quando = f"{agora:%Y-%m-%d_%H-%M-%S}" if com_hora else f"{agora:%Y-%m-%d}"
    final = destino / f"OMAC-backup-{quando}.zip"
    temporario = final.with_name(final.name + ".tmp")
    with zipfile.ZipFile(temporario, "w", zipfile.ZIP_DEFLATED) as z:
        for nome in arquivos:
            z.write(pasta_dados / nome, nome)
        z.writestr(MANIFESTO, json.dumps(manifesto, ensure_ascii=False, indent=2))
    # Confere antes de trocar: um zip estragado não pode tomar o lugar de um bom.
    with zipfile.ZipFile(temporario) as z:
        if z.testzip() is not None:
            raise OSError("O backup ficou com defeito. Tente de novo.")
    os.replace(temporario, final)
    limpar_antigos(destino)
    return final


def backups(pasta: Path) -> list[Path]:
    """Os zips de backup da pasta, do mais novo para o mais velho."""
    return sorted((p for p in pasta.iterdir() if p.is_file() and PADRAO_NOME.match(p.name)),
                  key=lambda p: p.name, reverse=True)


def limpar_antigos(pasta: Path, guardar: int = GUARDAR) -> list[str]:
    apagados = []
    for velho in backups(pasta)[guardar:]:
        velho.unlink()
        apagados.append(velho.name)
    return apagados


class CopiaIncompleta(Exception):
    """A cópia das notas ou dos extratos não foi completa. `copiados`: quantos arquivos foram."""

    def __init__(self, motivo: str, copiados: int = 0):
        super().__init__(motivo)
        self.copiados = copiados


# Arquivos que o Windows e o Office criam sozinhos (o "~$" é a trava de uma planilha aberta).
_SOBRAS = re.compile(r"^(~\$.*|thumbs\.db|desktop\.ini|\.omac-.*\.tmp)$", re.IGNORECASE)
MAX_FALHAS = 20  # o pendrive saiu no meio: não insiste em milhares de arquivos


def espelhar(origem: str, destino: Path) -> int:
    """Copia para `destino` o que é novo ou mudou em `origem` (com as subpastas). Nunca apaga.
    Copia o que der; se algo ficou de fora, termina com CopiaIncompleta (1.21.1). Antes de copiar,
    quem chama confere as pastas com `conferir_pastas`."""
    if not origem:
        return 0
    raiz = Path(origem)
    if not raiz.is_dir():
        raise CopiaIncompleta(f"não encontrei a pasta “{origem}”")
    copiados, falhas = 0, []

    class Desistir(Exception):
        pass

    def falhou(e: OSError):
        falhas.append(e)
        if len(falhas) >= MAX_FALHAS:
            raise Desistir

    try:
        for pasta, _, nomes in os.walk(raiz, onerror=falhou):
            for nome in nomes:
                if _SOBRAS.match(nome):
                    continue
                arquivo = Path(pasta) / nome
                try:
                    copiados += _copiar_se_mudou(arquivo, destino / arquivo.relative_to(raiz))
                except OSError as e:
                    falhou(e)
    except Desistir:
        pass
    if falhas:
        qual = Path(str(falhas[0].filename or "")).name
        quantos = "1 item" if len(falhas) == 1 else f"{len(falhas)} itens ou mais" if len(falhas) >= MAX_FALHAS \
            else f"{len(falhas)} itens"
        raise CopiaIncompleta(f"não consegui copiar {quantos}" + (f" (“{qual}”: " if qual else " (")
                              + f"{falhas[0].strerror or falhas[0]})", copiados)
    return copiados


def conferir_pastas(base: Path, espelhos: dict[str, tuple[str, Path]]) -> dict[str, str]:
    """`espelhos`: {nome: (origem, destino)}. Devolve {nome: motivo} dos que não podem ser copiados.

    Olha todos juntos (1.21.1): o destino de um pode ser onde ficam os originais do outro, e a cópia
    passaria por cima deles. E uma pasta dentro da própria cópia cresceria a cada vez."""
    base = base.resolve()
    origens = {nome: Path(o).resolve() for nome, (o, _) in espelhos.items() if o}
    destinos = {nome: d.resolve() for nome, (_, d) in espelhos.items()}
    motivos = {}
    for nome, origem in origens.items():
        destino = destinos[nome]
        # A cópia escreveria onde ficam originais (dele ou do outro)? Ou copiaria uma cópia?
        dentro = next((o for o in origens.values() if o.is_relative_to(destino)), None)
        em_volta = next((o for o in origens.values() if destino.is_relative_to(o) or base.is_relative_to(o)), None)
        if dentro or any(origem.is_relative_to(d) for d in destinos.values()):
            motivos[nome] = (f"a pasta “{dentro or origem}” fica dentro das cópias do backup; escolha outra pasta "
                             "para o backup, ou a pasta original")
        elif em_volta:
            motivos[nome] = f"a pasta do backup fica dentro de “{em_volta}”; escolha outra pasta para o backup"
    return motivos


def _igual(arquivo: Path, copia: Path) -> bool:
    """A cópia é deste arquivo, como ele está agora? Data e tamanho iguais bastam. Datas quase iguais
    tanto podem ser o arredondamento do pendrive (FAT: 2 segundos) como uma mudança: aí compara o
    conteúdo."""
    st, at = arquivo.stat(), copia.stat()
    if st.st_size != at.st_size:
        return False
    diferenca = abs(st.st_mtime_ns - at.st_mtime_ns)
    return diferenca == 0 or (diferenca <= 2_000_000_000 and _mesmo_conteudo(arquivo, copia))


def _mesmo_conteudo(a: Path, b: Path) -> bool:
    with open(a, "rb") as fa, open(b, "rb") as fb:
        while bloco := fa.read(1 << 20):
            if bloco != fb.read(1 << 20):
                return False
        return not fb.read(1)


def _copiar_se_mudou(arquivo: Path, alvo: Path) -> bool:
    if alvo.exists() and _igual(arquivo, alvo):
        return False
    alvo.parent.mkdir(parents=True, exist_ok=True)
    # Parou no meio: a cópia boa de antes continua lá. O temporário é um nome só desta cópia.
    fd, parcial = tempfile.mkstemp(prefix=".omac-", suffix=".tmp", dir=alvo.parent)
    os.close(fd)
    try:
        shutil.copy2(arquivo, parcial)
        os.replace(parcial, alvo)
    except OSError:
        try:
            os.unlink(parcial)
        except OSError:
            pass
        raise
    return True


# --- Restaurar ----------------------------------------------------------------------------


def ler_manifesto(zip_caminho: Path) -> dict:
    """O manifesto do backup, já conferido: só devolve se o backup inteiro estiver bom."""
    try:
        with zipfile.ZipFile(zip_caminho) as z:
            entradas = z.namelist()
            manifesto = json.loads(z.read(MANIFESTO).decode("utf-8"))
            if (entradas.count(MANIFESTO) != 1 or not isinstance(manifesto, dict) or manifesto.get("app") != "OMAC"
                    or not isinstance(manifesto.get("arquivos"), list)
                    or not re.fullmatch(r"\d+\.\d+\.\d+", str(manifesto.get("versao", "")))):
                raise BackupInvalido("Esse arquivo não é um backup do OMAC.")
            if versao_em_numeros(manifesto.get("versao", "")) > versao_em_numeros(__version__):
                raise BackupInvalido(f"Esse backup foi feito na versão {manifesto['versao']}, mais nova que esta "
                                     f"({__version__}). Baixe a versão nova do OMAC para restaurar.")
            # Só os arquivos de dados conhecidos: um zip nunca escreve fora da pasta dos dados.
            declarados = [n for n in manifesto["arquivos"] if _conhecido(n)]
            no_zip = [n for n in entradas if _conhecido(n)]
            if len(set(declarados)) != len(declarados) or len(set(no_zip)) != len(no_zip):
                raise BackupInvalido("Esse backup está com defeito: há arquivos repetidos. Nada foi trocado.")
            faltando = [n for n in declarados if n not in no_zip]
            if faltando:
                raise BackupInvalido("Esse backup está incompleto: falta " + ", ".join(faltando)
                                     + ". Nada foi trocado.")
            sobrando = [n for n in no_zip if n not in declarados]
            if sobrando:
                raise BackupInvalido("Esse backup está com defeito: o manifesto não lista " + ", ".join(sobrando)
                                     + ". Nada foi trocado.")
            conferir({n: z.read(n) for n in declarados if not _e_de_modelo(n)})
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as e:
        if isinstance(e, BackupInvalido):
            raise
        raise BackupInvalido("Esse arquivo não é um backup do OMAC.") from e
    return {**manifesto, "arquivos": declarados}


def _conhecido(nome) -> bool:
    return isinstance(nome, str) and (nome in esquema.DO_BACKUP or _e_de_modelo(nome))


# O que cada arquivo precisa ter para o OMAC funcionar: a lista principal e, nos itens de cada
# lista, os campos sem os quais nada funciona (todos existem desde a 1.6.0). Campos que surgiram
# depois têm valor padrão e não entram aqui: um backup antigo continua valendo.
PRINCIPAL = {
    esquema.CONTATOS: ("contatos", list),
    esquema.TRATAMENTOS: ("tratamentos", list),
    esquema.ATENDIMENTOS: ("atendimentos", list),
    esquema.LEMBRETES: ("contas", list),
    esquema.NOTAS_ENVIADAS: ("enviadas", dict),
    esquema.COMANDOS: ("categorias", list),
    esquema.MODELOS: ("modelos", list),
    esquema.MENSAGENS_ENVIADAS: ("enviadas", list),
}
DIA = "dia"  # tipo especial: inteiro de 1 a 31
DATA = "data"  # tipo especial: "AAAA-MM-DD"


CAMPOS = {  # campo → tipo (texto não pode ser vazio)
    (esquema.CONTATOS, "contatos"): {"id": str, "nome": str},
    (esquema.TRATAMENTOS, "tratamentos"): {"id": str, "contato_id": str},
    (esquema.ATENDIMENTOS, "atendimentos"): {"id": str, "contato_id": str, "data": DATA},
    (esquema.LEMBRETES, "contas"): {"nome": str, "dia": DIA},
    (esquema.LEMBRETES, "livres"): {"id": str, "titulo": str},
    (esquema.COMANDOS, "categorias"): {"id": str, "nome": str},
    (esquema.MODELOS, "modelos"): {"id": str, "titulo": str, "arquivo": str},
    (esquema.MENSAGENS_ENVIADAS, "enviadas"): {"id": str, "contato_id": str, "data": str, "tipo": str},
}


def _campo_bom(valor, tipo) -> bool:
    if tipo == DIA:
        return isinstance(valor, int) and not isinstance(valor, bool) and 1 <= valor <= 31
    if tipo == DATA:
        try:
            return isinstance(valor, str) and date.fromisoformat(valor).isoformat() == valor
        except (TypeError, ValueError):
            return False
    return isinstance(valor, str) and bool(valor)


def conferir(arquivos: dict[str, bytes]) -> None:
    """Confere os arquivos de dados de um backup antes de qualquer troca. Recusa com o motivo."""
    lidos = {}
    for nome, conteudo in arquivos.items():
        try:
            dados = json.loads(conteudo.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as e:
            raise BackupInvalido(f"Esse backup está com defeito: “{nome}” não abre. Nada foi trocado.") from e
        defeito = BackupInvalido(f"Esse backup está com defeito: “{nome}” não tem o formato certo. "
                                 "Nada foi trocado.")
        if not isinstance(dados, dict):
            raise defeito
        if nome == esquema.REGRAS:
            try:  # a mesma leitura do extrato
                [regras.validar(r) for r in dados["regras"]]
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                raise defeito from e
            continue
        if nome == esquema.CONFIG:
            try:
                config.normalizar(dados)
            except Exception as e:  # noqa: BLE001 — qualquer erro aqui impediria o OMAC de abrir
                raise defeito from e
            continue
        try:
            dados = migracoes.atualizar(nome, dados)
        except (ValueError, KeyError, TypeError) as e:
            raise BackupInvalido(f"Esse backup está com defeito: “{nome}” ({e}). Nada foi trocado.") from e
        _conferir_formato(nome, dados, defeito)
        lidos[nome] = dados
    _conferir_ligacoes(lidos)


def _conferir_formato(nome: str, dados: dict, defeito: BackupInvalido) -> None:
    chave, tipo = PRINCIPAL[nome]
    if not isinstance(dados.get(chave), tipo):
        raise defeito
    listas = {chave} if tipo is list else set()
    listas |= {lista for lista in esquema.ITENS.get(nome, {}) if lista in dados}
    for lista in listas:
        itens = dados[lista]
        if not isinstance(itens, list) or not all(isinstance(i, dict) for i in itens):
            raise defeito
        campos = CAMPOS.get((nome, lista), {})
        if any(not _campo_bom(i.get(c), tipo) for i in itens for c, tipo in campos.items()):
            raise defeito
        # O arquivo de um modelo é sempre "<id>.<extensão>" na pasta dos modelos: outro nome poderia
        # levar o OMAC a apagar um arquivo fora dela.
        if nome == esquema.MODELOS and any(not md.RE_GUARDADO.fullmatch(m["arquivo"])
                                           or not m["arquivo"].startswith(m["id"] + ".") for m in itens):
            raise defeito
        # Responsáveis: a tela de Contatos lê o contato e o papel de cada um.
        if nome == esquema.CONTATOS and lista == "contatos" and any(
                not isinstance(r, dict) or not _campo_bom(r.get("contato_id"), str) or not isinstance(r.get("papel"), str)
                for c in itens for r in _lista_ou_defeito(c.get("responsaveis", []))):
            raise defeito
        if "id" in campos and len({i["id"] for i in itens}) != len(itens):
            raise BackupInvalido(f"Esse backup está com defeito: “{nome}” tem itens repetidos. Nada foi trocado.")


def _lista_ou_defeito(valor) -> list:
    return valor if isinstance(valor, list) else [None]


def _conferir_ligacoes(lidos: dict) -> None:
    """Tratamentos e atendimentos apontam para contatos que existem no backup. (Mensagens e
    lembretes podem apontar para um contato apagado: isso é normal e não é conferido.)"""
    dependentes = [(n, lidos[n][PRINCIPAL[n][0]]) for n in (esquema.TRATAMENTOS, esquema.ATENDIMENTOS)
                   if n in lidos]
    if not any(itens for _, itens in dependentes):
        return
    ids = {c["id"] for c in lidos.get(esquema.CONTATOS, {}).get("contatos", [])}
    for nome, itens in dependentes:
        soltos = sum(1 for i in itens if i["contato_id"] not in ids)
        if soltos:
            raise BackupInvalido(f"Esse backup está com defeito: {soltos} item(ns) de “{nome}” apontam para "
                                 "contatos que não estão nele. Nada foi trocado.")


def restaurar(zip_caminho: Path, pasta_dados: Path, agora: datetime, ajustar_config=None) -> dict:
    """Troca os dados pelos do backup, todos de uma vez (arquivo.gravar_juntos): se der erro no
    meio, os de antes voltam. `ajustar_config` mexe na configuração do backup antes de gravar
    (as escolhas de backup são deste computador e não voltam com os dados)."""
    manifesto = ler_manifesto(zip_caminho)  # confere o backup inteiro (e a versão) antes de mexer em algo
    if not any(n in esquema.DO_BACKUP for n in manifesto["arquivos"]):
        raise BackupInvalido("Esse backup não tem nenhum arquivo de dados.")
    guarda = _pasta_unica(pasta_dados / PASTA_ANTES, f"{agora:%Y-%m-%d_%H-%M-%S}")
    atuais_de_modelos = _arquivos_de_modelos(pasta_dados)
    for nome in [*esquema.DO_BACKUP, *atuais_de_modelos]:
        if (pasta_dados / nome).is_file():
            (guarda / nome).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(pasta_dados / nome, guarda / nome)
            if (guarda / nome).read_bytes() != (pasta_dados / nome).read_bytes():
                raise OSError(f"A cópia de segurança de {nome} não ficou igual. Nada foi trocado.")
    trocas: dict[str, bytes | None] = {}
    with zipfile.ZipFile(zip_caminho) as z:
        for nome in manifesto["arquivos"]:
            trocas[nome] = z.read(nome)
    if ajustar_config and esquema.CONFIG in trocas:
        cfg = ajustar_config(json.loads(trocas[esquema.CONFIG].decode("utf-8")))
        trocas[esquema.CONFIG] = json.dumps(cfg, ensure_ascii=False, indent=2).encode("utf-8")
    # O que existe agora e não estava no backup (um modelo, um comandos.json novo): fica guardado e sai.
    for nome in [*atuais_de_modelos, *esquema.ARQUIVOS]:
        if nome not in trocas and (pasta_dados / nome).is_file():
            trocas[nome] = None
    # Backup sem contatos: os dados continuam no formato atual (sem o contatos.json, sobras da 1.5
    # na pasta fariam a migração da 1.5 rodar de novo). Um backup nunca traz arquivos da 1.5.
    if trocas.get(esquema.CONTATOS) is None:
        vazio = {"versao": esquema.ARQUIVOS[esquema.CONTATOS]["versao"], "contatos": [], "a_conferir": []}
        trocas[esquema.CONTATOS] = json.dumps(vazio).encode("utf-8")
    try:
        gravar_juntos(pasta_dados, [(pasta_dados / nome, conteudo) for nome, conteudo in trocas.items()])
    except TrocaIncompleta:
        raise
    except OSError as e:
        raise OSError(f"A restauração não terminou ({e.strerror or e}). "
                      "Os dados de antes continuam como estavam.") from e
    return {**manifesto, "guardados_em": str(guarda)}


def _pasta_unica(base: Path, nome: str) -> Path:
    """Uma pasta nova (duas restaurações no mesmo segundo não usam a mesma)."""
    for n in range(1, 1000):
        pasta = base / (nome if n == 1 else f"{nome}_{n}")
        try:
            pasta.mkdir(parents=True)
            return pasta
        except FileExistsError:
            continue
    raise OSError("Não consegui criar a pasta para guardar os dados atuais.")

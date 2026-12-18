"""As versões publicadas no GitHub: as estáveis (Releases) e as de teste (pre-releases dos PRs).

Estável: a Release que o CI publica quando a main ganha um número de versão novo.
Teste (1.20.0): a cada push num PR do próprio repositório, depois dos testes, o CI publica a
pre-release `teste-pr-<n>` com os .zip e, no texto, um comentário com versão, PR e commit.
Quando o PR é fechado, ela é apagada. Nada disso precisa de login: o repositório é público.
"""

from __future__ import annotations

import json
import re
import struct
from dataclasses import dataclass, field
from urllib.error import URLError
from urllib.request import Request, urlopen

from .. import REPOSITORIO, __version__

URL_ULTIMA = f"https://api.github.com/repos/{REPOSITORIO}/releases/latest"
URL_TODAS = f"https://api.github.com/repos/{REPOSITORIO}/releases?per_page=30"
PAGINA_RELEASES = f"https://github.com/{REPOSITORIO}/releases/latest"
AGENTE = "OMAC-atualizador"
TEMPO_LIMITE = 10  # segundos
MAX_NOVIDADES = 8
PREFIXO_TESTE = "teste-pr-"
# Só a partir desta versão o OMAC sabe se trocar sozinho (o "--trocar" é da versão que vai entrar).
MINIMA_COM_TROCA = (1, 20, 0)
_RE_META = re.compile(r"<!--\s*omac-teste\s+(\{.*?\})\s*-->", re.DOTALL)


class ErroDeAtualizacao(Exception):
    """Algo deu errado. A mensagem é para mostrar na tela."""


@dataclass(frozen=True)
class Arquivo:
    url: str
    tamanho: int
    sha256: str = ""  # o GitHub informa o "digest" dos arquivos novos; vazio = não dá para instalar daqui (1.21.1)


@dataclass(frozen=True)
class VersaoNova:
    numero: str
    novidades: list[str] = field(default_factory=list)
    canal: str = "estavel"  # "estavel" | "teste"
    tag: str = ""
    pr: int | None = None
    titulo: str = ""
    commit: str = ""
    publicada: str = ""  # data ISO do GitHub
    arquivos: dict[int, Arquivo] = field(default_factory=dict)  # bits → arquivo

    def para_tela(self) -> dict:
        return {"numero": self.numero, "novidades": self.novidades, "canal": self.canal, "tag": self.tag,
                "pr": self.pr, "titulo": self.titulo, "commit": self.commit[:7], "publicada": self.publicada,
                "bits": sorted(self.arquivos)}


def numero_da_versao(texto: str) -> tuple[int, ...] | None:
    """"v1.3.0" vira (1, 3, 0). Devolve None para o que não for uma versão simples."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", str(texto).strip())
    return tuple(int(p) for p in m[1].split(".")) if m else None


def bits_do_programa() -> int:
    return struct.calcsize("P") * 8


def nome_do_arquivo(bits: int | None = None) -> str:
    return f"OMAC-{bits or bits_do_programa()}bits.zip"


def novidades(corpo: str | None) -> list[str]:
    """Só os títulos das mudanças, sem autor e link, que não dizem nada a quem usa o app."""
    itens = []
    for linha in _RE_META.sub("", corpo or "").splitlines():
        m = re.match(r"\s*[*-]\s+(.+)", linha)
        if m:
            itens.append(re.sub(r"\s+by\s+@\S+.*$", "", m[1]).strip())
    return itens[:MAX_NOVIDADES]


def _arquivos(release: dict) -> dict[int, Arquivo]:
    achados = {}
    for bits in (32, 64):
        a = next((a for a in release.get("assets") or [] if a.get("name") == nome_do_arquivo(bits)), None)
        if a and a.get("browser_download_url"):
            digest = str(a.get("digest") or "")
            achados[bits] = Arquivo(a["browser_download_url"], int(a.get("size") or 0),
                                    digest.removeprefix("sha256:") if digest.startswith("sha256:") else "")
    return achados


def ler_release(release: dict) -> VersaoNova | None:
    """Uma Release (estável) ou pre-release de teste, ou None se não for uma das duas, se for de
    antes da troca automática ou se os .zip ainda não terminaram de subir."""
    if release.get("draft"):
        return None
    tag = str(release.get("tag_name") or "")
    teste = bool(release.get("prerelease"))
    if teste:
        meta = _RE_META.search(release.get("body") or "")
        if not tag.startswith(PREFIXO_TESTE) or not meta:
            return None
        try:
            dados = json.loads(meta[1])
        except ValueError:
            return None
        numero = numero_da_versao(str(dados.get("versao", "")))
        pr, titulo, commit = dados.get("pr"), str(dados.get("titulo") or ""), str(dados.get("commit") or "")
    else:
        numero = numero_da_versao(tag)
        pr, titulo, commit = None, "", str(release.get("target_commitish") or "")
    arquivos = _arquivos(release)
    if numero is None or not arquivos:
        return None
    return VersaoNova(".".join(map(str, numero)), novidades(release.get("body")),
                      "teste" if teste else "estavel", tag, pr if isinstance(pr, int) else None, titulo,
                      commit, str(release.get("published_at") or ""), arquivos)


def interpretar(release: dict, atual: str = __version__, bits: int | None = None) -> VersaoNova | None:
    """A Release estável para oferecer, ou None se não houver nada mais novo para baixar
    (ou se ainda não há o arquivo dos bits deste programa)."""
    if release.get("prerelease"):
        return None
    v = ler_release(release)
    if v is None or numero_da_versao(v.numero) <= (numero_da_versao(atual) or ()):
        return None
    return v if (bits or bits_do_programa()) in v.arquivos else None


def pode_trocar_sozinho(v: VersaoNova) -> bool:
    return (numero_da_versao(v.numero) or ()) >= MINIMA_COM_TROCA


def _pedir(url: str):
    pedido = Request(url, headers={"User-Agent": AGENTE, "Accept": "application/vnd.github+json"})
    try:
        with urlopen(pedido, timeout=TEMPO_LIMITE) as resposta:  # noqa: S310 — endereço fixo, https
            return json.loads(resposta.read().decode("utf-8"))
    except (URLError, OSError, ValueError) as e:
        raise ErroDeAtualizacao("Não consegui falar com o GitHub. Confira a internet e tente de novo.") from e


def procurar() -> VersaoNova | None:
    """Modo usuário: a última versão estável, se for mais nova que esta."""
    return interpretar(_pedir(URL_ULTIMA))


def todas() -> list[VersaoNova]:
    """Modo desenvolvedor: a estável mais nova e as de teste (PRs abertos), as de teste primeiro,
    da mais nova para a mais velha."""
    versoes = [v for v in (ler_release(r) for r in _pedir(URL_TODAS) or []) if v is not None]
    testes = sorted((v for v in versoes if v.canal == "teste"), key=lambda v: v.publicada, reverse=True)
    estaveis = sorted((v for v in versoes if v.canal == "estavel"),
                      key=lambda v: numero_da_versao(v.numero) or (), reverse=True)
    return testes + estaveis[:1]

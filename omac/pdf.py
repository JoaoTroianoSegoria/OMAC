"""Extração de texto de PDF com o pdfium (usada pelos módulos que leem PDFs)."""

from __future__ import annotations

import struct
import threading
import zlib
from pathlib import Path

# O pdfium não aguenta duas chamadas ao mesmo tempo, nem em arquivos diferentes: o programa
# inteiro cai sem mensagem de erro. A tela chama a API em várias threads (notas e extrato podem
# estar sendo lidos juntos), então todo uso do pdfium passa por esta trava.
_TRAVA_PDFIUM = threading.Lock()


class PdfIlegivel(Exception):
    """O arquivo não pôde ser aberto como PDF, ou não tem páginas."""


class PdfSemAcesso(PdfIlegivel):
    """O arquivo não abriu agora (preso por outro programa, rede fora): pode abrir depois."""


def extrair_paginas(caminho: Path, limite: int | None = None) -> list[str]:
    """Texto de cada página. `limite` evita ler páginas que não serão usadas."""
    import pypdfium2 as pdfium

    try:
        # Lê os bytes antes: assim o arquivo não fica preso por este programa.
        dados = Path(caminho).read_bytes()
    except OSError as e:
        raise PdfSemAcesso(f"não foi possível abrir o PDF ({e})") from e

    with _TRAVA_PDFIUM:
        try:
            pdf = pdfium.PdfDocument(dados)
        except Exception as e:  # pdfium levanta PdfiumError, etc.
            raise PdfIlegivel(f"não foi possível abrir o PDF ({e})") from e
        try:
            if len(pdf) == 0:
                raise PdfIlegivel("o PDF está vazio")
            qtd = len(pdf) if limite is None else min(limite, len(pdf))
            try:
                return [_texto_da_pagina(pdf, i) for i in range(qtd)]
            except Exception as e:  # noqa: BLE001 — pdfium levanta PdfiumError, etc.
                raise PdfIlegivel(f"não foi possível ler o texto do PDF ({e})") from e
        finally:
            pdf.close()


def primeira_pagina_png(caminho: Path, largura: int = 360, altura_maxima: int = 900) -> bytes:
    """Desenha a primeira página em PNG pequeno, sem depender de PIL ou numpy."""
    import pypdfium2 as pdfium

    try:
        dados = Path(caminho).read_bytes()
    except OSError as e:
        raise PdfSemAcesso(f"não foi possível abrir o PDF ({e})") from e

    with _TRAVA_PDFIUM:
        try:
            pdf = pdfium.PdfDocument(dados)
        except Exception as e:
            raise PdfIlegivel(f"não foi possível abrir o PDF ({e})") from e
        try:
            if len(pdf) == 0:
                raise PdfIlegivel("o PDF está vazio")
            pagina = pdf[0]
            try:
                largura_pt, altura_pt = pagina.get_size()
                escala = min(largura / largura_pt, altura_maxima / altura_pt)
                bitmap = pagina.render(scale=escala, fill_color=(255, 255, 255, 255), rev_byteorder=True)
                try:
                    return _bitmap_png(bitmap)
                finally:
                    bitmap.close()
            except Exception as e:
                raise PdfIlegivel(f"não foi possível desenhar a página do PDF ({e})") from e
            finally:
                pagina.close()
        finally:
            pdf.close()


def _bitmap_png(bitmap) -> bytes:
    """O PNG do bitmap do pdfium (de cima para baixo, já em RGB), sem o PIL, que o pacote do Windows não leva."""
    largura, altura, canais, passo = bitmap.width, bitmap.height, bitmap.n_channels, bitmap.stride
    if canais not in (3, 4):
        raise ValueError("formato de imagem inesperado")
    pixels = bytes(bitmap.buffer)
    linhas = bytearray()
    for y in range(altura):
        linha = pixels[y * passo:y * passo + largura * canais]  # o resto do passo é sobra de alinhamento
        if canais == 4:  # RGBX: tira o quarto byte
            rgb = bytearray(largura * 3)
            for c in range(3):
                rgb[c::3] = linha[c::4]
            linha = rgb
        linhas += b"\0" + linha  # cada linha do PNG começa com o filtro (0 = nenhum)

    def bloco(tipo: bytes, conteudo: bytes) -> bytes:
        return struct.pack(">I", len(conteudo)) + tipo + conteudo + struct.pack(">I", zlib.crc32(tipo + conteudo))

    return (b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", struct.pack(">IIBBBBB", largura, altura, 8, 2, 0, 0, 0))
            + bloco(b"IDAT", zlib.compress(bytes(linhas))) + bloco(b"IEND", b""))


def _texto_da_pagina(pdf, indice: int) -> str:
    # Fecha aqui, dentro da trava: deixar para o coletor de lixo faria a limpeza
    # acontecer depois, em qualquer thread, fora da proteção.
    pagina = pdf[indice]
    try:
        texto = pagina.get_textpage()
        try:
            return texto.get_text_range().replace("\r\n", "\n").replace("\r", "\n")
        finally:
            texto.close()
    finally:
        pagina.close()

"""1.20.1: a barra lateral não rola inteira; Configurações e o lápis na mesma linha; a cortina recorta."""

import re
from pathlib import Path

UI = Path(__file__).resolve().parent.parent / "omac" / "ui"
HTML = (UI / "index.html").read_text(encoding="utf-8")


def _lateral():
    return HTML[HTML.index('<aside class="lateral vidro"'):HTML.index("</aside>")]


def test_menu_normal_fica_num_bloco_e_a_cortina_fora_dele():
    lateral = _lateral()
    normal = lateral.index('<div class="lateral-normal">')
    assert normal < lateral.index('<nav class="menu" id="menu">') < lateral.index('class="lateral-rodape"')
    assert lateral.index('class="lateral-rodape"') < lateral.index('<div class="cfg-cortina"')


def test_configuracoes_e_lapis_na_mesma_linha_e_sem_versao():
    linha = re.search(r'<div class="lateral-rodape-linha">(.*?)</div>', _lateral(), re.S)[1]
    assert 'data-view="config"' in linha and 'id="menu-organizar"' in linha
    assert 'id="versao"' not in HTML and '$("#versao")' not in (UI / "nucleo.js").read_text(encoding="utf-8")


def test_lateral_nao_rola_e_a_lista_rola():
    estilo = (UI / "estilo.css").read_text(encoding="utf-8")
    lateral = re.search(r"\n\.lateral \{(.*?)\}", estilo, re.S)[1]
    assert "overflow: hidden" in lateral and "overflow-y: auto" not in lateral
    menu = re.search(r"\n#menu \{(.*?)\}", (UI / "menu.css").read_text(encoding="utf-8"), re.S)[1]
    assert "overflow-y: auto" in menu and "min-height: 0" in menu


def test_cortina_sem_fundo_translucido():
    js = (UI / "cfg-menu.js").read_text(encoding="utf-8")
    assert "--cortina-fundo" not in js and "encaixarCortina" not in js and "clipPath" in js

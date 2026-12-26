"""A barra de valores de Atendimentos: fica no lugar com a lista vazia e divide as cores por fração."""

import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parent.parent / "omac" / "ui"
NODE = shutil.which("node")


@pytest.mark.skipif(not NODE, reason="Node não está instalado nesta máquina")
def test_barra_divide_por_fracao_e_fica_neutra_sem_valor():
    codigo = (UI / "atendimentos.js").read_text(encoding="utf-8")
    funcao = codigo[codigo.index("function desenharBarraDaFicha("):codigo.index("function desenharFicha(")]
    teste = '"use strict";\nconst assert = require("node:assert/strict");\n' + funcao + """
    const no = () => ({ style: {}, classes: new Set(),
      classList: { toggle(c, sim) { sim ? this.no.classes.add(c) : this.no.classes.delete(c); } } });
    const ligado = (n) => { n.classList.no = n; return n; };
    const barra = Object.assign(ligado(no()), { children: [ligado(no()), ligado(no()), ligado(no())] });
    const estado = () => barra.children.map((p) => [p.style.flexGrow, p.classes.has("tem")]);

    desenharBarraDaFicha(barra, [7500, 0, 2500]);
    assert.deepEqual(estado(), [[0.75, true], [0, false], [0.25, true]]);
    assert.equal(barra.classes.has("vazia"), false);

    desenharBarraDaFicha(barra, [0, 0, 0]);
    assert.deepEqual(estado(), [[0, false], [0, false], [0, false]]);
    assert.equal(barra.classes.has("vazia"), true);
    """
    subprocess.run([NODE, "-"], input=teste, text=True, encoding="utf-8", check=True)


def test_lista_vazia_nao_esconde_os_valores():
    codigo = (UI / "atendimentos.js").read_text(encoding="utf-8")
    assert '$("#pg-resumo").hidden' not in codigo

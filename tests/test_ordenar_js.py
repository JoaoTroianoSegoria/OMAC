"""Mudar de lugar arrastando (ui/ordenar.js) no Node, com uma página de mentira: uma coluna de itens de alturas diferentes."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parent.parent / "omac" / "ui"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="Node não está instalado nesta máquina")

PAGINA = """
const semAnimacao = () => true;
const performance = { now: () => 0 };
const requestAnimationFrame = () => 0, cancelAnimationFrame = () => {};
const ouvintes = {};
const ouvir = (tipo, f) => { (ouvintes[tipo] ??= new Set()).add(f); };
const calar = (tipo, f) => ouvintes[tipo]?.delete(f);
const window = { addEventListener: ouvir, removeEventListener: calar };
const classes = () => { const s = new Set(); return { add: (c) => s.add(c), remove: (c) => s.delete(c), contains: (c) => s.has(c) }; };
const document = { addEventListener: ouvir, removeEventListener: calar, documentElement: { classList: classes() } };
const disparar = (tipo, e) => [...(ouvintes[tipo] || [])].forEach((f) => f({ pointerId: 1, timeStamp: 0, preventDefault() {}, stopPropagation() {}, ...e }));

const ALTURAS = { a: 100, b: 300, c: 60, d: 100 };
const caixa = {
  filhos: [], scrollTop: 0, setPointerCapture() {}, removeEventListener() {},
  getBoundingClientRect: () => ({ top: -9999, bottom: 9999 }),
  addEventListener(tipo, f) { if (tipo === "pointerdown") this.descer = f; },
  insertBefore(el, antes) {
    this.filhos = this.filhos.filter((x) => x !== el);
    this.filhos.splice(antes ? this.filhos.indexOf(antes) : this.filhos.length, 0, el);
  },
};
for (const id of Object.keys(ALTURAS)) {
  caixa.filhos.push({
    id, style: {}, classList: classes(), offsetLeft: 0, parentNode: caixa,
    get offsetTop() { return caixa.filhos.slice(0, caixa.filhos.indexOf(this)).reduce((t, x) => t + ALTURAS[x.id], 0); },
    get nextSibling() { return caixa.filhos[caixa.filhos.indexOf(this) + 1] || null; },
  });
}
const ordem = () => caixa.filhos.map((x) => x.id).join("");
const avisos = [];
let pego = null;
ordenar(caixa, {
  ativo: () => true,
  pegar: () => pego,
  lugares: (item) => [...caixa.filhos.filter((x) => x !== item), null].map((antes) => ({ pai: caixa, antes })),
  andam: () => caixa.filhos,
  rola: caixa,
  aoSoltar: (mudou) => avisos.push(mudou),
});
function arrastarItem(id, dy, noMeio = () => {}) {
  pego = caixa.filhos.find((x) => x.id === id);
  caixa.descer({ button: 0, pointerId: 1, clientX: 0, clientY: 0 });
  for (let i = 1; i <= 10; i++) disparar("pointermove", { clientX: 0, clientY: (dy * i) / 10 });
  noMeio();
  disparar("pointermove", { clientX: 0, clientY: dy });
  disparar("pointerup", { type: "pointerup" });
}
"""


def rodar(teste):
    programa = ('"use strict";\n' + (UI / "fisica.js").read_text(encoding="utf-8")
                + (UI / "ordenar.js").read_text(encoding="utf-8") + PAGINA + teste
                + "\nconsole.log(JSON.stringify({ ordem: ordem(), avisos, soltos: caixa.filhos.every((x) => !x.style.translate) }));")
    r = subprocess.run([NODE, "-"], input=programa, capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(r.stdout)


@pytest.mark.parametrize("item, dy, ordem", [
    ("a", 200, "bacd"),    # para o lugar seguinte (antes da 2.2.0, soltar ali não mudava nada)
    ("a", 5000, "bcda"),   # até o último
    ("d", -5000, "dabc"),  # até o primeiro
    ("c", -250, "acbd"),
])
def test_cai_no_lugar_mais_perto(item, dy, ordem):
    assert rodar(f"arrastarItem({item!r}, {dy});") == {"ordem": ordem, "avisos": [True], "soltos": True}


def test_soltar_perto_de_onde_estava_nao_muda_nada():
    assert rodar("arrastarItem('b', 20);") == {"ordem": "abcd", "avisos": [False], "soltos": True}


def test_esc_devolve_e_o_resto_do_gesto_nao_faz_nada():
    r = rodar("arrastarItem('a', 5000, () => { if (ordem() !== 'bcda') throw Error(ordem()); disparar('keydown', { key: 'Escape' }); });")
    assert r == {"ordem": "abcd", "avisos": [False], "soltos": True}

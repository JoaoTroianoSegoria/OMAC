"""Mola e roda dos meses no Node, sem navegador nem relógio real."""

import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parent.parent / "omac" / "ui"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="Node não está instalado nesta máquina")


def rodar(arquivo, teste):
    inicio = '"use strict";\nconst assert = require("node:assert/strict");\nconst modulos = {}, acoes = {};\n'
    programa = inicio + (UI / arquivo).read_text(encoding="utf-8") + "\n" + teste
    subprocess.run([NODE, "-"], input=programa, text=True, encoding="utf-8", check=True)


MOLA = """
const semAnimacao = () => false;
let tempo = 0, proximo = null;
const performance = { now: () => tempo };
function requestAnimationFrame(f) {
  assert.equal(proximo, null);
  proximo = f;
  return 1;
}
function quadro(ms = 16) {
  const f = proximo;
  proximo = null;
  f(tempo += ms);
}
const posicoes = [];
const mola = new Mola(0, x => posicoes.push(x));
function conferirParada(alvo) {
  for (let i = 0; i < 120 && proximo; i++) quadro();
  assert.equal(posicoes.at(-1), alvo);
  assert.equal(mola.x, alvo);
  assert.equal(mola.v, 0);
  assert.equal(proximo, null);
  assert.equal(Mola.todas.size, 0);
}
"""


def test_mola_chega_ao_alvo_e_para():
    rodar("fisica.js", MOLA + """
    mola.para(100);
    quadro();
    assert.ok(posicoes[0] > 0 && posicoes[0] < 100);
    conferirParada(100);
    """)


def test_mola_muda_de_alvo_sem_salto():
    rodar("fisica.js", MOLA + """
    mola.para(100);
    quadro();
    quadro();
    const {x, v} = mola;
    assert.ok(x > 0 && x < 100 && v > 0);
    mola.para(-50);
    assert.equal(mola.x, x);
    assert.equal(mola.v, v);
    assert.equal(posicoes.at(-1), x);
    conferirParada(-50);
    """)


def test_mola_estavel_com_passo_grande():
    rodar("fisica.js", MOLA + """
    mola.para(100);
    quadro(5000);
    assert.ok(mola.x > 0 && mola.x < 100);
    mola.anda(2);
    assert.ok(posicoes.every(x => Number.isFinite(x) && x >= 0 && x <= 100));
    conferirParada(100);
    """)


def test_roda_de_dezembro_para_janeiro():
    rodar("roda.js", """
    const dezembro = 2026 * 12 + 11;
    assert.deepEqual(deIndice(dezembro), [2026, 12]);
    assert.deepEqual(deIndice(dezembro + 1), [2027, 1]);
    assert.deepEqual(deIndice(-1), [-1, 12]);
    """)


def test_indice_da_roda_avanca_um_na_virada():
    rodar("roda.js", """
    const estado = { view: "atendimentos" }, ficha = { ano: 2026, mes: 12 };
    const document = { documentElement: { dataset: {} } };
    const caixa = { hidden: true }, $ = () => caixa;
    function irParaMesDaFicha() {}
    roda.mola = {
      ja(i) { this.x = this.alvo = i; },
      para(i) { this.alvo = i; },
    };
    atualizarRoda();
    const dezembro = roda.mola.alvo;
    assert.deepEqual(deIndice(dezembro), [2026, 12]);
    Object.assign(ficha, { ano: 2027, mes: 1 });
    atualizarRoda();
    assert.equal(roda.mola.alvo, dezembro + 1);
    """)


def test_roda_aparece_e_some_direto_sem_animacao():
    """2.0.1: sem tela anterior (ou sem animação), a gaveta só mostra e esconde a roda."""
    rodar("roda.js", """
    const estado = { view: "atendimentos" }, ficha = { ano: 2026, mes: 12 };
    const document = { documentElement: { dataset: {} } };
    const caixa = { hidden: true }, $ = () => caixa;
    function irParaMesDaFicha() {}
    roda.mola = { ja(i) { this.x = this.alvo = i; }, para(i) { this.alvo = i; } };
    atualizarRoda();
    assert.equal(caixa.hidden, false);
    estado.view = "contatos";
    atualizarRoda();
    assert.equal(caixa.hidden, true);
    """)


@pytest.mark.parametrize("escala", ["none", "0.96", "1.01"])
def test_gota_para_no_lugar_do_botao_mesmo_com_ele_ainda_apertado(escala):
    """O botão apertado encolhe para o meio (scale) e volta com mola; a gota é medida nessa hora."""
    rodar("visual.js", """
    const escala = "%s", fator = parseFloat(escala) || 1;
    const lugar = { left: 150, top: 24, width: 100, height: 32 }; // onde o botão fica depois de solto
    const getComputedStyle = () => ({ scale: escala });
    const encolher = ({ left, top, width, height }) => {
      const w = width * fator, h = height * fator, x = left + (width - w) / 2, y = top + (height - h) / 2;
      return { left: x, top: y, width: w, height: h, right: x + w, bottom: y + h };
    };
    const botao = { offsetWidth: 100, offsetHeight: 32, getBoundingClientRect: () => encolher(lugar) };
    const medidas = {}, classes = new Set();
    const caixa = {
      offsetWidth: 400, clientLeft: 0, clientTop: 0, scrollLeft: 0, scrollTop: 0, matches: () => false,
      classList: { add: (c) => classes.add(c), remove: () => {}, toggle: () => {}, contains: (c) => classes.has(c) },
      querySelectorAll: () => [botao], style: { setProperty: (nome, v) => { medidas[nome] = Math.round(parseFloat(v) * 1000) / 1000; } },
      getBoundingClientRect: () => ({ left: 40, top: 20, width: 400.3, height: 40 }), // offsetWidth vem arredondado
    };
    porGota(caixa, false);
    assert.deepEqual(medidas, { "--gx": 110, "--gy": 4, "--gw": 100, "--gh": 32 });
    """ % escala)


GOTA = """
const getComputedStyle = () => ({ scale: "none" });
const nova = (left, apertado = false) => ({
  left, apertado, offsetWidth: 100, offsetLeft: left, offsetTop: 4, disabled: false,
  getBoundingClientRect() { return { left: this.left, right: this.left + 100, top: 4, bottom: 36, width: 100, height: 32 }; },
});
const classes = new Set(), valores = new Map();
let gravou = 0;
const caixa = {
  botoes: [nova(0, true), nova(100), nova(200)],
  offsetWidth: 300, clientWidth: 300, clientLeft: 0, clientTop: 0, scrollLeft: 0, scrollTop: 0,
  matches: (s) => s === ".gota-presa" && classes.has("gota-presa"),
  classList: {
    add: (c) => classes.add(c), remove: (...cs) => cs.forEach((c) => classes.delete(c)),
    contains: (c) => classes.has(c), toggle: (c, sim) => (sim ? classes.add(c) : classes.delete(c)),
  },
  style: { setProperty: (n, v) => { gravou++; valores.set(n, v); }, getPropertyValue: (n) => valores.get(n) || "" },
  querySelectorAll(s) { return s.includes("aria-pressed") ? this.botoes.filter((b) => b.apertado) : this.botoes; },
  getBoundingClientRect: () => ({ left: 0, top: 0, width: 300, height: 40 }),
};
const escolher = (i) => caixa.botoes.forEach((b, j) => { b.apertado = i === j; });
const gx = () => parseFloat(valores.get("--gx"));
"""


def test_aviso_de_tamanho_nao_corta_a_gota_no_meio_do_caminho():
    rodar("visual.js", GOTA + """
    porGota(caixa, true);
    assert.equal(classes.has("gota-anda"), false); // a primeira vez aparece no lugar
    escolher(1);
    porGota(caixa, true);
    assert.equal(gx(), 100);
    assert.equal(classes.has("gota-anda"), true);
    // O negrito mudou a barra em menos de um pixel: a gota segue o caminho dela.
    gravou = 0;
    caixa.botoes[1].left = 100.3;
    porGota(caixa, false);
    assert.equal(classes.has("gota-anda"), true);
    assert.equal(gravou, 0);
    // A barra mudou de verdade (janela, tamanho do texto): vai direto para o lugar novo.
    caixa.botoes[1].left = 140;
    porGota(caixa, false);
    assert.equal(classes.has("gota-anda"), false);
    assert.equal(gx(), 140);
    """)


def test_gota_desliza_quando_os_botoes_sao_refeitos():
    rodar("visual.js", GOTA + """
    let avisar;
    class ResizeObserver { observe() {} }
    class MutationObserver { constructor(f) { avisar = f; } observe() {} }
    const document = { body: {} }, $$ = () => [];
    ligarGotas();
    porGota(caixa, false);
    caixa.botoes = [nova(0), nova(100), nova(200, true)];
    avisar([{ type: "childList", target: { closest: () => caixa }, addedNodes: [] }]);
    assert.equal(gx(), 200);
    assert.equal(classes.has("gota-anda"), true);
    """)


@pytest.mark.parametrize("trocou, fim", [("true", 200), ("false", 0)])
def test_gota_arrastada_espera_a_resposta_onde_foi_solta(trocou, fim):
    rodar("visual.js", GOTA + """
    let mao, relogio = [];
    const arrastar = (_el, funcoes) => { mao = funcoes; };
    const elastico = (x) => x;
    const setTimeout = (f, ms) => relogio.push([f, ms]);
    porGota(caixa, false);
    let cliques = 0;
    caixa.botoes[2].click = () => { cliques++; }; // a resposta do Python ainda não chegou
    arrastarGota(caixa);
    mao.comecar({ target: { closest: () => caixa.botoes[0] } });
    mao.mover(190);
    mao.soltar({ andou: true, vx: 0 });
    relogio.shift()[0]();
    assert.equal(cliques, 1);
    assert.equal(gx(), 200); // não volta para a antiga
    if (%s) escolher(2);
    const [conferir, ms] = relogio.shift();
    assert.equal(ms, ESPERA_DA_GOTA);
    conferir();
    assert.equal(gx(), %d);
    """ % (trocou, fim))


def test_barra_refeita_devolve_o_foco_do_teclado():
    codigo = (UI / "nucleo.js").read_text(encoding="utf-8")
    funcao = codigo[codigo.index("function refazerOpcoes("):codigo.index("/* ---------- Peças dos widgets")]
    teste = '"use strict";\nconst assert = require("node:assert/strict");\n' + funcao + """
    let focado = null;
    const botao = (id) => ({ dataset: { id }, focus() { focado = this; } });
    const caixa = { filhos: [botao(""), botao("b")], contains(x) { return this.filhos.includes(x); },
      replaceChildren(...f) { this.filhos = f; } };
    const document = {};
    for (const i of [0, 1]) { // o id da primeira lista é vazio
      document.activeElement = caixa.filhos[i];
      const novos = [botao(""), botao("b")];
      refazerOpcoes(caixa, novos);
      assert.equal(focado, novos[i]);
    }
    // O foco estava em outro lugar da tela: não rouba.
    focado = null;
    document.activeElement = botao("b");
    refazerOpcoes(caixa, [botao("a"), botao("b")]);
    assert.equal(focado, null);
    """
    subprocess.run([NODE, "-"], input=teste, text=True, encoding="utf-8", check=True)

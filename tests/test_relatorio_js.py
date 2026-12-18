"""Agrupamentos e troca de ano nas telas de relatório, com dados fictícios."""

import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parent.parent / "omac" / "ui"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="Node não está instalado nesta máquina")


def executar(teste):
    codigo = """
const assert = require("node:assert/strict");
const modulos = {}, acoes = {};
function registrarWidget() {}
"""
    for arquivo in ("extrato.js", "resumo.js"):
        codigo += (UI / arquivo).read_text(encoding="utf-8")
    subprocess.run([NODE, "-"], input=codigo + teste, encoding="utf-8", check=True)


def test_barras_do_extrato_tem_a_mesma_escala_e_aceitam_saidas_negativas():
    executar("""
const barras = [{ style: {} }, { style: {} }];
const $$ = () => barras;
const $ = () => ({ replaceChildren() {} });
const dinheiro = valor => valor;
for (const [entrada, saida, esperado] of [
  [100, -400, ["25%", "100%"]], [400, -200, ["100%", "50%"]], [0, 0, ["0%", "0%"]],
]) {
  desenharFluxos({ entradas_centavos: entrada, saidas_centavos: saida, saldo_final_centavos: null });
  assert.deepEqual(barras.map(b => b.style.width), esperado);
}
""")


def test_saldo_do_dia_e_indice_da_regra_independem_do_filtro():
    executar("""
const itens = [
  { data: "2026-10-01", saldo_centavos: 100, sentido: "entrada", operacao: "Venda" },
  { data: "2026-10-02", saldo_centavos: 200, sentido: "entrada", operacao: "" },
  { data: "2026-10-02", saldo_centavos: 150, sentido: "saida", operacao: "Compra" },
];
assert.deepEqual(diasDoExtrato(itens, "preencher"), [{ data: "2026-10-02", saldo: 150, indices: [1] }]);
assert.deepEqual(diasDoExtrato(itens, "entrada").map(d => d.saldo), [100, 150]);
assert.deepEqual(diasDoExtrato(itens, "saida")[0].indices, [2]);
assert.deepEqual(diasDoExtrato(itens, "todos")[1].indices, [1, 2]);
""")


def test_resumo_so_agrupa_meses_vazios_consecutivos_e_preserva_zero():
    executar("""
const meses = Array.from({ length: 12 }, (_, i) => ({ mes: i + 1, notas: 0 }));
meses[3].entradas_centavos = 0;
meses[4].pendente_centavos = 0;
meses[9].faturamento_centavos = 0;
assert.deepEqual(agruparMeses(meses).map(g => g.map(m => m.mes)),
  [[1, 2, 3], [4], [5], [6, 7, 8, 9], [10], [11, 12]]);
""")


def test_linha_do_banco_nao_liga_meses_separados_por_lacuna():
    executar("""
const document = {
  createElementNS(ns, tag) {
    return { tag, children: [], setAttribute(k, v) { this[k] = v; }, append(el) { this.children.push(el); } };
  }
};
const meses = [0, 100, null, 50].map((entradas_centavos, i) => ({ mes: i + 1, entradas_centavos }));
const svg = linhaDoBanco(meses, 200);
assert.deepEqual(svg.children.map(el => el.tag), ["circle", "line", "circle", "circle"]);
assert.equal(svg.children[1].y1, "100%");
assert.equal(svg.children[1].y2, "50%");
""")


def test_resposta_de_ano_anterior_nao_substitui_a_ultima():
    executar("""
const pedidos = [], desenhados = [];
const api = () => ({ resumo_ano: () => new Promise(resolve => pedidos.push(resolve)) });
const desenharSeMudou = (_, r) => desenhados.push(r.ano);
(async () => {
  resumoAno.ano = 2024;
  const primeiro = carregarResumo();
  resumoAno.ano = 2026;
  const ultimo = carregarResumo();
  pedidos[1]({ ano: 2026 });
  await ultimo;
  pedidos[0]({ ano: 2024 });
  await primeiro;
  assert.deepEqual(desenhados, [2026]);
  assert.equal(resumoAno.dados.ano, 2026);
})();
""")

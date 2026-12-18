"""Regressões das janelas e da troca de modelos nas Configurações."""

import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parent.parent / "omac" / "ui"
NODE = shutil.which("node")


def rodar(arquivo, corpo):
    if not NODE:
        pytest.skip("Node não está instalado nesta máquina")
    codigo = """
const assert = require("node:assert/strict");
const modulos = {}, acoes = {};
""" + (UI / arquivo).read_text(encoding="utf-8") + """
(async () => {
""" + corpo + """
})().catch(e => { console.error(e); process.exitCode = 1; });
"""
    r = subprocess.run([NODE], input=codigo, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr


def test_copiar_fora_de_ordem_repetir_corrigir_e_trocar_de_emissao():
    rodar("emitir.js", """
const pessoa = { contato_id: "a", nome: "Lia Exemplo", cpf: "000.000.000-00" };
emissao.dados = { id: "a", pessoas: [pessoa] };
emissao.atendimento = { data: "2026-03-14", valor_centavos: 1750 };
global.dataBR = dia => dia.split("-").reverse().join("/");
const linhas = ["nome", "cpf", "data", "valor"].map(campo => ({
  dataset: { campo }, classList: { toggle() {} },
  setAttribute(k, v) { this[k] = v; }, removeAttribute(k) { delete this[k]; },
  querySelector() { return this; }
}));
const progresso = {};
global.$ = s => s === "#emitir-progresso" ? progresso : { open: true, lastChild: { textContent: "Campo" } };
global.$$ = () => linhas;
global.copiarTexto = async () => true;
await copiarDaEmissao("cpf");
await copiarDaEmissao("cpf");
assert.equal(progresso.textContent, "1 de 4 copiados");
assert.equal(linhas[1].href, "#i-ok");
assert.equal(linhas[0]["aria-current"], "step");
await copiarDaEmissao("nome");
assert.equal(linhas[2]["aria-current"], "step");
assert.equal(linhas[0]["aria-current"], undefined);
pessoa.cpf = "111.111.111-11";
marcarCopias();
assert.equal(linhas[1].href, "#i-copiar");
assert.equal(linhas[1]["aria-current"], "step");
let concluir;
global.copiarTexto = () => new Promise(resolve => concluir = resolve);
const pendente = copiarDaEmissao("data");
emissao.copiados = new Set();
concluir(true);
await pendente;
assert.equal(emissao.copiados.size, 0);
assert.equal(preencherComando("Valor [valor]").pronto, "Valor 17,50");
""")


def test_renomear_so_realca_o_trecho_diferente_sem_editar_o_campo():
    rodar("emitir.js", """
const de = { textContent: "001 - Lia - 10.pdf" };
const para = { value: "001 - Bia - 10" };
let partes;
global.texto = (tag, valor) => ({ tag, valor });
global.$ = s => s.endsWith("-de") ? de : s.endsWith("-para") ? para : {
  replaceChildren(...itens) { partes = itens; }
};
realcarNomeDaNota();
assert.equal(partes[1].tag, "mark");
assert.equal(partes[1].valor, "B");
assert.equal(para.value, "001 - Bia - 10");
para.value = "001 - Lia - 10";
realcarNomeDaNota();
assert.equal(partes[1].hidden, true);
""")


def test_busca_e_atalho_mostram_um_modelo_por_vez():
    rodar("cfg-menu.js", """
const modelos = ["um", "dois"].map(id => ({ id, hidden: true }));
const atalhos = modelos.map(m => ({
  dataset: { alvo: m.id },
  setAttribute(k, v) { this[k] = v; }, removeAttribute(k) { delete this[k]; }
}));
global.$$ = s => s.includes("sub-mensagens") ? atalhos : modelos;
global.$ = () => ({});
cfgMenu.categoria = "mensagens";
acoes["cfg-atalho"](atalhos[0]);
assert.deepEqual(modelos.map(m => m.hidden), [false, true]);
global.rolarAteConfiguracao = () => {};
const alvo = {
  matches: () => false,
  closest: s => s === ".cfg-categoria" ? { dataset: { categoria: "mensagens" } }
    : s === ".cfg-msg" ? modelos[1] : null
};
irParaElemento(alvo);
assert.deepEqual(modelos.map(m => m.hidden), [true, false]);
assert.equal(atalhos[1]["aria-current"], "true");
assert.equal(atalhos[0]["aria-current"], undefined);
""")


def test_ver_mais_filtra_por_paciente_e_ordena_por_data_em_varias_listas():
    rodar("ficha.js", """
const f = { id: "a", atendimentos: { qtd: 6, ultimos: [{ data: "2026-03-10" }] } };
const listas = [{ id: "l1", total: 5 }, { id: "l2", total: 3 }];
global.api = () => ({ atendimentos_listar: async (ano, mes, lista) => ({
  lista_id: lista || "l1", listas, meses: [[2026, 2, 2], [2026, 3, 2]],
  atendimentos: ["a", "b", ...(mes === 3 ? ["a"] : [])].map(contato_id => ({
    contato_id, data: mes === 3 ? "2026-03-10" : "2026-02-11", situacao: "pago"
  }))
}) });
const linhas = await atendimentosDaPessoa(f, () => true);
assert.equal(linhas.length, 6);
assert.ok(linhas.every(x => x.contato_id === "a" && x.pagamento === "Pago"));
assert.equal(linhas[3].data, "2026-03-10");
assert.equal(linhas[4].data, "2026-02-11");
""")

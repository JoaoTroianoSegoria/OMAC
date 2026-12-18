/* OMAC — Janela "Emitir nota" (botão Emitir da ficha de Atendimentos).
 *
 * À esquerda, o que o site da nota pede, cada um com Copiar: nome e CPF de quem recebe a nota
 * (o paciente ou um responsável; a última escolha fica guardada no contato), data e valor do
 * atendimento e, quando a nota sai no nome de um responsável, os dados do dependente.
 * À direita, os Comandos da categoria escolhida, com as [variáveis] já preenchidas. O [numero-nota]
 * é o maior número da pasta + 1: um palpite, que a conferência do PDF baixado corrige (notas.js).
 *
 * O CPF que estiver numa nota já emitida aparece como sugestão, e só é guardado quando alguém
 * clica em "Usar este CPF". Tudo fica só neste computador.
 *
 * Paciente sem responsável (1.16.0): o atalho "Adicionar responsável" usa a mesma linha de
 * responsável do cadastro (linhaDeResponsavel, contatos.js) e já deixa a nota no nome dele.
 */
"use strict";

const emissao = {
  pedido: 0,
  dados: null, // contatos_cpf: {id, nome, pessoas, escolhido, site, categoria, proximo_numero}
  atendimento: null,
  escolhido: "",
  editando: false,
  categorias: [],
  copiados: new Set(), // campo ou comando e conteúdo copiado nesta emissão
};

// Variáveis dos comandos (iguais em maiúscula ou minúscula). As do dependente só existem
// quando a nota sai no nome de outra pessoa.
const VARIAVEIS_DO_DEPENDENTE = ["nome-do-dependente", "cpf-dependente", "data-nascimento-dependente"];
const RE_VARIAVEL = /\[([^\[\]\n]{1,40})\]/g;

modulos.emitir = {
  ligar() {
    // notas.js também troca o nome ao abrir e ao escolher outra pessoa.
    $("#nt-renomear-para").addEventListener("input", realcarNomeDaNota);
    new MutationObserver(realcarNomeDaNota).observe($("#nt-renomear"), {
      attributes: true, subtree: true, attributeFilter: ["open", "aria-pressed"],
    });
    $("#form-emitir-cpf").addEventListener("submit", (e) => { e.preventDefault(); salvarCpfDaEmissao($("#emitir-cpf-campo").value); });
    $("#form-emitir-dep").addEventListener("submit", (e) => { e.preventDefault(); salvarDependente(); });
    $("#emitir-categoria").addEventListener("change", (e) => escolherCategoriaDaEmissao(e.target.value));
    $("#form-emitir-resp").addEventListener("submit", (e) => { e.preventDefault(); salvarResponsavelDaEmissao(); });
    $("#emitir-resp-lista").addEventListener("change", (e) => {
      if (e.target.classList.contains("ct-resp-nome")) preencherTelefoneDoResponsavel(e.target);
    });
  },
};

Object.assign(acoes, {
  "emitir-quem": (alvo) => escolherQuemRecebeANota(alvo.dataset.id),
  "emitir-copiar": (alvo) => copiarDaEmissao(alvo.dataset.campo),
  "emitir-copiar-comando": (alvo) => copiarComandoDaEmissao(alvo.dataset.id),
  "emitir-alterar-cpf": () => { emissao.editando = true; desenharEmissao(); $("#emitir-cpf-campo").focus(); },
  "emitir-cancelar-cpf": () => { emissao.editando = false; desenharEmissao(); },
  "emitir-usar-sugestao": () => salvarCpfDaEmissao(pessoaDaEmissao().sugestao.cpf),
  "emitir-dep-alterar": () => abrirFormDependente(),
  "emitir-dep-cancelar": () => { $("#form-emitir-dep").hidden = true; },
  "emitir-resp-abrir": abrirFormResponsavel,
  "emitir-resp-cancelar": () => { $("#form-emitir-resp").hidden = true; desenharEmissao(); },
  "emitir-site": async () => { const r = await api().abrir_site_nota(); if (r.erro) mostrarToast(r.erro, { erro: true }); },
  "emitir-fechar": () => $("#emitir").close(),
});

/* `atendimento` (opcional): a linha da ficha, para a data, o valor e o tratamento. */
async function abrirEmissao(contatoId, atendimento = null) {
  const pedido = ++emissao.pedido;
  const [r, cmds] = await Promise.all([api().contatos_cpf(contatoId), api().comandos_listar()]);
  if (pedido !== emissao.pedido) return;
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  emissao.dados = r;
  emissao.atendimento = atendimento;
  emissao.escolhido = r.escolhido;
  emissao.editando = false;
  emissao.copiados = new Set();
  $("#emitir-confirmacao").textContent = "";
  emissao.categorias = cmds.erro ? [] : cmds.categorias;
  $("#emitir-titulo").textContent = `Emitir nota: ${r.nome}`;
  const linha = $("#emitir-atendimento");
  linha.replaceChildren();
  if (atendimento) {
    linha.append(`Atendimento de ${dataBR(atendimento.data)}`);
    if (atendimento.tratamento) linha.append(` · ${atendimento.tratamento}`);
  }
  linha.hidden = !atendimento;
  $("#emitir-site").hidden = !r.site;
  $("#form-emitir-dep").hidden = true;
  $("#form-emitir-resp").hidden = true;
  desenharCategoriasDaEmissao();
  desenharEmissao();
  $("#emitir").showModal();
  if (!$("#form-emitir-cpf").hidden) $("#emitir-cpf-campo").focus();
}

const pessoaDaEmissao = () => emissao.dados.pessoas.find((p) => p.contato_id === emissao.escolhido) || emissao.dados.pessoas[0];

/* O paciente do atendimento, quando a nota sai no nome de outra pessoa (mãe, pai...). */
function dependenteDaEmissao() {
  const p = pessoaDaEmissao();
  return p.contato_id === emissao.dados.id ? null : emissao.dados.pessoas.find((x) => x.contato_id === emissao.dados.id);
}

/* A data da nota (a competência): o dia do pagamento escolhido (1.17.0); sem ele, o do atendimento. */
function dataDaEmissao() {
  const a = emissao.atendimento;
  if (!a) return "";
  return a.pago_em && a.pago_confirmado ? a.pago_em : a.data;
}

/* Valor só com número, como o site da nota pede: 180,00. */
const valorDaEmissao = () => {
  const a = emissao.atendimento;
  return a && a.valor_centavos != null ? (a.valor_centavos / 100).toFixed(2).replace(".", ",") : "";
};

function desenharEmissao() {
  const r = emissao.dados;
  const p = pessoaDaEmissao();
  const a = emissao.atendimento;
  $("#emitir-quem-campo").hidden = r.pessoas.length < 2;
  $("#emitir-quem").replaceChildren(...r.pessoas.map((x) => {
    const b = Object.assign(document.createElement("button"), { type: "button", className: "escolha" });
    b.dataset.acao = "emitir-quem";
    b.dataset.id = x.contato_id;
    const papel = x.papel ? x.papel[0].toUpperCase() + x.papel.slice(1) : "Paciente";
    b.textContent = `${papel}: ${x.nome}`;
    b.setAttribute("aria-pressed", String(x.contato_id === p.contato_id));
    return b;
  }));
  $("#emitir-nome").textContent = p.nome;
  $("#emitir-cpf").textContent = p.cpf;
  $("#emitir-linha-cpf").hidden = !p.cpf;
  $("#emitir-alterar-cpf").hidden = !p.cpf || emissao.editando;
  $("#emitir-linha-data").hidden = !a;
  if (a) {
    // Pagou noutro dia: a data é a do pagamento, e o dia do atendimento fica embaixo.
    const dia = dataDaEmissao();
    $("#emitir-data").replaceChildren(dataBR(dia));
    if (dia !== a.data) $("#emitir-data").append(texto("small", `pagamento · atendimento em ${dataBR(a.data)}`, "emitir-data-obs"));
  }
  $("#emitir-linha-valor").hidden = !a || a.valor_centavos == null;
  if (a && a.valor_centavos != null) $("#emitir-valor").replaceChildren(dinheiro(a.valor_centavos));
  const sugestao = p.sugestao;
  $("#emitir-sugestao").hidden = !sugestao || emissao.editando;
  if (sugestao) {
    $("#emitir-sugestao-texto").textContent = p.cpf
      ? `A nota nº ${sugestao.numero} saiu com outro CPF: ${sugestao.cpf}. Confira qual está certo.`
      : `Achei o CPF na nota nº ${sugestao.numero}: ${sugestao.cpf}.`;
  }
  // Sem CPF, o campo já aparece para digitar; com CPF, só pelo lápis.
  const digitar = !p.cpf || emissao.editando;
  $("#form-emitir-cpf").hidden = !digitar;
  $("#emitir-cpf-rotulo").textContent = `CPF de ${p.nome}`;
  $("#emitir-cancelar-cpf").hidden = !p.cpf;
  if (digitar) $("#emitir-cpf-campo").value = p.cpf || "";
  $("#emitir-erro").hidden = true;

  // Sem responsável: com o CPF do paciente faltando, a pergunta; com ele, só o botão pequeno.
  const paciente = r.pessoas.find((x) => x.contato_id === r.id) || r.pessoas[0];
  const semResponsavel = r.pessoas.length < 2 && $("#form-emitir-resp").hidden;
  $("#emitir-resp-oferta").hidden = !semResponsavel || !!paciente.cpf;
  $("#emitir-resp-link").hidden = !semResponsavel || !paciente.cpf;

  const dep = dependenteDaEmissao();
  $("#emitir-dependente").hidden = !dep;
  if (dep) {
    $("#emitir-dep-nome").textContent = dep.nome;
    $("#emitir-dep-documento").textContent = dep.cpf || "Sem CPF";
    $("#emitir-dep-nascimento").textContent = dep.nascimento ? dataBR(dep.nascimento) : "Sem data de nascimento";
    $("#emitir-dep-documento").parentElement.disabled = !dep.cpf;
    $("#emitir-dep-nascimento").parentElement.disabled = !dep.nascimento;
  }
  desenharComandosDaEmissao();
}

function escolherQuemRecebeANota(id) {
  emissao.escolhido = id;
  emissao.editando = false;
  $("#form-emitir-dep").hidden = true;
  desenharEmissao();
  api().contatos_nota_para(emissao.dados.id, id); // só lembra a escolha; não precisa esperar
}

function camposDaEmissao() {
  const p = pessoaDaEmissao();
  const dep = dependenteDaEmissao();
  return {
    nome: p.nome, cpf: p.cpf, data: emissao.atendimento ? dataBR(dataDaEmissao()) : "", valor: valorDaEmissao(),
    "dep-nome": dep?.nome, "dep-documento": dep?.cpf, "dep-nascimento": dep?.nascimento && dataBR(dep.nascimento),
  };
}

// Só os dados entram na contagem. Os textos prontos são opcionais.
function marcarCopias() {
  const campos = camposDaEmissao();
  let total = 0, feitos = 0, seguinte = null;
  for (const b of $$("#emitir .emitir-copia")) {
    const { campo, id } = b.dataset;
    const valor = campo ? campos[campo] : b.pronto;
    const copiado = !!valor && emissao.copiados.has(JSON.stringify([campo || id, valor]));
    if (campo && valor) {
      total++;
      if (copiado) feitos++;
      else seguinte ||= b;
    }
    b.classList.toggle("emitir-copiado", copiado);
    b.querySelector("use").setAttribute("href", copiado ? "#i-ok" : "#i-copiar");
    if (b === seguinte) b.setAttribute("aria-current", "step");
    else b.removeAttribute("aria-current");
    b.setAttribute("aria-description", copiado ? "Já copiado" : b === seguinte ? "A seguir" : "");
    b.title = copiado ? "Já copiado. Copiar novamente" : b === seguinte ? "A seguir · Copiar" : "Copiar";
  }
  $("#emitir-progresso").textContent = `${feitos} de ${total} copiados`;
}

async function copiarDaEmissao(campo) {
  const valor = camposDaEmissao()[campo];
  if (!valor) return;
  const rotulo = $(`#emitir [data-campo="${campo}"] .rotulo-campo`).lastChild.textContent;
  await registrarCopia(campo, valor, rotulo);
}

async function registrarCopia(chave, valor, rotulo) {
  const copiados = emissao.copiados;
  const ok = await copiarTexto(valor);
  if (copiados !== emissao.copiados || !$("#emitir").open) return;
  if (!ok) return mostrarToast("Não consegui copiar. Selecione o texto e use Ctrl+C.", { erro: true });
  copiados.add(JSON.stringify([chave, valor]));
  marcarCopias();
  $("#emitir-confirmacao").textContent = `Copiado: ${rotulo}.`;
}

function lembrarDasMudancas(r) {
  emissao.dados = r;
  if (contatos.lista.length) carregarContatos(); // a janela de contato mostra o dado novo
}

async function salvarCpfDaEmissao(valor) {
  const p = pessoaDaEmissao();
  const dados = emissao.dados;
  const r = await api().contatos_salvar_cpf(dados.id, p.contato_id, valor);
  if (dados !== emissao.dados || p !== pessoaDaEmissao()) return;
  if (r.erro) {
    $("#emitir-erro").textContent = r.erro;
    $("#emitir-erro").hidden = false;
    return;
  }
  lembrarDasMudancas(r);
  emissao.escolhido = p.contato_id;
  emissao.editando = false;
  desenharEmissao();
  mostrarToast(valor.trim() ? `CPF de ${p.nome} guardado.` : `CPF de ${p.nome} apagado.`);
}

/* ---------- Adicionar responsável (paciente sem nenhum) ---------- */

async function abrirFormResponsavel() {
  const dados = emissao.dados;
  if (!contatos.lista.length) await carregarContatos(); // a lista de nomes do campo
  if (dados !== emissao.dados || !$("#emitir").open) return;
  const linha = linhaDeResponsavel(null);
  linha.querySelector(".btn-linha")?.remove(); // o "tirar" do cadastro: aqui é o Cancelar
  $("#emitir-resp-lista").replaceChildren(linha);
  $("#emitir-resp-titulo").textContent = `Responsável de ${emissao.dados.nome}`;
  $("#form-emitir-resp").hidden = false;
  emissao.editando = false;
  desenharEmissao();
  linha.querySelector(".ct-resp-nome").focus();
}

async function salvarResponsavelDaEmissao() {
  const li = $("#emitir-resp-lista li");
  const dados = emissao.dados;
  const r = await api().contatos_adicionar_responsavel(dados.id, {
    nome: li.querySelector(".ct-resp-nome").value,
    papel: li.querySelector(".ct-resp-papel").value,
    telefone: li.querySelector(".ct-resp-tel").value,
    cpf: li.querySelector(".ct-resp-cpf").value,
  });
  if (dados !== emissao.dados) return;
  if (r.erro) {
    $("#emitir-erro").textContent = r.erro;
    $("#emitir-erro").hidden = false;
    return;
  }
  lembrarDasMudancas(r);
  emissao.escolhido = r.escolhido; // a nota já fica no nome do responsável
  $("#form-emitir-resp").hidden = true;
  desenharEmissao();
  mostrarToast(`${r.adicionado} agora é responsável de ${r.nome}. A nota sai no nome de ${r.adicionado}.`);
  if (!pessoaDaEmissao().cpf) $("#emitir-cpf-campo").focus();
}

/* ---------- Dependente: CPF e nascimento ---------- */

function abrirFormDependente() {
  const dep = dependenteDaEmissao();
  if (!dep) return;
  $("#emitir-dep-cpf").value = dep.cpf || "";
  $("#emitir-dep-nasc").value = dep.nascimento || "";
  $("#form-emitir-dep").hidden = false;
  (dep.cpf ? $("#emitir-dep-nasc") : $("#emitir-dep-cpf")).focus();
}

async function salvarDependente() {
  const dep = dependenteDaEmissao();
  const id = emissao.dados.id;
  const nascimento = $("#emitir-dep-nasc").value;
  let r = await api().contatos_salvar_cpf(id, dep.contato_id, $("#emitir-dep-cpf").value);
  if (!r.erro) r = await api().contatos_salvar_nascimento(id, dep.contato_id, nascimento);
  if (dep !== dependenteDaEmissao()) return;
  if (r.erro) {
    $("#emitir-erro").textContent = r.erro;
    $("#emitir-erro").hidden = false;
    return;
  }
  const escolhido = emissao.escolhido;
  lembrarDasMudancas(r);
  emissao.escolhido = escolhido; // guardar o CPF do dependente não muda de quem é a nota
  api().contatos_nota_para(id, escolhido);
  $("#form-emitir-dep").hidden = true;
  desenharEmissao();
  mostrarToast(`Dados de ${dep.nome} guardados.`);
}

/* ---------- Comandos ao lado ---------- */

function desenharCategoriasDaEmissao() {
  const sel = $("#emitir-categoria");
  sel.replaceChildren(new Option("Escolha a categoria", ""),
    ...emissao.categorias.map((c) => new Option(c.nome, c.id)));
  const guardada = emissao.categorias.some((c) => c.id === emissao.dados.categoria) ? emissao.dados.categoria : "";
  sel.value = guardada;
}

async function escolherCategoriaDaEmissao(id) {
  emissao.dados.categoria = id;
  desenharComandosDaEmissao();
  const r = await api().contatos_categoria_emissao(id);
  if (r.erro) mostrarToast(r.erro, { erro: true });
}

/* Os valores das variáveis agora (mudam quando troca quem recebe a nota). "" = falta o dado. */
function valoresDaEmissao() {
  const p = pessoaDaEmissao();
  const a = emissao.atendimento;
  const dep = dependenteDaEmissao();
  return {
    "nome": p.nome,
    "cpf": p.cpf,
    "data-competencia": a ? dataBR(dataDaEmissao()) : "",
    "valor": valorDaEmissao(),
    // Para o nome do PDF: 000000013, 23-11 e 21-11.
    "numero-nota": emissao.dados.proximo_numero ? String(emissao.dados.proximo_numero).padStart(9, "0") : "",
    "data-hoje": diaMesHoje(),
    "comp": a ? dataBR(dataDaEmissao()).slice(0, 5).replace("/", "-") : "",
    "tratamento": a ? a.tratamento : "",
    "nome-do-dependente": dep ? dep.nome : "",
    "cpf-dependente": dep ? dep.cpf : "",
    "data-nascimento-dependente": dep && dep.nascimento ? dataBR(dep.nascimento) : "",
  };
}

function diaMesHoje() {
  const hoje = new Date();
  return `${String(hoje.getDate()).padStart(2, "0")}-${String(hoje.getMonth() + 1).padStart(2, "0")}`;
}

const ROTULOS_DA_FALTA = {
  "cpf": (v) => `o CPF de ${v.nome}`,
  "data-competencia": () => "a data do atendimento",
  "comp": () => "a data do atendimento",
  "numero-nota": () => "o número da próxima nota: a pasta das notas está vazia ou não foi escolhida",
  "valor": () => "o valor do atendimento",
  "tratamento": () => "o tratamento do atendimento",
  "cpf-dependente": (v) => `o CPF de ${v["nome-do-dependente"]}`,
  "data-nascimento-dependente": (v) => `a data de nascimento de ${v["nome-do-dependente"]}`,
};

/* O texto pronto, o que falta preencher e se o comando precisa de dependente (e não tem). */
function preencherComando(texto, destino = null) {
  const v = valoresDaEmissao();
  const usadas = [...texto.matchAll(RE_VARIAVEL)].map((m) => m[1].trim().toLowerCase()).filter((n) => n in v);
  const semDependente = !dependenteDaEmissao() && usadas.some((n) => VARIAVEIS_DO_DEPENDENTE.includes(n));
  const faltam = semDependente ? [] : [...new Set(usadas.filter((n) => !v[n]))].map((n) => (ROTULOS_DA_FALTA[n] || (() => n))(v));
  let inicio = 0;
  const pronto = texto.replace(RE_VARIAVEL, (todo, nome, pos) => {
    const chave = nome.trim().toLowerCase();
    const valor = Object.hasOwn(v, chave) && v[chave] ? v[chave] : todo;
    if (destino) {
      destino.append(texto.slice(inicio, pos), chave === "valor" && v.valor
        ? dinheiro(emissao.atendimento.valor_centavos, valorDaEmissao) : valor);
      inicio = pos + todo.length;
    }
    return valor;
  });
  if (destino) destino.append(texto.slice(inicio));
  return { pronto, faltam, semDependente };
}

function desenharComandosDaEmissao() {
  const categoria = emissao.categorias.find((c) => c.id === emissao.dados.categoria);
  const lista = $("#emitir-comandos-lista");
  const vazio = $("#emitir-comandos-vazio");
  vazio.hidden = !!(categoria && categoria.comandos.length);
  vazio.textContent = !emissao.categorias.length ? "Nenhum texto pronto ainda. Crie em Textos prontos, no menu."
    : !categoria ? "Escolha a categoria com os textos que você usa para emitir a nota."
      : "Essa categoria não tem textos. Crie em Textos prontos, no menu.";
  lista.replaceChildren(...(categoria?.comandos || []).map((c) => {
    const trecho = texto("span", "", "emitir-comando-texto");
    const { pronto, faltam, semDependente } = preencherComando(c.texto, trecho);
    const b = Object.assign(document.createElement("button"), { type: "button", className: "emitir-copia", pronto });
    b.dataset.acao = "emitir-copiar-comando";
    b.dataset.id = c.id;
    b.setAttribute("aria-label", `Copiar ${c.nome}`);
    b.disabled = semDependente;
    b.append(texto("span", c.nome, "rotulo-campo"), trecho, $("#emitir-copiar-cpf svg").cloneNode(true));
    const li = texto("li", b);
    if (semDependente) li.append(texto("p", "Esta nota não tem dependente.", "dica"));
    else if (faltam.length) li.append(texto("p", `Falta ${faltam.join(", ")}.`, "emitir-comando-falta"));
    return li;
  }));
  marcarCopias();
}

async function copiarComandoDaEmissao(id) {
  const categoria = emissao.categorias.find((c) => c.id === emissao.dados.categoria);
  const comando = categoria && categoria.comandos.find((c) => c.id === id);
  if (!comando) return;
  const { pronto, faltam, semDependente } = preencherComando(comando.texto);
  if (semDependente) return;
  if (faltam.length) {
    // Melhor não mandar a descrição pela metade para a nota: pede o dado antes.
    mostrarToast(`Preencha antes: ${faltam.join(", ")}.`, { erro: true });
    if (faltam.some((f) => f.includes(dependenteDaEmissao()?.nome || "\u0000"))) abrirFormDependente();
    else if (!pessoaDaEmissao().cpf) $("#emitir-cpf-campo").focus();
    return;
  }
  await registrarCopia(id, pronto, comando.nome);
}

/* Renomear: compara só o nome, sem a extensão que o campo omite. */
function realcarNomeDaNota() {
  const de = $("#nt-renomear-de").textContent.replace(/\.pdf$/i, "");
  const para = $("#nt-renomear-para").value.replace(/\.pdf$/i, "");
  const limite = Math.min(de.length, para.length);
  let inicio = 0, fim = 0;
  while (inicio < limite && de[inicio] === para[inicio]) inicio++;
  while (fim < limite - inicio && de.at(-1 - fim) === para.at(-1 - fim)) fim++;
  const corte = para.length - fim;
  const trecho = texto("mark", para.slice(inicio, corte));
  $("#nt-previa").replaceChildren(para.slice(0, inicio), trecho, para.slice(corte), ".pdf");
  trecho.hidden = de === para;
}

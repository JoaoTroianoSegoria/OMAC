/* OMAC — Lembretes: notas a enviar, contas e lembretes livres (os Comandos viraram Textos prontos).
 *
 * No WhatsApp o OMAC só deixa a conversa pronta: quem aperta enviar é a pessoa.
 * Quem recebe os lembretes de contas é um contato (Configurações). */
"use strict";

const whats = {
  aba: "enviar",
  notas: [],
  enviadasAgora: new Set(), // marcadas nesta sessão: só elas saem da lista com o visto
  contas: [],
  destinatario: null, // contato que recebe os lembretes
  livres: { em_aberto: [], programados: [], feitos: [], padrao: "", nomes: [] },
  livreEditando: null,
  repetir: "nao", // repetição escolhida no formulário de lembrete
  termina: false, // 1.18.0: "Ao marcar Feito: Termina" (só nos que repetem todo dia/semana/mês)
  diaVisto: new Date().toDateString(), // para mostrar os lembretes de novo quando o dia vira com o app aberto
  contaEditando: null,
  mesContas: "", // "AAAA-MM" da coluna "este mês" das contas
  lembrete: null,
};

modulos.lembretes = {
  aoMostrar: carregarWhats,
  carregar: carregarWhats,
  antesDeMostrar(aba) { whats.aba = aba; },
  irParaAba: mostrarAbaWhats,
  ligar() {
    $("#form-conta").addEventListener("submit", salvarConta);
    $("#form-livre").addEventListener("submit", salvarLivre);
    for (const evento of ["focus", "input", "click"]) {
      $("#livre-titulo").addEventListener(evento, () => detalhesDoLivre(true));
    }
    $("#form-livre").addEventListener("keydown", (e) => {
      if (e.key !== "Escape" || $("#lb-detalhes").hidden) return;
      e.preventDefault();
      $("#livre-titulo").focus();
      detalhesDoLivre(false);
    });
    $("#form-destinatario").addEventListener("submit", (e) => { e.preventDefault(); definirDestinatario(); });
    $("#cfg-destinatario").addEventListener("change", definirDestinatario);
    $("#conta-dia").replaceChildren(...diasDoMes().map((d) => new Option(`Dia ${d}`, String(d))));
    $("#cfg-fechamento").replaceChildren(new Option("Desligado", "0"),
      ...diasDoMes(28).map((d) => new Option(`Todo dia ${d}`, String(d))));
    $("#livre-dia-mes").replaceChildren(...diasDoMes().map((d) => new Option(`Dia ${d}`, String(d))));
    limparFormularioLivre();
    aplicarConfig();
    // O OMAC costuma ficar aberto o dia todo: na virada do dia, os lembretes aparecem sozinhos.
    setInterval(() => {
      const hoje = new Date().toDateString();
      if (hoje === whats.diaVisto) return;
      whats.diaVisto = hoje;
      verLembretesDoDia();
      if (estado.view === "lembretes") {
        carregarLivres();
        carregarContas();
      }
    }, 5 * 60000);
  },
  aoIniciar() {
    verLembretesDoDia();
    carregarDestinatario();
  },
};

function diasDoMes(fim = 31) {
  return Array.from({ length: fim }, (_, i) => i + 1);
}

Object.assign(acoes, {
  "whats-aba": (alvo) => mostrarAbaWhats(alvo.dataset.aba),
  "whats-enviar": (alvo) => abrirEnvioDeNotas([Number(alvo.dataset.numero)], { umaPorVez: true }),
  "whats-ja-enviada": marcarSemEnviar,
  "whats-conta-editar": (alvo) => editarConta(whats.contas[Number(alvo.dataset.indice)]),
  "whats-conta-apagar": (alvo) => apagarConta(whats.contas[Number(alvo.dataset.indice)]),
  "whats-conta-paga": marcarContaPaga,
  "whats-lembrete-paga": marcarPagaNoLembrete,
  "lb-nova-conta": () => {
    mostrarFormularioConta(true);
    $("#conta-nome").focus();
  },
  "whats-conta-cancelar": limparFormularioConta,
  "whats-ver-lembretes": () => verLembretesDoDia(true),
  "lb-lembrar": (alvo) => abrirEnvioDeContas(whats.contas[Number(alvo.dataset.indice)].nome),
  "lb-lembrar-todas": () => abrirEnvioDeContas(null),
  "lb-livre-feito": (alvo) => marcarComConfirmacao(alvo, perguntasDoLivre(alvo.dataset.titulo), () => marcarLivre(alvo.dataset.id, true, alvo)),
  "lb-livre-desfazer": async (alvo) => {
    if (await perguntarMarca(alvo, false, perguntasDoLivre(alvo.dataset.titulo))) marcarLivre(alvo.dataset.id, false);
  },
  "lb-livre-editar": (alvo) => editarLivre(alvo.dataset.id),
  "lb-livre-apagar": (alvo) => apagarLivre(alvo.dataset.id),
  "lb-livre-cancelar": limparFormularioLivre,
  "lb-repetir": (alvo) => escolherRepeticao(alvo.dataset.repetir),
  "lb-termina": (alvo) => escolherTermina(alvo.dataset.termina === "sim"),
  "lb-livre-enviar": (alvo) => abrirEnvioDeLivre(alvo.dataset.id),
  "lb-pop-feito": (alvo) => marcarComConfirmacao(alvo, perguntasDoLivre(alvo.dataset.titulo), () => marcarLivreNoLembrete(alvo)),
  "whats-fechar-lembretes": () => $("#lembretes").close(),
  "whats-ir-extrato": () => { $("#lembretes").close(); irPara("relatorio", "extrato"); },
  "whats-enviar-lembrete": enviarLembrete,
});

/* ---------- Abas ---------- */

function mostrarAbaWhats(aba) {
  whats.aba = aba;
  $$("#whats-abas .escolha").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.aba === aba)));
  $("#whats-enviar").hidden = aba !== "enviar";
  $("#whats-contas").hidden = aba !== "contas";
  $("#whats-livres").hidden = aba !== "livres";
  $("#whats-mensagens").hidden = aba !== "mensagens";
  if (aba === "mensagens") carregarMensagens();
}

async function carregarWhats() {
  mostrarAbaWhats(whats.aba);
  await Promise.all([carregarAEnviar(), carregarContas(), carregarDestinatario(), carregarLivres()]);
}

/* ---------- Notas a enviar ---------- */

let pedidoDeNotas = 0;
let ultimaListaDeNotas = 0;

/* Devolve false se não conseguiu (a lista continua a de antes). */
async function carregarAEnviar() {
  const pedido = ++pedidoDeNotas;
  const r = await api().notas_a_enviar();
  if (pedido !== pedidoDeNotas) return false;
  if (r.erro) {
    mostrarToast(r.erro, { erro: true });
    return false;
  }
  const notas = r.notas ?? [];
  ultimaListaDeNotas = pedido;
  const presentes = new Set(notas.map((n) => n.numero));
  const animar = !semAnimacao() && $("#whats-corpo").offsetWidth > 0;
  const saidas = [];
  // Dois envios rápidos podem aparecer na mesma leitura. Cada linha sai uma vez, pelo número.
  for (const linha of $$("#whats-corpo .lb-nota")) {
    if (!animar || presentes.has(Number(linha.dataset.numero))) {
      linha.saida?.cancel();
      linha.saida = null;
      linha.inert = false;
      continue;
    }
    linha.inert = true;
    if (!linha.saida) {
      // Enviada: primeiro confirma, depois sai. O PDF que sumiu da pasta só sai.
      const enviada = whats.enviadasAgora.has(Number(linha.dataset.numero));
      if (enviada) {
        const ja = linha.querySelector(".lb-ja");
        ja.innerHTML = '<svg class="ic"><use href="#i-ok"/></svg>Enviada';
        ja.classList.add("lb-enviada");
        marcarVisto(ja);
      }
      linha.saida = linha.animate([
        { transform: "none", opacity: 1 },
        { transform: "translateX(-.4rem)", opacity: 1, offset: .25 },
        { transform: "translateX(60%)", opacity: 0 },
      ], { delay: enviada ? 380 : 0, duration: 300, easing: "ease-in", fill: "forwards" });
    }
    saidas.push(linha.saida.finished);
  }
  if (saidas.length) {
    await Promise.allSettled(saidas);
    if (pedido !== ultimaListaDeNotas) return false;
  }
  whats.notas = notas;
  desenharSeMudou("lb-enviar", r, () => desenharAEnviar(r, saidas.length > 0));
  return true;
}

function linhaDaNotaAEnviar(n) {
  const linha = texto("li", "", "lb-nota");
  linha.dataset.numero = n.numero;
  linha.dataset.chave = n.numero;
  const dados = texto("div", "", "lb-dados");
  const dia = dataBR(n.competencia).slice(0, 5);
  dados.append(texto("strong", n.responsavel),
    texto("span", `nota ${n.numero} · dia ${dia}${n.dependente ? " · de " + n.dependente : ""}`, "dica"));
  const enviar = Object.assign(texto("button", "Enviar", "btn btn-peq"), { type: "button" });
  enviar.dataset.acao = "whats-enviar";
  enviar.dataset.numero = n.numero;
  enviar.setAttribute("aria-label", `Enviar a nota ${n.numero}`);
  const ja = Object.assign(texto("button", "Já enviei", "btn btn-peq lb-ja"), { type: "button" });
  ja.dataset.acao = "whats-ja-enviada";
  ja.dataset.numero = n.numero;
  ja.setAttribute("aria-label", `Já enviei a nota ${n.numero}: marcar como enviada`);
  linha.append(dados, dinheiro(n.valor_centavos), enviar, ja);
  return linha;
}

function desenharAEnviar(r, subir = false) {
  const linhas = () => $$("#whats-corpo [data-chave]");
  const antes = new Map(subir ? linhas().map((el) => [el.dataset.chave, el.getBoundingClientRect().top]) : []);
  const vazio = whats.notas.length === 0;
  $("#whats-qtd").textContent = vazio ? "" : `(${whats.notas.length})`;
  $("#whats-tabela").hidden = vazio;
  $("#whats-vazio").hidden = !vazio;
  $("#whats-vazio-pasta").hidden = !r.sem_pasta;
  const presa = r.sem_acesso ? `Não consegui abrir “${r.sem_acesso}”: pode faltar nota aqui. Feche o PDF se ele estiver aberto.` : "";
  $("#whats-vazio-titulo").textContent = r.sem_pasta ? "Escolha a pasta das notas"
    : presa ? "Não deu para conferir todas as notas" : "Nenhuma nota para enviar";
  $("#whats-vazio-texto").textContent = r.sem_pasta
    ? "Depois disso, cada nota nova aparece aqui até ser enviada."
    : presa || "Quando você salvar uma nota nova na pasta, ela aparece aqui.";
  $("#whats-inicio").textContent = presa && !vazio ? presa : r.inicio
    ? `Aqui entram as notas emitidas desde ${dataBR(r.inicio)}. Para enviar uma mais antiga, use o botão na tela de Notas fiscais.`
    : "";

  const foco = document.activeElement.closest("#whats-corpo button")?.dataset;
  const meses = new Map();
  for (const n of whats.notas) {
    const mes = n.competencia.slice(0, 7);
    if (!meses.has(mes)) meses.set(mes, []);
    meses.get(mes).push(n);
  }
  $("#whats-corpo").replaceChildren(...[...meses.keys()].sort().map((mes) => {
    const notas = meses.get(mes);
    const [ano, m] = mes.split("-");
    const grupo = document.createElement("section");
    const h = texto("h2", `${MESES[m - 1]} de ${ano}`);
    h.dataset.chave = mes;
    h.append(texto("span", plural(notas.length, "nota", "notas"), "dica"));
    const lista = document.createElement("ul");
    lista.append(...notas.map(linhaDaNotaAEnviar));
    grupo.append(h, lista);
    return grupo;
  }));
  if (foco) $(`#whats-corpo [data-acao="${foco.acao}"][data-numero="${foco.numero}"]`)?.focus({ preventScroll: true });
  if (!subir || semAnimacao()) return;
  for (const el of linhas()) {
    const y = antes.get(el.dataset.chave) - el.getBoundingClientRect().top;
    if (y > 0) el.animate([{ transform: `translateY(${y}px)` }, { transform: "none" }],
      { duration: 320, easing: "cubic-bezier(.2, .8, .2, 1)" });
  }
}

/* ---------- Enviar uma nota ----------
 * A mesma janela de várias notas (relatorio.js), com uma nota só. Daqui ela ainda oferece
 * "Já enviei, próxima nota" enquanto houver notas na lista. */

function notasMudaram() {
  notasEstado.chave = "";
  if (estado.view === "relatorio" && relatorio.aba === "notas") carregarNotas();
}

async function marcarSemEnviar(botao) {
  const numero = Number(botao.dataset.numero);
  const nome = botao.closest(".lb-nota").querySelector("strong").textContent;
  if (!(await perguntarMarca(botao, true, {
    marcar: [`Você já enviou a nota ${numero}, de ${nome}?`, "Marcar como enviada"],
  }))) return;
  const r = await api().notas_marcar_enviada(numero, true);
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  whats.enviadasAgora.add(numero);
  await carregarAEnviar();
  notasMudaram();
  mostrarToast(`Nota nº ${numero} marcada como enviada.`, {
    acoes: [["Desfazer", async () => {
      await api().notas_marcar_enviada(numero, false);
      whats.enviadasAgora.delete(numero);
      await carregarAEnviar();
      notasMudaram();
    }]],
  });
}

/* ---------- Contas ---------- */

let pedidoDeContas = 0;
async function carregarContas() {
  const pedido = ++pedidoDeContas;
  const r = await api().lembretes_contas();
  if (pedido !== pedidoDeContas) return;
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  desenharContas(r);
}

function situacaoDaConta(c) {
  if (c.este_mes === "paga") return ["Paga", "pago", "cor-pago", "✓"];
  return c.venceu ? ["Vencida", "nao_pago", "cor-nao", "!"] : ["Em aberto", "aguardando", "cor-receber", "·"];
}

function vencimentoDaConta(c, hoje) {
  const dias = Math.round((Date.parse(c.vencimento) - Date.parse(hoje)) / 86400000);
  const dia = Number(c.vencimento.slice(-2));
  if (c.este_mes === "paga") return `vencimento dia ${dia}`;
  if (dias < 0) return `venceu há ${plural(-dias, "dia", "dias")}`;
  if (!dias) return "vence hoje";
  return `vence dia ${dia}, daqui a ${plural(dias, "dia", "dias")}`;
}

function reguaDasContas(mes, contas, hoje) {
  const [ano, numero] = mes.split("-").map(Number);
  const dias = diasDoMes(new Date(ano, numero, 0).getDate());
  $("#lb-regua").replaceChildren(...dias.map((d) => {
    const data = `${mes}-${String(d).padStart(2, "0")}`;
    const dia = texto("div", "", "rg-dia");
    dia.setAttribute("role", "listitem");
    if (data === hoje) {
      dia.classList.add("rg-hoje");
      dia.setAttribute("aria-current", "date");
    }
    const coluna = texto("div", "", "rg-coluna");
    for (const c of contas.filter((x) => x.vencimento === data)) {
      const [estado, , cor, sinal] = situacaoDaConta(c);
      const ponto = texto("span", sinal, `lb-ponto ${cor}`);
      ponto.tabIndex = 0;
      ponto.setAttribute("role", "img");
      ponto.setAttribute("aria-label", `${c.nome}, dia ${d}, ${estado.toLowerCase()}`);
      coluna.append(ponto);
    }
    dia.append(coluna, texto("small", d));
    return dia;
  }));
}

function linhaDaConta(c, i, passado, hoje) {
  const linha = texto("li", "", "lb-conta");
  const dados = texto("div", "", "lb-dados");
  dados.append(texto("strong", c.nome), texto("span", vencimentoDaConta(c, hoje), "dica"));
  if (c.mes_passado === "nao_paga") {
    const anterior = texto("button", `${passado.toLowerCase()} sem marcar`, "lb-passado");
    anterior.type = "button";
    anterior.dataset.acao = "whats-conta-paga";
    anterior.dataset.indice = i;
    anterior.dataset.mes = new Date(Date.parse(`${whats.mesContas}-01`) - 86400000).toISOString().slice(0, 7);
    anterior.setAttribute("aria-label", `${anterior.textContent}. Marcar ${c.nome} como paga em ${passado}`);
    dados.append(anterior);
  }
  const [estado, classe] = situacaoDaConta(c);
  const rotulo = texto("label", "", `sit sit-${classe}`);
  const caixa = Object.assign(document.createElement("input"), {
    type: "checkbox", className: "sit-caixa", checked: c.este_mes === "paga",
  });
  caixa.dataset.acao = "whats-conta-paga";
  caixa.dataset.indice = i;
  caixa.setAttribute("aria-label", `${c.nome} paga neste mês`);
  if (caixa.checked) rotulo.innerHTML = '<svg class="ic"><use href="#i-ok"/></svg>';
  rotulo.prepend(caixa);
  rotulo.append(estado);
  const botoes = texto("div", "", "lb-livre-botoes");
  if (c.em_aberto) botoes.append(botaoIcone("lb-lembrar", "i-whats", `Enviar lembrete de ${c.nome}`, { indice: i }));
  botoes.append(botaoIcone("whats-conta-editar", "i-lapis", `Alterar ${c.nome}`, { indice: i }),
    botaoIcone("whats-conta-apagar", "i-lixeira", `Apagar ${c.nome}`, { indice: i }));
  linha.append(dados, rotulo, botoes);
  return linha;
}

function desenharContas(r) {
  pedidoDeContas++;
  const hoje = hojeISO();
  const contas = [...r.contas].sort((a, b) =>
    Number(a.este_mes === "paga") - Number(b.este_mes === "paga") || a.vencimento.localeCompare(b.vencimento));
  whats.contas = contas;
  whats.mesContas = r.mes;
  $("#contas-tabela").hidden = $("#lb-mes").hidden = contas.length === 0;
  $("#contas-th-mes").textContent = r.nome_mes;
  $("#contas-th-passado").textContent = contas.some((c) => c.mes_passado === "nao_paga") ? r.nome_mes_passado : "";
  reguaDasContas(r.mes, contas, hoje);
  if (!contas.length) mostrarFormularioConta(true);
  else if (!$("#form-conta").hidden) $("#form-conta-cancelar").hidden = false;
  const abertas = contas.filter((c) => c.em_aberto).length;
  $("#lb-qtd-contas").textContent = abertas ? `(${abertas})` : "";
  $("#lb-barra-contas").hidden = abertas === 0;
  $("#lb-barra-texto").textContent = `${plural(abertas, "conta tem", "contas têm")} pagamento em aberto${r.destinatario ? `. O lembrete vai para ${r.destinatario}.` : "."}`;
  desenharDicaDoDestinatario();
  $("#contas-corpo").replaceChildren(...contas.map((c, i) => linhaDaConta(c, i, r.nome_mes_passado, hoje)));
}

const perguntasDaConta = (nome, mes) => ({
  marcar: [`Marcar ${nome} como paga em ${nomeDoMes(mes)}?`, "Marcar como paga"],
  desmarcar: [`Tirar o pago de ${nome} em ${nomeDoMes(mes)}?`, "Tirar o pago"],
});

/* A caixa deste mês ou o botão do mês passado (data-mes). */
async function marcarContaPaga(caixa) {
  const conta = whats.contas[Number(caixa.dataset.indice)];
  const anterior = caixa.dataset.mes;
  const mes = anterior || whats.mesContas;
  const perguntas = perguntasDaConta(conta.nome, mes);
  if (!anterior) return marcarComConfirmacao(caixa, perguntas, () => gravarContaPaga(caixa, conta, mes));
  if (await perguntarMarca(caixa, true, perguntas)) return gravarContaPaga(caixa, conta, mes, anterior);
}

async function gravarContaPaga(caixa, conta, mes, anterior = "") {
  const pedido = ++pedidoDeContas;
  const r = await api().lembretes_marcar_paga(conta.nome, mes, anterior ? true : caixa.checked);
  if (r.erro) {
    if (!anterior) caixa.checked = !caixa.checked;
    return mostrarToast(r.erro, { erro: true });
  }
  const focada = document.activeElement === caixa;
  if (pedido === pedidoDeContas) desenharContas(r);
  else await carregarContas();
  const agora = whats.contas.findIndex((c) => c.nome === conta.nome);
  if (!anterior && whats.contas[agora]?.este_mes === "paga") {
    marcarVisto($(`#contas-corpo input[data-indice="${agora}"]`)?.closest(".sit"));
    avisarFeito(`${conta.nome}: paga.`, async () => {
      const volta = await api().lembretes_marcar_paga(conta.nome, mes, false);
      if (volta.erro) return mostrarToast(volta.erro, { erro: true });
      desenharContas(volta);
    });
  }
  if (focada) {
    const i = agora;
    $(`#contas-corpo input[data-indice="${i}"]`)?.focus({ preventScroll: true });
  }
  if (anterior) mostrarToast(`${conta.nome} marcada como paga em ${r.nome_mes_passado.toLowerCase()}.`, {
    acoes: [["Desfazer", async () => {
      const volta = await api().lembretes_marcar_paga(conta.nome, mes, false);
      if (volta.erro) return mostrarToast(volta.erro, { erro: true });
      desenharContas(volta);
    }]],
  });
}

function mostrarFormularioConta(aberto) {
  $("#form-conta").hidden = !aberto;
  $("#lb-nova-conta").hidden = aberto;
  $("#lb-nova-conta").setAttribute("aria-expanded", String(aberto));
  $("#form-conta-cancelar").hidden = !whats.contas.length;
}

function limparFormularioConta() {
  whats.contaEditando = null;
  $("#conta-nome").value = "";
  $("#conta-dia").value = "1";
  $("#form-conta-titulo").textContent = "Nova conta";
  $("#form-conta-salvar").textContent = "Adicionar conta";
  mostrarFormularioConta(false);
}

function editarConta(conta) {
  whats.contaEditando = conta;
  $("#conta-nome").value = conta.nome;
  $("#conta-dia").value = String(conta.dia);
  $("#form-conta-titulo").textContent = "Alterar conta";
  $("#form-conta-salvar").textContent = "Salvar alteração";
  mostrarFormularioConta(true);
  $("#conteudo").scrollTop = 0;
  $("#conta-nome").focus();
}

async function salvarConta(e) {
  e.preventDefault();
  const r = await api().lembretes_salvar_conta(
    { nome: $("#conta-nome").value, dia: Number($("#conta-dia").value) }, whats.contaEditando);
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  limparFormularioConta();
  desenharContas(r);
}

async function apagarConta(conta) {
  const r = await api().lembretes_apagar_conta(conta.nome);
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  desenharContas(r);
  mostrarToast(`Conta apagada: ${conta.nome}`, {
    acoes: [["Desfazer", async () => {
      const volta = await api().lembretes_salvar_conta(conta, null);
      if (!volta.erro) desenharContas(volta);
    }]],
  });
}

/* ---------- Quem recebe os lembretes (Configurações) ---------- */

async function carregarDestinatario() {
  const r = await api().lembretes_destinatario();
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  aplicarDestinatario(r);
}

function aplicarDestinatario(r) {
  whats.destinatario = r.contato;
  $("#cfg-destinatario-nomes").replaceChildren(...r.nomes.map((n) => Object.assign(document.createElement("option"), { value: n })));
  if (document.activeElement !== $("#cfg-destinatario")) $("#cfg-destinatario").value = r.contato ? r.contato.nome : "";
  const c = r.contato;
  $("#cfg-destinatario-dica").textContent = !c
    ? "Escolha da lista de contatos. Um nome novo vira contato."
    : c.telefone ? `Os lembretes vão para ${telefoneBR(c.telefone)}. Para trocar o telefone, altere o contato em Contatos.`
      : `${c.nome} está sem telefone: preencha em Contatos.`;
  desenharDicaDoDestinatario();
}

function desenharDicaDoDestinatario() {
  const c = whats.destinatario;
  $("#whats-contato-dica").textContent = c && c.telefone ? ""
    : "Falta dizer quem recebe os lembretes: escolha um contato em Configurações.";
}

async function definirDestinatario() {
  const campo = $("#cfg-destinatario");
  const nome = campo.value.trim();
  if (normalizarNome(nome) === normalizarNome(whats.destinatario ? whats.destinatario.nome : "")) return;
  const r = await api().lembretes_definir_destinatario(nome);
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  campo.blur();
  aplicarDestinatario(r);
  mostrarToast(r.contato ? `Os lembretes vão para ${r.contato.nome}.` : "Ninguém recebe os lembretes agora.");
}

/* ---------- Lembretes ---------- */

async function verLembretesDoDia(pedidoNaTela = false) {
  const forcar = pedidoNaTela === true;
  const r = await api().lembretes_do_dia(forcar);
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  if (!r.mostrar) {
    if (forcar) mostrarToast("Nenhum lembrete para hoje.");
    return;
  }
  whats.lembrete = r;
  if ($("#lembretes").open) $("#lembretes").close();

  const livres = r.livres || [];
  $("#lembretes-livres").hidden = livres.length === 0;
  $("#lembretes-livres").replaceChildren(...livres.map(itemDoLembreteAoAbrir));
  $("#lembretes-contas").hidden = r.contas.length === 0;
  $("#lembretes-contas").replaceChildren(...r.contas.map((c, i) => {
    const li = document.createElement("li");
    li.className = "lembrete-conta";
    const texto = document.createElement("span");
    texto.append(Object.assign(document.createElement("b"), { textContent: `${c.nome}: ` }), c.situacao);
    const paga = Object.assign(document.createElement("button"), { type: "button", className: "btn btn-peq" });
    paga.dataset.acao = "whats-lembrete-paga";
    paga.dataset.indice = i;
    paga.setAttribute("aria-pressed", "false");
    paga.setAttribute("aria-label", `${c.nome} já foi paga`);
    paga.innerHTML = '<svg class="ic"><use href="#i-ok"/></svg><span>Paga</span>';
    li.append(texto, paga);
    return li;
  }));
  $("#lembretes-fechamento").hidden = !r.fechamento;
  $("#lembretes-fechamento-texto").textContent = r.fechamento;
  $("#lembretes-ir-extrato").hidden = !r.fechamento;
  desenharBotaoDoLembrete();
  $("#lembretes-enviar-texto").textContent = r.destinatario ? `Enviar para ${r.destinatario}` : "Enviar";
  $("#lembretes").showModal();
}

function botaoEnviarLivre(l) {
  const b = Object.assign(document.createElement("button"), { type: "button", className: "btn btn-peq" });
  b.dataset.acao = "lb-livre-enviar";
  b.dataset.id = l.id;
  b.title = "Mandar este lembrete pelo WhatsApp";
  b.setAttribute("aria-label", `Enviar “${l.titulo}” pelo WhatsApp`);
  b.innerHTML = '<svg class="ic"><use href="#i-whats"/></svg><span>Enviar</span>';
  return b;
}

function itemDoLembreteAoAbrir(l) {
  const li = Object.assign(document.createElement("li"), { className: "lb-livre" });
  li.append(circuloDoLivre(l, "lb-pop-feito"), corpoDoLivre(l, false, l.quando),
    texto("div", botaoEnviarLivre(l), "lb-livre-botoes"));
  return li;
}

function circuloDoLivre(l, acao) {
  const circulo = texto("label", "", "lb-circulo");
  const ok = Object.assign(document.createElement("input"), { type: "checkbox" });
  ok.dataset.acao = acao;
  ok.dataset.id = l.id;
  ok.dataset.titulo = l.titulo;
  ok.setAttribute("aria-label", `“${l.titulo}”: feito`);
  circulo.append(ok, texto("span", "", "lb-visto"));
  return circulo;
}

function corpoDoLivre(l, feito, quando) {
  const corpo = texto("div", "", "lb-livre-corpo");
  corpo.append(texto("strong", l.titulo));
  if (l.observacao) corpo.append(texto("p", l.observacao, "lb-livre-obs"));
  if (feito) corpo.append(texto("small", `feito em ${dataBR(l.feito_em)}`, "dica"));
  else if (quando) corpo.append(texto("small", quando, "dica"));
  return corpo;
}

function mostrarFeito(botao) {
  if (botao.type !== "checkbox") {
    botao.setAttribute("aria-pressed", "true");
    marcarVisto(botao);
  }
  botao.closest("li")?.classList.add("lb-feito");
  if (!semAnimacao()) return new Promise((pronto) => setTimeout(pronto, 400));
}

const perguntasDoLivre = (titulo) => ({
  marcar: [`Marcar “${titulo}” como feito?`, "Marcar como feito"],
  desmarcar: [`Tirar o feito de “${titulo}”?`, "Tirar o feito"],
});

/* Feito na janela: some até a próxima vez. Clicar de novo desfaz. */
async function marcarLivreNoLembrete(botao) {
  const feito = botao.checked;
  const r = await api().lembretes_marcar_feito(botao.dataset.id, feito);
  if (r.erro) {
    botao.checked = !feito;
    return mostrarToast(r.erro, { erro: true });
  }
  botao.closest("li").classList.toggle("lb-feito", feito);
  aplicarLivres(r);
  atualizarInicioSeAberto();
}

/* Conta marcada como paga sai da mensagem e para de avisar neste mês. */
async function marcarPagaNoLembrete(botao) {
  const conta = whats.lembrete.contas[Number(botao.dataset.indice)];
  const paga = botao.getAttribute("aria-pressed") !== "true";
  if (!(await perguntarMarca(botao, paga, perguntasDaConta(conta.nome, conta.mes)))) return;
  const r = await api().lembretes_marcar_paga(conta.nome, conta.mes, paga);
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  conta.paga = paga;
  botao.setAttribute("aria-pressed", String(paga));
  botao.closest("li").classList.toggle("paga", paga);
  if (paga) marcarVisto(botao);
  if (whats.contas.length) desenharContas(r);
  const abertas = whats.lembrete.contas.filter((c) => !c.paga);
  if (abertas.length) {
    const texto = await api().lembretes_texto(abertas);
    if (!texto.erro) whats.lembrete.mensagem = texto.mensagem;
  }
  desenharBotaoDoLembrete();
}

function desenharBotaoDoLembrete() {
  $("#lembretes-enviar").hidden = !whats.lembrete.contas.some((c) => !c.paga);
}

async function enviarLembrete() {
  const r = await api().lembretes_enviar(whats.lembrete.mensagem);
  $("#lembretes").close();
  if (r.sem_contato) {
    mostrarToast(r.nome ? `${r.nome} está sem telefone. Preencha em Contatos.` : "Falta escolher quem recebe os lembretes.", {
      acoes: r.nome ? [["Abrir Contatos", () => mostrarView("contatos")]]
        : [["Abrir Configurações", () => irPara("config", "whats")]],
    });
    return;
  }
  if (r.erro) mostrarToast(r.erro, { erro: true });
}

/* ---------- Widget do Início ---------- */

async function marcarContaPagaNoInicio(botao) {
  if (!(await perguntarMarca(botao, true, perguntasDaConta(botao.dataset.nome, botao.dataset.mes)))) return;
  const r = await api().lembretes_marcar_paga(botao.dataset.nome, botao.dataset.mes, true);
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  await mostrarFeito(botao);
  mostrarToast(`${botao.dataset.nome} marcada como paga.`, {
    acoes: [["Desfazer", async () => {
      await api().lembretes_marcar_paga(botao.dataset.nome, botao.dataset.mes, false);
      carregarInicio();
    }]],
  });
  carregarInicio();
}

acoes["ini-conta-paga"] = marcarContaPagaNoInicio;
acoes["ini-livre-feito"] = async (botao) => {
  if (!(await perguntarMarca(botao, true, perguntasDoLivre(botao.dataset.titulo)))) return;
  const r = await api().lembretes_marcar_feito(botao.dataset.id, true);
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  await mostrarFeito(botao);
  mostrarToast("Lembrete marcado como feito.", {
    acoes: [["Desfazer", async () => { await api().lembretes_marcar_feito(botao.dataset.id, false); carregarInicio(); }]],
  });
  carregarInicio();
};

function contasDoWidget(c, hoje) {
  const perto = c.abertas.filter((x) => x.perto);
  if (!c.total) return [texto("p", "Nenhuma conta com lembrete.", "dica")];
  if (!perto.length) {
    return [texto("p", c.abertas.length
      ? `Nada vence até amanhã. ${plural(c.abertas.length, "conta ainda em aberto", "contas ainda em aberto")} no mês.`
      : "Todas as contas do mês estão pagas.", "ini-tudo-certo")];
  }
  const ul = Object.assign(document.createElement("ul"), { className: "ini-lista" });
  for (const conta of perto) {
    const li = Object.assign(document.createElement("li"), { className: "ini-conta" });
    const [, mes, dia] = conta.vencimento.split("-");
    const quando = conta.venceu ? `venceu ${dia}/${mes}` : conta.vencimento === hoje ? "vence hoje" : "vence amanhã";
    li.append(Object.assign(document.createElement("span"), { textContent: conta.nome }),
      texto("span", quando, conta.venceu ? "etiqueta etiqueta-erro" : "etiqueta etiqueta-aviso"));
    const b = Object.assign(document.createElement("button"), { type: "button", className: "btn btn-peq" });
    b.dataset.acao = "ini-conta-paga";
    b.dataset.nome = conta.nome;
    b.dataset.mes = conta.mes;
    b.setAttribute("aria-label", `${conta.nome} já foi paga`);
    b.innerHTML = '<svg class="ic"><use href="#i-ok"/></svg><span>Paga</span>';
    li.append(b);
    ul.append(li);
  }
  return [ul];
}

registrarWidget("lembretes", {
  icone: "i-whats",
  desenhar(corpo, c) {
    const perto = c.abertas.some((x) => x.perto); // com conta para pagar já, o botão Paga fica à mão
    if (perto || !inicio.painel.cartoes.find((x) => x.id === "hoje")?.visivel) {
      corpo.append(texto("p", "Contas", "ini-subtitulo"), ...contasDoWidget(c, inicio.painel.data));
    }
    const n = c.notas_enviar;
    let notas;
    if (n.sem_pasta) notas = "Escolha a pasta das notas para ver o que falta enviar.";
    else if (n.erro) notas = n.erro;
    else if (n.sem_acesso && !n.qtd) notas = `Não consegui abrir “${n.sem_acesso}” para conferir.`;
    else notas = n.qtd ? `${plural(n.qtd, "nota esperando", "notas esperando")} para ser enviada${n.qtd === 1 ? "" : "s"}.` : "Todas as notas foram enviadas.";
    corpo.append(texto("p", "Notas a enviar", "ini-subtitulo"), texto("p", notas, n.qtd || n.sem_acesso ? "ini-alerta" : "ini-tudo-certo"));
    if (c.livres.length) {
      corpo.append(texto("p", "Lembretes", "ini-subtitulo"));
      const ul = Object.assign(document.createElement("ul"), { className: "ini-lista" });
      for (const l of c.livres.slice(0, 5)) {
        const li = Object.assign(document.createElement("li"), { className: "ini-conta" });
        const t = Object.assign(document.createElement("span"), { textContent: l.titulo, title: l.observacao });
        if (l.quando) t.append(" ", texto("small", `(${l.quando})`, "dica"));
        const b = Object.assign(document.createElement("button"), { type: "button", className: "btn btn-peq btn-feito" });
        b.dataset.acao = "ini-livre-feito";
        b.dataset.id = l.id;
        b.dataset.titulo = l.titulo;
        b.setAttribute("aria-label", `${l.titulo}: feito`);
        b.innerHTML = '<svg class="ic"><use href="#i-ok"/></svg><span>Feito</span>';
        li.append(t, b);
        ul.append(li);
      }
      corpo.append(ul);
      if (c.livres.length > 5) corpo.append(texto("p", `e mais ${c.livres.length - 5}`, "dica"));
    }
    corpo.append(rodape(botaoIr("Ver contas", "lembretes", "contas"), botaoIr("Enviar notas", "lembretes", "enviar"),
      botaoIr("Lembretes", "lembretes", "livres")));
  },
});

/* ---------- Contas: enviar lembrete a qualquer momento ---------- */

/* `nome`: uma conta só; null: todas as que estão em aberto. */
async function abrirEnvioDeContas(nome) {
  const r = await prepararJanela(api().lembretes_preparar_contas(nome));
  if (!r) return;
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  if (!r.contas.length) return mostrarToast("Nenhuma conta em aberto para lembrar.");
  abrirEnvioDeLembrete(r, r.destinatario ? `Lembrete para ${r.destinatario}` : "Lembrete de pagamento",
    r.contas.map((c) => {
      const li = document.createElement("li");
      li.append(Object.assign(document.createElement("b"), { textContent: `${c.nome}: ` }), c.situacao);
      return li;
    }), "", "lembrete_contas");
}

/* Um lembrete livre pelo WhatsApp: a mesma janela das contas, com a mensagem do lembrete. */
async function abrirEnvioDeLivre(id) {
  const r = await prepararJanela(api().lembretes_preparar_livre(id));
  if (!r) return;
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  abrirEnvioDeLembrete(r, r.destinatario ? `Lembrete para ${r.destinatario}` : "Enviar lembrete",
    [texto("li", r.titulo)], r.contato_id, "lembrete_livre");
}

/* Contas e lembretes vão para quem recebe os lembretes (ou quem o lembrete escolheu): o
 * telefone é o do contato, então a janela mostra só a mensagem. `para` "" = quem recebe os lembretes. */
function abrirEnvioDeLembrete(r, titulo, itens, para, tipo) {
  const semContato = !r.destinatario || !r.telefone;
  abrirJanelaMensagem({
    titulo,
    itens,
    destinos: [{ contato_id: para || "", nome: r.destinatario || "", papel: "", telefone: r.telefone || "" }],
    semTelefone: true,
    texto: () => r.mensagem,
    falta: () => (semContato
      ? {
        texto: !r.destinatario ? "Falta escolher quem recebe os lembretes." : `${r.destinatario} está sem telefone.`,
        botao: !r.destinatario ? "Abrir Configurações" : "Abrir Contatos",
        acao: () => {
          if ($("#lembretes").open) $("#lembretes").close();
          if (r.destinatario) mostrarView("contatos");
          else irPara("config", "whats");
        },
      }
      : null),
    enviar: async ({ texto: mensagem }) => {
      const resposta = await api().lembretes_enviar(mensagem, para || "");
      return resposta.sem_contato ? { erro: "Falta o telefone de quem recebe os lembretes." } : resposta;
    },
    registro: () => ({ tipo, paciente_id: "", contato_id: r.contato_id, papel: "" }),
  });
}

/* ---------- Lembretes livres ---------- */

let pedidoDeLivres = 0;
async function carregarLivres() {
  const pedido = ++pedidoDeLivres;
  const r = await api().lembretes_livres();
  if (pedido === pedidoDeLivres) aplicarLivres(r);
}

function aplicarLivres(r) {
  pedidoDeLivres++;
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  whats.livres = { em_aberto: r.em_aberto, programados: r.programados || [], feitos: r.feitos,
    padrao: r.padrao || "", nomes: r.nomes || [] };
  $("#livre-para-nomes").replaceChildren(...whats.livres.nomes.map((n) => new Option(n, n)));
  mostrarDicaDoDestinatario();
  desenharSeMudou("lb-livres", r, desenharLivres);
}

/* O que o campo vazio quer dizer, conforme o lembrete que está sendo alterado (ou um novo). */
function mostrarDicaDoDestinatario() {
  $("#livre-para").placeholder = whats.livreEditando && whats.livreEditando.destinatario_apagado
    ? "Escreva quem recebe (o de antes foi apagado)"
    : whats.livres.padrao ? `${whats.livres.padrao} (quem recebe os lembretes)` : "Escolha um contato";
}

/* "toda segunda · próximo: 24/11 · para Fulana" */
function quandoDoLivre(l, programado) {
  const partes = [];
  if (l.quando) partes.push(l.quando.replace(/^todo dia (\d+) do mês/, "todo mês, dia $1"));
  if (programado && l.proxima && l.repetir !== "data") partes.push(`próximo: ${dataBR(l.proxima).slice(0, 5)}`);
  if (l.destinatario_nome) partes.push(`para ${l.destinatario_nome}`);
  else if (l.destinatario_apagado) partes.push("para um contato apagado: altere para escolher");
  return partes.join(" · ");
}

function itemDeLivre(l, feito, programado = false) {
  const li = Object.assign(document.createElement("li"), { className: `lb-livre${feito ? " lb-feito" : ""}` });
  const corpo = corpoDoLivre(l, feito, quandoDoLivre(l, programado));
  const botoes = Object.assign(document.createElement("div"), { className: "lb-livre-botoes" });
  if (feito) {
    const volta = Object.assign(document.createElement("button"), { type: "button", className: "btn btn-peq" });
    volta.dataset.acao = "lb-livre-desfazer";
    volta.dataset.titulo = l.titulo;
    volta.dataset.id = l.id;
    volta.innerHTML = '<svg class="ic"><use href="#i-atualizar"/></svg><span>Desfazer</span>';
    volta.setAttribute("aria-label", `Voltar “${l.titulo}” para em aberto`);
    botoes.append(volta);
  } else {
    if (!programado) li.append(circuloDoLivre(l, "lb-livre-feito"));
    botoes.append(botaoEnviarLivre(l),
      botaoIcone("lb-livre-editar", "i-lapis", `Alterar “${l.titulo}”`, { id: l.id }));
  }
  botoes.append(botaoIcone("lb-livre-apagar", "i-lixeira", `Apagar “${l.titulo}”`, { id: l.id }));
  li.append(corpo, botoes);
  return li;
}

function desenharLivres() {
  const { em_aberto: abertos, programados, feitos } = whats.livres;
  $("#lb-qtd-livres").textContent = abertos.length ? `(${abertos.length})` : "";
  $("#lb-livres").replaceChildren(...abertos.map((l) => itemDeLivre(l, false)));
  $("#lb-livres").hidden = abertos.length === 0;
  $("#lb-livres-vazio").hidden = abertos.length > 0;
  $("#lb-programados").hidden = programados.length === 0;
  $("#lb-programados-lista").replaceChildren(...programados.map((l) => itemDeLivre(l, false, true)));
  $("#lb-feitos").hidden = feitos.length === 0;
  $("#lb-feitos-titulo").textContent = `Feitos (${feitos.length})`;
  $("#lb-feitos-lista").replaceChildren(...feitos.map((l) => itemDeLivre(l, true)));
}

const livrePorId = (id) => [...whats.livres.em_aberto, ...whats.livres.programados, ...whats.livres.feitos]
  .find((l) => l.id === id);

function escolherRepeticao(repetir) {
  whats.repetir = repetir;
  $$("#lb-repetir .escolha").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.repetir === repetir)));
  $("#livre-dia-semana-campo").hidden = repetir !== "semana";
  $("#livre-dia-mes-campo").hidden = repetir !== "mes";
  $("#livre-data-campo").hidden = repetir !== "data";
  $("#livre-termina-campo").hidden = !PODEM_TERMINAR.includes(repetir);
  if (repetir === "data" && !$("#livre-data").value) $("#livre-data").value = hojeISO();
  escolherTermina(whats.termina);
}

const PODEM_TERMINAR = ["dia", "semana", "mes"];

function escolherTermina(termina) {
  whats.termina = !!termina;
  $$("#lb-termina .escolha").forEach((b) => b.setAttribute("aria-pressed", String((b.dataset.termina === "sim") === whats.termina)));
  const repete = PODEM_TERMINAR.includes(whats.repetir);
  const dica = whats.repetir === "nao" ? ""
    : repete && whats.termina ? "Aparece toda vez que o OMAC abre, até você marcar como feito. Aí termina: vai para os feitos e não volta mais."
      : "Aparece toda vez que o OMAC abre, até você marcar como feito. Depois, só na próxima vez.";
  $("#livre-repetir-dica").textContent = dica;
  $("#livre-repetir-dica").hidden = !dica;
}

function detalhesDoLivre(abrir) {
  const painel = $("#lb-detalhes");
  if (abrir === (!painel.hidden && !painel.inert)) return;
  painel.inert = !abrir;
  painel.getAnimations().forEach((a) => a.cancel());
  if (semAnimacao()) {
    painel.hidden = !abrir;
    return;
  }
  painel.hidden = false;
  const movimento = painel.animate([{ clipPath: "inset(0 0 100%)" }, { clipPath: "inset(-.4rem)" }],
    { duration: 150, direction: abrir ? "normal" : "reverse", easing: "ease-out" });
  movimento.onfinish = () => { if (painel.inert) painel.hidden = true; };
}

function limparFormularioLivre() {
  detalhesDoLivre(false);
  whats.livreEditando = null;
  $("#livre-titulo").value = "";
  $("#livre-obs").value = "";
  $("#livre-dia-semana").value = String((new Date().getDay() + 6) % 7);
  $("#livre-dia-mes").value = String(new Date().getDate());
  $("#livre-data").value = "";
  $("#livre-para").value = "";
  mostrarDicaDoDestinatario();
  whats.termina = false;
  escolherRepeticao("nao");
  $("#form-livre-titulo").textContent = "Novo lembrete";
  $("#form-livre-salvar").textContent = "Adicionar lembrete";
  $("#form-livre-cancelar").hidden = true;
}

function editarLivre(id) {
  const l = livrePorId(id);
  whats.livreEditando = l;
  $("#livre-titulo").value = l.titulo;
  $("#livre-obs").value = l.observacao;
  $("#livre-dia-semana").value = String(l.dia_semana ?? 0);
  $("#livre-dia-mes").value = String(l.dia_mes ?? 1);
  $("#livre-data").value = l.data || "";
  $("#livre-para").value = l.destinatario_nome || "";
  whats.livreParaInicial = $("#livre-para").value;
  mostrarDicaDoDestinatario();
  // 1.21.0: quem recebia foi apagado.
  if (l.destinatario_apagado) {
    mostrarToast("Quem recebia este lembrete foi apagado dos Contatos. Escreva quem recebe (para quem recebe "
      + "os lembretes de contas, escreva o nome dele): sem isso, ele fica sem destino.", { erro: true });
  }
  whats.termina = !!l.termina_ao_fazer;
  escolherRepeticao(l.repetir || "nao");
  $("#form-livre-titulo").textContent = "Alterar lembrete";
  $("#form-livre-salvar").textContent = "Salvar alteração";
  $("#form-livre-cancelar").hidden = false;
  $("#conteudo").scrollTop = 0;
  detalhesDoLivre(true);
  $("#livre-titulo").focus();
}

async function salvarLivre(e) {
  e.preventDefault();
  const r = await api().lembretes_salvar_livre({
    titulo: $("#livre-titulo").value,
    observacao: $("#livre-obs").value,
    repetir: whats.repetir,
    dia_semana: Number($("#livre-dia-semana").value),
    dia_mes: Number($("#livre-dia-mes").value),
    data: $("#livre-data").value,
    termina_ao_fazer: PODEM_TERMINAR.includes(whats.repetir) && whats.termina,
    // Alterando e sem mexer no campo: não manda (fica quem estava, ou sem destino se foi apagado;
    // nunca vira quem recebe os das contas sem querer).
    ...(whats.livreEditando && $("#livre-para").value.trim() === (whats.livreParaInicial || "").trim()
      ? {} : { destinatario: $("#livre-para").value }),
  }, whats.livreEditando ? whats.livreEditando.id : null);
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  limparFormularioLivre();
  aplicarLivres(r);
  atualizarInicioSeAberto();
}

async function marcarLivre(id, feito, botao = null) {
  const pedido = ++pedidoDeLivres;
  if (botao) botao.disabled = true;
  const espera = botao && mostrarFeito(botao);
  const r = await api().lembretes_marcar_feito(id, feito);
  if (r.erro) {
    if (botao) {
      botao.disabled = botao.checked = false;
      botao.closest("li").classList.remove("lb-feito");
    }
    return mostrarToast(r.erro, { erro: true });
  }
  if (espera) await espera;
  if (pedido === pedidoDeLivres) aplicarLivres(r);
  else await carregarLivres();
  if (feito) {
    mostrarToast("Lembrete feito.", {
      acoes: [["Desfazer", () => marcarLivre(id, false)]],
    });
  }
}

async function apagarLivre(id) {
  const r = await api().lembretes_apagar_livre(id);
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  aplicarLivres(r);
  if (whats.livreEditando && whats.livreEditando.id === id) limparFormularioLivre();
  mostrarToast(`Lembrete apagado: ${r.apagado.titulo}`, {
    acoes: [["Desfazer", async () => aplicarLivres(await api().lembretes_restaurar_livre(r.apagado, r.posicao))]],
  });
}


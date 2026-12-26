/* OMAC — Atendimentos: a ficha do mês (pagamento e nota de cada atendimento).
 *
 * O paciente é um contato: o campo completa com a lista de contatos, e um nome que
 * não existe vira contato novo ao salvar.
 *
 * O mês daqui é o do dia a dia (o atual), e não o do relatório dos outros módulos,
 * que no começo do mês costuma ser o anterior. Por isso ele tem os próprios seletores.
 *
 * Listas (1.14.0): abas que separam a ficha (ex.: Brasília e São Paulo). Totais, meses e a
 * planilha são da lista aberta; o Python liga as notas olhando todas.
 *
 * Virada do mês (1.16.0): o pendente (não pago, ou pago sem a nota) passa para a lista do mês
 * atual com a data em vermelho; resolvido, volta para o mês dele (ou fica no do pagamento).
 * Quem decide é o Python (atendimentos/ficha.py); aqui só mostra.
 *
 * Dia do pagamento (1.17.0): marcar como pago pede o dia (o do atendimento ou outro), que decide o
 * mês da lista e vira a competência na janela Emitir. Os pagos de antes ficam "sem data" até
 * alguém escolher (ou usar a data da nota).
 */
"use strict";

const ficha = {
  ano: 0,
  mes: 0,
  lista: "", // id da lista aberta ("" = a Lista 1 de antes das listas)
  listas: [], // [{id, nome, qtd (no mês), total (em todos os meses)}]
  listaEditando: null, // a lista da janela de renomear (null = nova lista)
  filtro: "todos",
  atendimentos: [],
  nomes: [],
  orto: {}, // nome → valor da manutenção em centavos (ou null)
  editando: null,
  forma: "",
  nota: "", // "" (falta), "ok", "nao_precisa"
  notaSugerida: false, // "não precisa" veio sozinho da forma de pagamento (troca junto com ela)
  semNotaPorPadrao: [],
};

const PARCELAS_MAX = 12;

modulos.atendimentos = {
  // Chegou nota nova desde a última leitura? A conferência já redesenha a ficha.
  async aoMostrar() { if (!(await conferirNotas())) carregarFicha(); },
  carregar: carregarFicha,
  ligar() {
    const hoje = new Date();
    ficha.ano = hoje.getFullYear();
    ficha.mes = hoje.getMonth() + 1;
    $("#form-atendimento").addEventListener("submit", salvarAtendimento);
    ligarJanelaAoLado();
    $("#form-tratamento").addEventListener("submit", adicionarTratamento);
    $("#form-pg-lista").addEventListener("submit", salvarLista);
    $("#form-pg-pagar").addEventListener("submit", confirmarPagamento);
    $("#pg-pago").addEventListener("change", mostrarDiaDoPagamento);
    // 1.18.0: pediu avaliação (ou desfez): o ícone da linha muda para "pedida em".
    document.addEventListener("omac-historico-mudou", () => { if (estado.view === "atendimentos") carregarFicha(); });
    $("#pg-data").addEventListener("change", () => ficha.diaPagamento?.atualizar($("#pg-data").value));
    // Abas das listas com as setas, como em qualquer lista de abas.
    $("#pg-listas-abas").addEventListener("keydown", (e) => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      const vizinha = e.key === "ArrowRight" ? e.target.nextElementSibling : e.target.previousElementSibling;
      if (!vizinha) return;
      e.preventDefault();
      vizinha.focus();
      abrirLista(vizinha.dataset.id);
    });
    ficha.pesquisa = criarPesquisa("#pg-busca", {
      campos: [
        { rotulo: "nome", valor: (a) => a.nome },
        { rotulo: "data", valor: (a) => dataBR(a.data) },
        { rotulo: "tratamento", valor: (a) => a.tratamento },
        { rotulo: "pagamento", valor: (a) => a.forma_texto },
        { rotulo: "valor", valor: (a) => a.valor_centavos, tipo: "dinheiro" },
      ],
      placeholder: "Nome, data, valor…", // os cinco não cabem ao lado dos filtros
      aoMudar: desenharFicha,
    });
    $("#pg-nome").addEventListener("change", sugerirDaOrtodontia);
    $("#pg-nome").addEventListener("input", avisarContatoNovo);
    $("#pg-sel-mes").addEventListener("change", (e) => irParaMesDaFicha(ficha.ano, Number(e.target.value)));
    $("#pg-sel-ano").addEventListener("change", (e) => irParaMesDaFicha(Number(e.target.value), ficha.mes));
    $("#pg-parcelas").replaceChildren(...Array.from({ length: PARCELAS_MAX }, (_, i) =>
      new Option(i === 0 ? "À vista (1x)" : `${i + 1}x`, String(i + 1))));
  },
  aoIniciar: desenharTratamentos,
};

const atendimentoDa = (alvo) => ficha.atendimentos.find((a) => a.id === alvo.dataset.id);

Object.assign(acoes, {
  "pg-novo": () => trocarAtendimento(null),
  "pg-editar": (alvo) => trocarAtendimento(atendimentoDa(alvo)),
  "pg-emitir": (alvo) => { const a = atendimentoDa(alvo); if (a) abrirEmissao(a.contato_id, a); },
  "pg-cobrar": (alvo) => abrirCobranca(alvo.dataset.id),
  "pg-avaliar": (alvo) => abrirAvaliacao(alvo.dataset.id),
  "pg-fechar": () => $("#pg-atendimento").close(),
  "pg-forma": (alvo) => escolherForma(ficha.forma === alvo.dataset.forma ? "" : alvo.dataset.forma, true),
  "pg-nota": (alvo) => { ficha.notaSugerida = false; escolherNota(alvo.dataset.nota); },
  "pg-pago": marcarPagoNaLista,
  "pg-filtro": (alvo) => { ficha.filtro = alvo.dataset.filtro; desenharFicha(); },
  "pg-limpar-pesquisa": () => { ficha.pesquisa.limpar(); $("#pg-busca").focus(); },
  "pg-excluir": excluirAtendimento,
  "pg-exportar": exportarFicha,
  "pg-tirar-tratamento": (alvo) => tirarTratamento(alvo.dataset.nome),
  "pg-lista": (alvo) => abrirLista(alvo.dataset.id),
  "pg-dia": (alvo) => { const a = atendimentoDa(alvo); if (a) abrirPagamento(a, false, alvo); },
  "pg-usar-nota": usarDataDaNota,
  "pg-usar-datas-das-notas": usarDatasDasNotas,
  "pg-pagar-cancelar": () => { $("#pg-pagar").close(); ficha.pagando?.foco?.focus(); },
  "pg-ir-mes": (alvo) => irParaMesDaFicha(Number(alvo.dataset.ano), Number(alvo.dataset.mes)),
  "pg-lista-nova": () => abrirJanelaDaLista(null),
  "pg-lista-editar": () => abrirJanelaDaLista(ficha.listas.find((l) => l.id === ficha.lista)),
  "pg-lista-apagar": apagarLista,
  "pg-lista-fechar": () => $("#pg-lista-janela").close(),
});

/* ---------- Lista ---------- */

async function carregarFicha() {
  const pedido = ficha.pedido = (ficha.pedido || 0) + 1;
  const r = await api().atendimentos_listar(ficha.ano, ficha.mes, ficha.lista);
  if (pedido === ficha.pedido) aplicarFicha(r); // a roda já foi para outro mês: a resposta velha não vale
}

function irParaMesDaFicha(ano, mes) {
  ficha.ano = ano;
  ficha.mes = mes;
  carregarFicha();
}

function aplicarFicha(r) {
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  const mes = r.ano * 12 + r.mes;
  const sentido = mes - (ficha.naTela || mes);
  ficha.naTela = mes;
  Object.assign(ficha, { ano: r.ano, mes: r.mes, lista: r.lista_id, listas: r.listas, atendimentos: r.atendimentos,
    nomes: r.nomes, orto: r.orto, semNotaPorPadrao: r.sem_nota_por_padrao });
  ficha.totais = r.totais;
  ficha.meses = r.meses;
  ficha.notasLidas = r.notas_lidas;
  ficha.notasSemLer = !!r.notas_sem_ler;
  ficha.notaPresa = r.nota_presa || "";
  ficha.foramPara = r.foram_para || [];
  ficha.semData = r.sem_data || { qtd: 0, com_nota: 0 };
  desenharSeMudou("ficha", r, desenharFicha);
  acompanharRoda(sentido, $("#pg-caixa"), $("#pg-vazio"));
  document.dispatchEvent(new Event("omac-mes"));
  if (r.saiu) avisarQueSaiu(r.saiu);
}

const nomeDoMesDaFicha = (ano, mes) => `${MESES[mes - 1].toLowerCase()}${ano !== ficha.ano ? ` de ${ano}` : ""}`;

/* O atendimento mexido foi para a lista de outro mês (pagou, nota emitida, tirou o pago...). */
function avisarQueSaiu(saiu) {
  const antes = saiu.ano < ficha.ano || (saiu.ano === ficha.ano && saiu.mes < ficha.mes);
  mostrarToast(`${saiu.nome} ${antes ? "voltou para" : "passou para"} a lista de ${nomeDoMesDaFicha(saiu.ano, saiu.mes)}.`, {
    acoes: [["Ver", () => irParaMesDaFicha(saiu.ano, saiu.mes)]],
  });
}

/* A faixa do mês de onde saíram atendimentos (ainda pendentes, ou pagos num mês depois). */
function desenharForam() {
  const foram = ficha.foramPara;
  $("#pg-foram").hidden = foram.length === 0;
  if (!foram.length) return;
  const total = foram.reduce((soma, f) => soma + f.qtd, 0);
  const onde = foram.map((f) => nomeDoMesDaFicha(f.ano, f.mes));
  const ondeTexto = onde.length > 1 ? `${onde.slice(0, -1).join(", ")} e ${onde[onde.length - 1]}` : onde[0];
  $("#pg-foram-texto").textContent = total === 1
    ? `1 atendimento de ${MESES[ficha.mes - 1].toLowerCase()} está na lista de ${ondeTexto} (ainda pendente, ou pago depois).`
    : `${total} atendimentos de ${MESES[ficha.mes - 1].toLowerCase()} estão na lista de ${ondeTexto} (ainda pendentes, ou pagos depois).`;
  const ultimo = foram[foram.length - 1]; // o mais novo: quase sempre o mês atual
  const ir = $("#pg-foram-ir");
  ir.dataset.ano = String(ultimo.ano);
  ir.dataset.mes = String(ultimo.mes);
  ir.textContent = `Ver em ${nomeDoMesDaFicha(ultimo.ano, ultimo.mes)}`;
}

const MOTIVO_DE_OUTRO_MES = {
  nao_pago: "ainda não pago",
  sem_nota: "falta a nota",
  pago_depois: "pago depois",
};

/* A data do atendimento; a de um mês antes vem em vermelho, com o ano e o motivo. */
function celulaDaData(a) {
  if (!a.de_outro_mes) return celula(dataBR(a.data).slice(0, 5), "c-data");
  const [ano, mes] = a.data.split("-").map(Number);
  const td = celula(`${dataBR(a.data).slice(0, 6)}${String(ano).slice(2)}`, "c-data pg-data-outro-mes");
  const motivo = a.de_outro_mes === "pago_depois"
    ? `pago em ${MESES[ficha.mes - 1].toLowerCase()}` : MOTIVO_DE_OUTRO_MES[a.de_outro_mes];
  td.title = `Atendimento de ${MESES[mes - 1].toLowerCase()} de ${ano}: ${motivo}`;
  td.prepend(Object.assign(document.createElement("span"), { className: "so-leitor", textContent: `${td.title}. ` }));
  return td;
}

function seletoresDaFicha() {
  const qtd = new Map(ficha.meses.map(([a, m, n]) => [`${a}-${m}`, n]));
  const anos = new Set([...ficha.meses.map(([a]) => a), ficha.ano, new Date().getFullYear()]);
  $("#pg-sel-ano").replaceChildren(...[...anos].sort().map((a) => new Option(String(a), String(a))));
  $("#pg-sel-ano").value = String(ficha.ano);
  $("#pg-sel-mes").replaceChildren(...MESES.map((nome, i) => {
    const n = qtd.get(`${ficha.ano}-${i + 1}`);
    return new Option(n ? `${nome} (${n})` : nome, String(i + 1));
  }));
  $("#pg-sel-mes").value = String(ficha.mes);
}

function passaNoFiltro(a) {
  if (ficha.filtro === "aguardando" && a.situacao !== "aguardando") return false;
  if (ficha.filtro === "nao_pago" && a.situacao !== "nao_pago") return false;
  if (ficha.filtro === "sem_nota" && a.nota_situacao !== "falta") return false;
  return ficha.pesquisa.passa(a);
}

/* A barra de valores. Cada parte leva a fração dela (soma 1) em vez dos centavos: assim, sem valor nenhum, as
 * cores encolhem até sumir e sobra o fundo neutro. Com centavos, a barra ficaria cheia até o último instante. */
function desenharBarraDaFicha(barra, valores) {
  const total = valores.reduce((soma, v) => soma + v, 0);
  barra.classList.toggle("vazia", !total);
  valores.forEach((v, i) => {
    barra.children[i].classList.toggle("tem", v > 0);
    barra.children[i].style.flexGrow = total ? v / total : 0;
  });
}

function desenharFicha() {
  const t = ficha.totais;
  const vazio = ficha.atendimentos.length === 0;
  seletoresDaFicha();
  $("#pg-mes-nome").textContent = `${MESES[ficha.mes - 1]} de ${ficha.ano}`;
  $("#pg-recebido").replaceChildren(dinheiroCurto(t.recebido_centavos));
  $("#pg-a-receber").replaceChildren(dinheiroCurto(t.a_receber_centavos));
  $("#pg-nao-pago").replaceChildren(dinheiroCurto(t.nao_pago_centavos));
  $("#pg-sem-nota").textContent = String(t.sem_nota);
  $("#pg-nao-pago").classList.toggle("zerado", !t.nao_pago_centavos);
  desenharBarraDaFicha($("#pg-prop"), [t.recebido_centavos, t.a_receber_centavos, t.nao_pago_centavos]);
  $("#pg-filtros-linha").hidden = vazio;
  $("#pg-caixa").hidden = vazio;
  $("#pg-vazio").hidden = !vazio;
  if (ficha.listas.length > 1) $("#pg-vazio-titulo").textContent = `Nenhum atendimento de ${nomeDaLista(ficha.lista)} neste mês`;
  else $("#pg-vazio-titulo").textContent = "Nenhum atendimento neste mês";
  $("#pg-exportar").disabled = vazio;
  // Pasta escolhida, mas que não deu para ler inteira: avisa até com a lista vazia (os pendentes de
  // antes podem ter voltado para o mês deles até dar para conferir).
  $("#pg-sem-pasta").hidden = ficha.notasLidas || (vazio && !ficha.notasSemLer);
  $("#pg-sem-pasta-texto").textContent = ficha.notaPresa
    ? `Não consegui abrir “${ficha.notaPresa}” na pasta das notas, então não dá para saber quais notas faltam. Feche o PDF se ele estiver aberto.`
    : ficha.notasSemLer ? "Não consegui ler a pasta das notas, então não dá para saber quais notas faltam. Ela foi movida ou renomeada?"
    : "Escolha a pasta das notas para o OMAC marcar sozinho as notas já emitidas.";
  $("#pg-sem-pasta .btn").hidden = !!ficha.notaPresa;
  desenharForam();
  desenharSemData();
  $$("#pg-filtros .escolha").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.filtro === ficha.filtro)));

  desenharListas();

  const visiveis = ficha.atendimentos.filter(passaNoFiltro);
  if (visiveis.length === 0) {
    const tr = document.createElement("tr");
    const td = celula(ficha.pesquisa.ativa() ? `Nenhum atendimento com “${ficha.pesquisa.texto.trim()}”` : "Nenhum atendimento neste filtro.", "ag-nada");
    td.colSpan = 8;
    if (ficha.pesquisa.ativa()) td.append(" ", botaoLimparPesquisa("pg-limpar-pesquisa"));
    tr.append(td);
    $("#pg-corpo").replaceChildren(tr);
    return;
  }
  $("#pg-corpo").replaceChildren(...visiveis.map(linhaDoAtendimento));
  marcarLinhaAberta();
}

function linhaDoAtendimento(a) {
  const tr = document.createElement("tr");
  tr.dataset.id = a.id;

  const tdPago = document.createElement("td");
  tdPago.className = "c-confere";
  const caixa = Object.assign(document.createElement("input"), { type: "checkbox", className: "sit-caixa", checked: a.situacao === "pago" });
  caixa.dataset.acao = "pg-pago";
  caixa.dataset.id = a.id;
  caixa.setAttribute("aria-label", `${a.nome} já pagou`);
  // A etiqueta inteira é a caixa de marcar: ela fica por baixo, para o teclado e o leitor de tela.
  const sit = Object.assign(document.createElement("label"), { className: `sit sit-${a.situacao}` });
  if (a.situacao === "pago") sit.innerHTML = '<svg class="ic"><use href="#i-ok"/></svg>';
  sit.prepend(caixa);
  sit.append({ pago: "Pago", nao_pago: "Não pago" }[a.situacao] || "Aguardando");
  tdPago.append(sit);
  if (a.pago_sem_data) {
    // Pago antes da 1.17.0: falta o dia do pagamento (clicar abre a escolha).
    const b = Object.assign(document.createElement("button"), { type: "button", className: "etiqueta etiqueta-aviso pg-sem-data", textContent: "sem data" });
    b.dataset.acao = "pg-dia";
    b.dataset.id = a.id;
    b.title = "Falta a data do pagamento: clique para escolher";
    b.setAttribute("aria-label", `Escolher a data do pagamento de ${a.nome}`);
    tdPago.append(b);
  }

  const tdNota = document.createElement("td");
  tdNota.className = "pg-c-nota";
  if (a.nota_situacao === "ok") {
    tdNota.innerHTML = '<svg class="ic pg-ok"><use href="#i-ok"/></svg>';
    tdNota.append(" ok");
    tdNota.title = a.nota_numero && a.nota === "" ? `Nota nº ${a.nota_numero}, achada na pasta` : "Marcada à mão como emitida";
  } else if (a.nota_situacao === "nao_precisa") {
    tdNota.textContent = "não precisa";
    tdNota.classList.add("pg-nao-precisa");
  } else if (a.nota_situacao === "conferir") {
    // Sem o botão Emitir: a nota pode já existir, e sairia em duplicidade (1.21.0).
    tdNota.textContent = "a conferir";
    tdNota.title = "Não consegui ler todas as notas da pasta: a nota pode já existir";
    tdNota.classList.add("ag-sem-dado");
  } else if (a.situacao === "pago" && a.contato_id && a.nome !== "(contato apagado)") {
    // Falta a nota e já foi pago: o botão abre a janela com o nome e o CPF para copiar.
    // Antes de pagar não aparece, para não emitir a nota de quem ainda não pagou.
    const emitir = Object.assign(document.createElement("button"), { type: "button", className: "btn btn-peq pg-emitir", textContent: "Emitir" });
    emitir.dataset.acao = "pg-emitir";
    emitir.dataset.id = a.id;
    emitir.title = "Falta emitir: ver o nome e o CPF para a nota";
    emitir.setAttribute("aria-label", `Emitir a nota de ${a.nome}`);
    tdNota.append(emitir);
  } else {
    tdNota.textContent = "—";
    tdNota.title = a.situacao === "pago" ? "Falta emitir" : "Falta emitir: marque como pago para aparecer o botão Emitir";
    tdNota.classList.add("ag-sem-dado");
  }

  if (a.nota_outra_data) {
    // A nota saiu com outro dia: ela pode corrigir o dia do pagamento (só com o clique).
    const usar = Object.assign(document.createElement("button"), { type: "button", className: "etiqueta etiqueta-aviso pg-outra-data" });
    usar.dataset.acao = "pg-usar-nota";
    usar.dataset.id = a.id;
    usar.dataset.dia = a.nota_outra_data;
    usar.textContent = `usar ${dataBR(a.nota_outra_data).slice(0, 5)}`;
    usar.title = `A nota nº ${a.nota_numero} saiu com competência ${dataBR(a.nota_outra_data)}; o pagamento está ${dataBR(a.pago_em)}. Clique para usar ${dataBR(a.nota_outra_data)}.`;
    tdNota.append(document.createElement("br"), usar);
  }

  const tdAcao = document.createElement("td");
  tdAcao.className = "c-acao";
  // Ainda não pagou: o WhatsApp para cobrar. Já pagou (1.18.0): o mesmo lugar pede a avaliação no
  // Google; quem já recebeu o pedido fica com o ícone cinza ("pedida em"), ainda clicável.
  if (a.contato_id && a.nome !== "(contato apagado)") {
    if (a.situacao !== "pago") {
      tdAcao.append(botaoIcone("pg-cobrar", "i-whats", `Cobrar ${a.nome} pelo WhatsApp`, { id: a.id }));
    } else {
      const pedida = a.avaliacao_em ? `Avaliação pedida em ${dataBR(a.avaliacao_em)}. Pedir de novo` : "Pedir avaliação no Google";
      const b = botaoIcone("pg-avaliar", "i-whats", `${pedida} (${a.nome})`, { id: a.id });
      b.classList.add("pg-avaliar");
      if (a.avaliacao_em) b.classList.add("pg-avaliacao-pedida");
      tdAcao.append(b);
    }
  }
  tdAcao.append(botaoIcone("pg-editar", "i-lapis", `Alterar o atendimento de ${a.nome}`, { id: a.id }));

  tr.append(
    tdPago,
    celula(nomeComFicha(a.nome, a.contato_id)),
    a.tratamento ? celula(texto("span", a.tratamento, "corta"), "pg-c-tratamento") : celula("—", "pg-c-tratamento ag-sem-dado"),
    celulaDaData(a),
    a.valor_centavos == null ? celula("Sem valor", "c-valor ag-sem-dado") : celula(dinheiroCurto(a.valor_centavos), "c-valor"),
    a.forma_texto ? celula(a.forma_texto, "pg-c-forma") : celula("—", "pg-c-forma ag-sem-dado"),
    tdNota,
    tdAcao,
  );
  return tr;
}

/* A caixa Pago da lista pergunta antes: marcar pede o dia do pagamento; desmarcar só confirma.
 * O formulário não pergunta, porque já tem Salvar (e a escolha do dia). */
function marcarPagoNaLista(caixa) {
  const a = atendimentoDa(caixa);
  if (!a) return;
  if (caixa.checked) {
    caixa.checked = false; // só marca depois de confirmar
    return abrirPagamento(a, true, caixa);
  }
  return marcarComConfirmacao(caixa, {
    desmarcar: [`Tirar o pago do atendimento de ${descricaoDoAtendimento(a)}?`, "Tirar o pago"],
  }, async (pago) => {
    const r = await api().atendimentos_marcar_pago(a.id, pago, ficha.ano, ficha.mes, ficha.lista);
    if (r.erro) {
      caixa.checked = !pago;
      return mostrarToast(r.erro, { erro: true });
    }
    aplicarFicha(r);
  });
}

/* ---------- Dia do pagamento (1.17.0) ---------- */

/* A escolha do dia: "Data do atendimento (26/11)" ou "Outra data" com o campo (nem antes do
 * atendimento, nem depois de hoje: o Python confere de novo). `inicial`: o dia já escolhido
 * ("" = nenhum ainda; null = pago sem data, nada escolhido). Devolve {dia(), atualizar(data)}. */
function montarDiaDoPagamento(caixa, dataAtendimento, inicial) {
  let atendimento = dataAtendimento;
  let modo = inicial === null ? "" : !inicial || inicial === atendimento ? "atendimento" : "outra";
  const grupo = Object.assign(document.createElement("div"), { className: "escolhas" });
  grupo.setAttribute("role", "group");
  grupo.setAttribute("aria-label", "Data do pagamento");
  const botao = (texto) => Object.assign(document.createElement("button"), { type: "button", className: "escolha", textContent: texto });
  const doAtendimento = botao("");
  const outra = botao("Outra data");
  const campo = Object.assign(document.createElement("input"), { type: "date", value: modo === "outra" ? inicial : hojeISO() });
  campo.setAttribute("aria-label", "Outra data do pagamento");
  const caixaDoCampo = Object.assign(document.createElement("span"), { className: "campo-texto" }); // o visual dos campos
  caixaDoCampo.append(campo);
  grupo.append(doAtendimento, outra);
  const desenhar = () => {
    const hoje = hojeISO();
    doAtendimento.textContent = atendimento ? `Data do atendimento (${dataBR(atendimento).slice(0, 5)})` : "Data do atendimento";
    // Atendimento que ainda não chegou não pode estar pago "na data dele".
    doAtendimento.disabled = !atendimento || atendimento > hoje;
    if (modo === "atendimento" && doAtendimento.disabled) modo = "outra";
    doAtendimento.setAttribute("aria-pressed", String(modo === "atendimento"));
    outra.setAttribute("aria-pressed", String(modo === "outra"));
    caixaDoCampo.hidden = modo !== "outra";
    campo.min = atendimento || "";
    campo.max = hoje;
  };
  doAtendimento.addEventListener("click", () => { modo = "atendimento"; desenhar(); });
  outra.addEventListener("click", () => { modo = "outra"; desenhar(); campo.focus(); });
  const linha = Object.assign(document.createElement("div"), { className: "pg-dia-escolha" });
  linha.append(grupo, caixaDoCampo);
  caixa.replaceChildren(linha);
  desenhar();
  return {
    dia: () => (modo === "atendimento" ? atendimento : modo === "outra" ? campo.value : ""),
    atualizar(data) { atendimento = data; desenhar(); },
  };
}

function mostrarDiaDoPagamento() {
  $("#pg-pago-dia").hidden = !$("#pg-pago").checked;
}

const descricaoDoAtendimento = (a) =>
  `${a.nome} (${dataBR(a.data).slice(0, 5)}${a.valor_centavos == null ? "" : ` · ${dinheiroTexto(a.valor_centavos)}`})`;

/* `pagar` true: marcar como pago (a caixa da lista); false: dar o dia a quem está "sem data". */
function abrirPagamento(a, pagar, foco) {
  ficha.pagando = { a, foco };
  $("#pg-pagar-texto").textContent = pagar ? `Marcar o atendimento de ${descricaoDoAtendimento(a)} como pago?`
    : `Qual foi a data do pagamento de ${descricaoDoAtendimento(a)}?`;
  $("#pg-pagar-sim").textContent = pagar ? "Marcar como pago" : "Guardar a data";
  // Sem data, mas com nota: a competência dela já vem escolhida.
  ficha.pagarDia = montarDiaDoPagamento($("#pg-pagar-dia"), a.data, pagar ? "" : a.nota_competencia || "");
  $("#pg-pagar-erro").hidden = true;
  $("#pg-pagar").showModal();
  $("#pg-pagar-sim").focus();
}

async function confirmarPagamento(e) {
  e.preventDefault();
  const { a, foco } = ficha.pagando;
  const r = await api().atendimentos_marcar_pago(a.id, true, ficha.ano, ficha.mes, ficha.lista, ficha.pagarDia.dia());
  if (r.erro) {
    $("#pg-pagar-erro").textContent = r.erro;
    $("#pg-pagar-erro").hidden = false;
    return;
  }
  $("#pg-pagar").close();
  const eraPago = a.situacao === "pago"; // só mudou o dia
  const de = $(a.situacao === "nao_pago" ? "#pg-nao-pago" : "#pg-a-receber");
  aplicarFicha(r);
  if (!eraPago) {
    marcarVisto($(`#pg-corpo tr[data-id="${a.id}"] .sit-pago`));
    avisarFeito(`${a.nome}: pago.`, async () => {
      const volta = await api().atendimentos_marcar_pago(a.id, false, ficha.ano, ficha.mes, ficha.lista);
      if (volta.erro) return mostrarToast(volta.erro, { erro: true });
      aplicarFicha(volta);
    });
  }
  document.querySelector(`[data-acao="${foco.dataset.acao}"][data-id="${a.id}"]`)?.focus();
  if (!eraPago) passarDinheiro(a.valor_centavos, de, $("#pg-recebido")); // por último: o foco pode rolar a folha
}

async function usarDataDaNota(botao) {
  const a = atendimentoDa(botao);
  if (!a) return;
  const r = await api().atendimentos_marcar_pago(a.id, true, ficha.ano, ficha.mes, ficha.lista, botao.dataset.dia);
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  aplicarFicha(r);
  mostrarToast(`Data do pagamento de ${a.nome}: ${dataBR(botao.dataset.dia)}, a da nota.`);
}

async function usarDatasDasNotas() {
  const r = await api().atendimentos_usar_datas_das_notas(ficha.ano, ficha.mes, ficha.lista);
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  aplicarFicha(r);
  mostrarToast(`${plural(r.datas_usadas, "atendimento ganhou", "atendimentos ganharam")} a data da nota como data do pagamento.`);
}

/* A faixa dos pagos sem a data do pagamento (marcados antes da 1.17.0). */
function desenharSemData() {
  const { qtd, com_nota: comNota } = ficha.semData;
  $("#pg-sem-data").hidden = qtd === 0;
  if (!qtd) return;
  const quem = qtd === 1 ? "1 atendimento pago deste mês está" : `${qtd} atendimentos pagos deste mês estão`;
  const resto = qtd - comNota;
  $("#pg-sem-data-texto").textContent = `${quem} sem a data do pagamento.` + (resto
    ? ` ${resto === qtd ? "Clique" : `${resto === 1 ? "O outro" : `Os outros ${resto}`}: clique`} em “sem data” na linha para escolher.`
    : "");
  const usar = $("#pg-usar-datas");
  usar.hidden = comNota === 0;
  usar.textContent = comNota === 1 ? "Usar a data da nota (1)" : `Usar a data das notas (${comNota})`;
}

/* ---------- Cobrar pelo WhatsApp ---------- */

async function abrirCobranca(id) {
  const r = await prepararJanela(api().atendimentos_preparar_cobranca(id));
  if (!r) return;
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  const sobre = `${dataBR(r.data).slice(0, 5)}${r.tratamento ? ` · ${r.tratamento}` : ""}`;
  abrirJanelaMensagem({
    titulo: (d) => (d && d.papel ? `Cobrar ${d.nome} (${d.papel} de ${r.nome})` : `Cobrar ${r.nome}`),
    itens: [texto("li", `Atendimento de ${sobre}${r.valor_centavos != null ? ` · ${dinheiroTexto(r.valor_centavos)}` : ""}`)],
    destinos: r.destinos,
    escolhido: r.escolhido,
    rotuloDestino: (d) => (d.papel ? `${d.nome} (${d.papel})` : `${d.nome} (paciente)`),
    texto: (d) => d.mensagem,
    falta: () => (r.sem_pix
      ? { texto: "A mensagem de cobrança usa a chave Pix: preencha nas Configurações.", botao: "Abrir Configurações", acao: () => irPara("config", "cfg-pix") }
      : null),
    enviar: ({ destino, telefone, texto: mensagem }) => api().atendimentos_cobrar(r.id, destino.contato_id, telefone, mensagem),
    registro: () => ({ tipo: "cobranca", paciente_id: r.contato_id }),
  });
}

/* ---------- Pedir avaliação no Google (1.18.0) ---------- */

async function abrirAvaliacao(id) {
  const r = await prepararJanela(api().atendimentos_preparar_avaliacao(id));
  if (!r) return;
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  abrirJanelaMensagem({
    titulo: (d) => (d && d.papel ? `Pedir avaliação a ${d.nome} (${d.papel} de ${r.nome})` : `Pedir avaliação a ${r.nome}`),
    itens: r.pedida_em ? [texto("li", `Avaliação já pedida em ${dataBR(r.pedida_em)}.`)] : [],
    destinos: r.destinos,
    escolhido: r.escolhido,
    rotuloDestino: (d) => (d.papel ? `${d.nome} (${d.papel})` : `${d.nome} (paciente)`),
    texto: (d) => d.mensagem,
    enviar: ({ destino, telefone, texto: mensagem }) => api().atendimentos_avaliar(r.id, destino.contato_id, telefone, mensagem),
    registro: () => ({ tipo: "avaliacao", paciente_id: r.contato_id }),
  });
}

async function exportarFicha() {
  const r = await api().atendimentos_exportar(ficha.ano, ficha.mes, ficha.lista);
  if (!r || r.cancelado) return;
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  estado.cfg.pasta_saida = r.caminho.replace(/[\\/][^\\/]*$/, "");
  toastDeArquivo(`Ficha salva com ${r.qtd} ${r.qtd === 1 ? "atendimento" : "atendimentos"}.`, r.caminho);
}

/* ---------- Novo atendimento / alterar atendimento ---------- */

async function escolherForma(forma, clicada = false) {
  const anterior = ficha.forma;
  ficha.forma = forma;
  $$(".pg-formas .escolha").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.forma === forma)));
  $("#pg-parcelas-campo").hidden = forma !== "credito";
  if (!clicada) return;
  // Dinheiro e Pix PF já sugerem "não precisa" de nota; trocar a forma desfaz a sugestão.
  const semNota = ficha.semNotaPorPadrao.includes(forma);
  if (semNota && ficha.nota === "") {
    ficha.notaSugerida = true;
    escolherNota("nao_precisa");
  } else if (!semNota && ficha.notaSugerida) {
    ficha.notaSugerida = false;
    escolherNota("");
  } else if (!semNota && ficha.nota === "nao_precisa" && ficha.semNotaPorPadrao.includes(anterior)) {
    // Era Dinheiro/Pix PF com "não precisa" (de antes): com a forma nova, a pessoa confirma.
    const nome = (f) => (f ? $(`.pg-formas .escolha[data-forma="${f}"]`)?.textContent.trim() || f : "nenhuma forma");
    const r = await escolherAcao(
      `O pagamento mudou de ${nome(anterior)} para ${nome(forma)}. A nota continua “não precisa”?`,
      "Continua sem nota", "Usar o automático");
    if (r === "outro") escolherNota("");
    else if (r === "") escolherForma(anterior);  // Cancelar/Esc: desiste da troca da forma
  }
}

function escolherNota(nota) {
  ficha.nota = nota;
  $$(".pg-notas .escolha").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.nota === nota)));
}

function avisarContatoNovo() {
  const nome = normalizarNome($("#pg-nome").value);
  $("#pg-contato-novo").hidden = !nome || ficha.nomes.some((n) => normalizarNome(n) === nome);
}

function opcoes(lista) {
  return lista.map((texto) => Object.assign(document.createElement("option"), { value: texto }));
}

function dataPadrao() {
  // No mês de hoje, a data de hoje; em outro mês, o dia 1 dele.
  const hoje = new Date();
  if (hoje.getFullYear() === ficha.ano && hoje.getMonth() + 1 === ficha.mes) {
    return `${ficha.ano}-${String(ficha.mes).padStart(2, "0")}-${String(hoje.getDate()).padStart(2, "0")}`;
  }
  return `${ficha.ano}-${String(ficha.mes).padStart(2, "0")}-01`;
}

function abrirAtendimento(a) {
  ficha.editando = a;
  $("#pg-nomes").replaceChildren(...opcoes(ficha.nomes));
  $("#pg-tratamentos").replaceChildren(...opcoes(estado.cfg.tratamentos));
  $("#pg-atendimento-titulo").textContent = a ? "Alterar atendimento" : "Novo atendimento";
  $("#pg-nome").value = a ? a.nome : "";
  $("#pg-tratamento").value = a ? a.tratamento : "";
  $("#pg-data").value = a ? a.data : dataPadrao();
  $("#pg-valor").value = a ? valorParaCampo(a.valor_centavos) : "";
  $("#pg-parcelas").value = String(a ? a.parcelas : 1);
  escolherForma(a ? a.forma : "");
  $("#pg-pago").checked = !!(a && a.pago_em);
  const semData = !!(a && a.pago_em && !a.pago_confirmado);
  ficha.diaPagamento = montarDiaDoPagamento($("#pg-pago-dia-escolha"), $("#pg-data").value, semData ? null : (a && a.pago_em) || "");
  $("#pg-pago-sem-data").hidden = !semData;
  mostrarDiaDoPagamento();

  // O que o automático achou (vale quando a escolha é "Automático"; as outras passam por cima).
  const achada = a && a.nota_numero;
  $("#pg-nota-achada").hidden = !a;
  $("#pg-nota-achada").classList.toggle("pg-nota-nada", !achada);
  $("#pg-nota-achada-texto").textContent = !a ? ""
    : achada ? `Automático: nota nº ${a.nota_numero}${a.nota_valor_centavos != null ? ` (${dinheiroTexto(a.nota_valor_centavos)})` : ""} achada na pasta.`
      : ficha.notasSemLer ? "Automático: não consegui ler todas as notas da pasta, então não dá para saber."
        : "Automático: nenhuma nota da pasta é deste atendimento.";
  ficha.notaSugerida = false;
  escolherNota(a ? a.nota : "");
  $("#pg-contato-novo").hidden = true;

  // Com mais de uma lista, dá para escolher (ou mudar) a lista do atendimento.
  $("#pg-lista-campo").hidden = ficha.listas.length < 2;
  $("#pg-lista-sel").replaceChildren(...ficha.listas.map((l) => new Option(l.nome, l.id)));
  $("#pg-lista-sel").value = ficha.lista;
  $("#pg-excluir").hidden = !a;
  $("#pg-atendimento-erro").hidden = true;
  abrirJanelaDoAtendimento();
  $("#pg-nome").focus();
  ficha.comoAbriu = retratoDoFormulario();
}

/* ---------- A janela ao lado da lista ----------
 * Com espaço, a janela abre ao lado e a lista continua visível e clicável. O que mudaria o mês, a
 * lista aberta ou o próprio atendimento em edição fica parado até fechar. Sem espaço (janela
 * estreita ou texto grande), ela abre no meio, como as outras. */

const cabeAoLado = () => innerWidth / (16 * estado.cfg.escala_fonte) >= 72; // menos que isso, a tabela rolaria para o lado

function abrirJanelaDoAtendimento() {
  const janela = $("#pg-atendimento");
  const aoLado = cabeAoLado();
  if (janela.open && !janela.matches(":modal") === aoLado) return marcarLinhaAberta();
  if (janela.open) janela.close();
  janela.classList.toggle("ao-lado", aoLado);
  if (aoLado) janela.show();
  else janela.showModal();
  prenderTelaDoLado(aoLado);
}

function prenderTelaDoLado(aoLado) {
  const html = document.documentElement;
  if (aoLado) html.dataset.lado = "1";
  else delete html.dataset.lado;
  for (const id of ["pg-listas", "pg-sem-data", "pg-foram", "pg-sem-pasta"]) document.getElementById(id).inert = aoLado;
  marcarLinhaAberta();
  document.dispatchEvent(new Event("omac-mes"));
}

function marcarLinhaAberta() {
  const aberta = document.documentElement.dataset.lado === "1" ? ficha.editando?.id : null;
  $$("#pg-corpo tr").forEach((tr) => {
    tr.classList.toggle("sel", !!aberta && tr.dataset.id === aberta);
    tr.inert = !!aberta && tr.dataset.id === aberta;
  });
}

const retratoDoFormulario = () => JSON.stringify([...$$("#form-atendimento :is(input, select)")].map((c) => (c.type === "checkbox" ? c.checked : c.value))
  .concat(ficha.forma, ficha.nota, ficha.diaPagamento.dia()));

/* Outro atendimento com a janela já aberta ao lado: não joga fora o que foi digitado sem perguntar. */
async function trocarAtendimento(a) {
  const mexeu = $("#pg-atendimento").open && ficha.comoAbriu !== retratoDoFormulario();
  if (mexeu && !(await confirmarAcao("Você mudou este atendimento e ainda não salvou. Trocar mesmo assim?", "Trocar sem salvar"))) return;
  abrirAtendimento(a);
}

function ligarJanelaAoLado() {
  const janela = $("#pg-atendimento");
  janela.addEventListener("close", () => {
    if (janela.open) return; // trocou entre "ao lado" e "no meio"
    prenderTelaDoLado(false);
    if (document.activeElement === document.body && ficha.editando) $(`#pg-corpo [data-acao="pg-editar"][data-id="${ficha.editando.id}"]`)?.focus();
  });
  janela.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !janela.matches(":modal")) { e.preventDefault(); janela.close(); }
  });
  addEventListener("resize", () => { if (janela.open && estado.view === "atendimentos") abrirJanelaDoAtendimento(); });
}

/* Paciente de orto escolhido na lista já vem com a manutenção e o valor dela. */
function sugerirDaOrtodontia() {
  const nome = $("#pg-nome").value.trim();
  const orto = Object.keys(ficha.orto).find((n) => n.localeCompare(nome, "pt-BR", { sensitivity: "base" }) === 0);
  if (orto === undefined) return;
  if (!$("#pg-tratamento").value.trim()) $("#pg-tratamento").value = "Manutenção";
  if (!$("#pg-valor").value.trim() && ficha.orto[orto] != null) $("#pg-valor").value = valorParaCampo(ficha.orto[orto]);
}

async function salvarAtendimento(e) {
  e.preventDefault();
  const anterior = ficha.editando;
  const r = await api().atendimentos_salvar({
    nome: $("#pg-nome").value,
    // Ao alterar: o mesmo contato, se o nome não mudou (o servidor confere).
    contato_id: anterior ? anterior.contato_id : "",
    tratamento: $("#pg-tratamento").value,
    data: $("#pg-data").value,
    valor: $("#pg-valor").value,
    forma: ficha.forma,
    parcelas: Number($("#pg-parcelas").value),
    pago: $("#pg-pago").checked,
    pago_dia: $("#pg-pago").checked ? ficha.diaPagamento.dia() : "",
    nota: ficha.nota,
    lista_id: ficha.listas.length > 1 ? $("#pg-lista-sel").value : ficha.lista,
    vendo: `${ficha.ano}-${String(ficha.mes).padStart(2, "0")}`,
  }, anterior ? anterior.id : null);
  if (r.erro) {
    $("#pg-atendimento-erro").textContent = r.erro;
    $("#pg-atendimento-erro").hidden = false;
    return;
  }
  $("#pg-atendimento").close();
  const outroMes = r.ano !== ficha.ano || r.mes !== ficha.mes;
  const outraLista = r.lista_id !== ficha.lista;
  aplicarFicha(r);
  if (outroMes) mostrarToast(`O atendimento está na lista de ${MESES[r.mes - 1]} de ${r.ano}.`);
  if (outraLista) mostrarToast(`O atendimento está na lista ${nomeDaLista(r.lista_id)}.`);
  // Manutenção de paciente de orto: o Atendido de Tratamentos foi marcado junto.
  if (r.atendido_marcado) mostrarToast(`${r.atendido_marcado} ficou como atendido em Tratamentos neste mês.`);
}

async function excluirAtendimento() {
  const r = await api().atendimentos_apagar(ficha.editando.id, ficha.ano, ficha.mes, ficha.lista);
  $("#pg-atendimento").close();
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  aplicarFicha(r);
  mostrarToast(`Atendimento excluído: ${r.apagado_nome}`, {
    acoes: [["Desfazer", async () => aplicarFicha(await api().atendimentos_restaurar(r.apagado, ficha.ano, ficha.mes, r.lista_id))]],
  });
}

/* ---------- Listas (abas) ---------- */

function nomeDaLista(id) {
  return ficha.listas.find((l) => l.id === id)?.nome || "";
}

function desenharListas() {
  refazerOpcoes($("#pg-listas-abas"), ficha.listas.map((l) => {
    const aba = Object.assign(document.createElement("button"), { type: "button", className: "escolha pg-lista" });
    aba.setAttribute("role", "tab");
    aba.setAttribute("aria-selected", String(l.id === ficha.lista));
    aba.setAttribute("aria-pressed", String(l.id === ficha.lista)); // o visual das .escolha
    aba.tabIndex = l.id === ficha.lista ? 0 : -1;
    aba.dataset.acao = "pg-lista";
    aba.dataset.id = l.id;
    aba.append(texto("span", l.nome));
    if (l.qtd) aba.append(texto("small", String(l.qtd), "pg-lista-qtd"));
    aba.title = `${l.nome}: ${plural(l.qtd, "atendimento", "atendimentos")} em ${MESES[ficha.mes - 1].toLowerCase()}`;
    return aba;
  }));
  const atual = nomeDaLista(ficha.lista);
  $("#pg-lista-editar").title = `Renomear ou apagar a lista ${atual}`;
  $("#pg-lista-editar").setAttribute("aria-label", `Renomear ou apagar a lista ${atual}`);
}

function abrirLista(id) {
  if (id === ficha.lista) return;
  ficha.lista = id;
  carregarFicha();
}

/* `lista` null = nova lista. */
function abrirJanelaDaLista(lista) {
  ficha.listaEditando = lista;
  $("#pg-lista-titulo").textContent = lista ? `Lista ${lista.nome}` : "Nova lista";
  $("#pg-lista-nome").value = lista ? lista.nome : "";
  $("#pg-lista-erro").hidden = true;
  const apagar = $("#pg-lista-apagar");
  apagar.hidden = !lista;
  if (lista) {
    // Só lista vazia pode ser apagada, e a ficha precisa de pelo menos uma.
    const motivo = ficha.listas.length < 2 ? "A ficha precisa de pelo menos uma lista."
      : lista.total ? `Para apagar, a lista precisa estar vazia (tem ${plural(lista.total, "atendimento", "atendimentos")}).` : "";
    apagar.disabled = !!motivo;
    apagar.title = motivo;
  }
  $("#pg-lista-janela").showModal();
  $("#pg-lista-nome").select();
}

async function salvarLista(e) {
  e.preventDefault();
  const nome = $("#pg-lista-nome").value;
  const lista = ficha.listaEditando;
  const r = lista ? await api().atendimentos_lista_renomear(lista.id, nome, ficha.ano, ficha.mes)
    : await api().atendimentos_lista_criar(nome, ficha.ano, ficha.mes);
  if (r.erro) {
    $("#pg-lista-erro").textContent = r.erro;
    $("#pg-lista-erro").hidden = false;
    return;
  }
  $("#pg-lista-janela").close();
  aplicarFicha(r);
  mostrarToast(lista ? `A lista agora se chama ${nomeDaLista(r.lista_id)}.` : `Lista ${nomeDaLista(r.lista_id)} criada.`);
}

async function apagarLista() {
  const lista = ficha.listaEditando;
  const r = await api().atendimentos_lista_apagar(lista.id, ficha.ano, ficha.mes);
  if (r.erro) {
    $("#pg-lista-erro").textContent = r.erro;
    $("#pg-lista-erro").hidden = false;
    return;
  }
  $("#pg-lista-janela").close();
  aplicarFicha(r);
  mostrarToast(`Lista ${lista.nome} apagada.`);
}

/* ---------- Tratamentos sugeridos (Configurações) ---------- */

function desenharTratamentos() {
  $("#cfg-tratamentos").replaceChildren(...estado.cfg.tratamentos.map((nome) => {
    const li = Object.assign(document.createElement("li"), { className: "pg-chip" });
    li.append(Object.assign(document.createElement("span"), { textContent: nome }),
      botaoIcone("pg-tirar-tratamento", "i-fechar", `Tirar ${nome} da lista`, { nome }));
    return li;
  }));
  if (!estado.cfg.tratamentos.length) {
    $("#cfg-tratamentos").append(Object.assign(document.createElement("li"), {
      className: "ag-sem-dado", textContent: "Nenhum tratamento na lista.",
    }));
  }
}

function tirarTratamento(nome) {
  mudarConfig({ tratamentos: estado.cfg.tratamentos.filter((t) => t !== nome) });
  desenharTratamentos();
  $("#cfg-tratamento-novo").focus(); // o botão clicado sumiu: o foco não pode se perder
}

function adicionarTratamento(e) {
  e.preventDefault();
  const campo = $("#cfg-tratamento-novo");
  const nome = campo.value.trim().replace(/\s+/g, " ");
  if (!nome) return;
  const igual = (t) => t.localeCompare(nome, "pt-BR", { sensitivity: "base" }) === 0;
  if (!estado.cfg.tratamentos.some(igual)) mudarConfig({ tratamentos: [...estado.cfg.tratamentos, nome] });
  campo.value = "";
  desenharTratamentos();
  campo.focus();
}

/* ---------- Widget do Início ---------- */

registrarWidget("atendimentos", {
  icone: "i-dinheiro",
  desenhar(corpo, f, w) {
    if (f.dias?.length) return desenharRegua(corpo, f, w);
    if (!f.qtd) {
      corpo.append(texto("p", "Nenhum atendimento na ficha deste mês.", "dica"), rodape(botaoIr("Abrir atendimentos", "atendimentos")));
      return;
    }
    corpo.append(numeros([
      ["Recebido", dinheiro(f.recebido_centavos)],
      ["A receber", dinheiro(f.a_receber_centavos)],
      ["Sem nota", String(f.sem_nota), f.sem_nota ? "ini-alerta" : ""],
    ]));
    corpo.append(rodape(botaoIr("Abrir atendimentos", "atendimentos")));
  },
});

/* O mês numa régua, dia a dia: recebido e falta receber empilhados, e as contas a pagar marcadas
 * no dia em que vencem. `f.dias`: [{dia: "2026-12-01", pago, falta, qtd}] (centavos). */
function desenharRegua(corpo, f, w) {
  const [ano, mes] = f.dias[0].dia.split("-").map(Number);
  const hoje = hojeISO();
  const contas = w.lembretes && !w.lembretes.erro ? w.lembretes.abertas.filter((c) => c.vencimento.startsWith(f.dias[0].dia.slice(0, 7))) : [];
  const legenda = texto("div", "", "rg-legenda");
  const item = (cor, rotulo, valor) => {
    const p = texto("p", "", cor);
    if (cor) p.append(Object.assign(document.createElement("i"), { className: "marca-cor" }));
    p.append(rotulo);
    if (valor != null) p.append(dinheiro(valor));
    legenda.append(p);
    return p;
  };
  const recebido = item("cor-pago", "Recebido", f.recebido_centavos);
  const deAntes = f.recebido_centavos - f.dias.reduce((s, d) => s + d.pago, 0);
  if (deAntes > 0) recebido.append("(", dinheiro(deAntes), " de meses anteriores)"); // não têm barra
  item("cor-nao", "Falta receber", f.a_receber_centavos);
  if (f.nao_pago_centavos) item("rg-antes", "Atrasado de meses anteriores", f.nao_pago_centavos);
  if (contas.length) item("rg-conta", "Conta a pagar");

  const maior = Math.max(1, ...f.dias.map((d) => d.pago + d.falta));
  const alto = (v) => (v ? `${Math.max(5, (v / maior) * 100)}%` : "0");
  const regua = texto("div", "", "rg");
  regua.setAttribute("role", "list");
  regua.append(...f.dias.map((d, i) => {
    const vence = contas.filter((c) => c.vencimento === d.dia).map((c) => c.nome);
    const dia = texto("div", "", `rg-dia${d.dia === hoje ? " rg-hoje" : ""}${d.dia > hoje ? " rg-futuro" : ""}`);
    dia.setAttribute("role", "listitem");
    dia.title = `${dataBR(d.dia).slice(0, 5)}: ${d.qtd ? `${plural(d.qtd, "atendimento", "atendimentos")}, ${dinheiroTexto(d.pago + d.falta)}` : "nenhum atendimento"}${vence.length ? `. Vence: ${vence.join(", ")}` : ""}`;
    dia.setAttribute("aria-label", dia.title);
    const coluna = texto("span", "", "rg-coluna");
    for (const [cor, v] of [["cor-nao", d.falta], ["cor-pago", d.pago]]) {
      const barra = Object.assign(document.createElement("i"), { className: cor });
      barra.style.height = alto(v);
      coluna.append(barra);
    }
    dia.append(coluna, texto("small", String(i + 1)));
    // O lugar do traço existe em todos os dias: pagar a última conta não muda a altura da régua.
    const conta = texto("span", "", "rg-vence");
    if (vence.length) conta.append(document.createElement("i"));
    if (vence.length > 1) conta.append(texto("b", String(vence.length)));
    dia.append(conta);
    return dia;
  }));
  corpo.closest(".ini-cartao").classList.add("ini-regua");
  corpo.closest(".ini-cartao").querySelector("h2").replaceChildren(`${MESES[mes - 1]}, dia a dia`);
  corpo.append(legenda, regua);
}

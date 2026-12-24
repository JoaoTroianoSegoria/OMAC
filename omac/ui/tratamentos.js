/* OMAC — Tratamentos (ortodontia): agendado do mês, atendido, altas, histórico e mensagens.
 *
 * Nome, telefone e responsáveis são do contato: criar e alterar o paciente é pela janela
 * de contato (contatos.js), com a chave "Em tratamento de orto" ligada. */
"use strict";

const agenda = {
  aba: "ativos",
  filtro: "todos",
  ano: 0,
  mes: 0,
  ativos: [],
  altas: [],
  finalizados: [],
  proximoMes: "", // "AAAA-MM" do mês seguinte (o "agendar o próximo mês")
  agendando: null, // {id, qual} da janela de agendar
  histFim: null, // [ano, mês] escolhido na roda do histórico (null = mês atual)
  historico: null,
  pedidoHistorico: 0,
};

const HIST_MESES = 6;
const SITUACAO_NO_MES = {
  veio: "veio", nao_veio: "não veio", falta_vir: "ainda não veio", alta: "de alta",
  finalizado: "finalizado", "": "não era paciente",
};
const MESES_CURTOS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];

modulos.tratamentos = {
  aoMostrar: carregarAgenda,
  carregar: carregarAgenda,
  antesDeMostrar(aba) { // a aba vale já no carregamento, que vem ao mostrar a tela
    agenda.aba = aba === "historico-anterior" ? "historico" : aba;
    if (agenda.aba !== "historico") return;
    const [a, m] = hojeISO().split("-").map(Number);
    agenda.histFim = aba === "historico" ? null : m === 1 ? [a - 1, 12] : [a, m - 1];
  },
  ligar() {
    // Uma barra para todas as abas; cada aba procura só nos pacientes dela.
    agenda.pesquisa = criarPesquisa("#ag-busca", {
      campos: [
        { rotulo: "paciente", valor: (p) => p.nome },
        { rotulo: "responsável", valor: (p) => responsaveisDoPaciente(p).map((r) => r.nome) },
      ],
      aoMudar: desenharAgenda,
    });
    $("#form-ag-agendar").addEventListener("submit", (e) => { e.preventDefault(); salvarAgendar(true); });
  },
};

const pacienteAgenda = (alvo) =>
  [...agenda.ativos, ...agenda.altas, ...agenda.finalizados].find((p) => p.id === alvo.dataset.id);

Object.assign(acoes, {
  "ag-aba": (alvo) => { agenda.aba = alvo.dataset.aba; desenharAgenda(); },
  "ag-atendido": marcarAtendido,
  "ag-hist-ir": (alvo) => { const [a, m] = alvo.dataset.mes.split("-").map(Number); irParaMesDoHistorico(a, m); },
  "ag-hist-marcar": marcarNoHistorico,
  "ag-hist-paciente": (alvo) => abrirHistoricoDoPaciente(alvo.dataset.id),
  "ag-ver-historico": () => { $("#ct-contato").close(); abrirHistoricoDoPaciente(contatos.editando.tratamento.id); },
  "ag-fechar-hist": () => $("#ag-hist-paciente").close(),
  "ag-filtro": (alvo) => { agenda.filtro = alvo.dataset.filtro; desenharAgenda(); },
  "ag-limpar-pesquisa": () => { agenda.pesquisa.limpar(); $("#ag-busca").focus(); },
  "ag-novo": () => abrirContato(null, { orto: true }),
  "ag-editar": (alvo) => abrirContatoPorId(pacienteAgenda(alvo).contato_id),
  "ag-voltar": voltarAoTratamento,
  "ag-marcar": marcarAgendado,
  "ag-agendar-proximo": (alvo) => { const p = pacienteAgenda(alvo); if (p) abrirAgendar(p, "proximo"); },
  "ag-agendar-fechar": () => $("#ag-agendar").close(),
  "ag-agendar-tirar": () => salvarAgendar(false),
  "ag-mensagem": (alvo) => abrirMensagem(alvo.dataset.id),
});

/* ---------- Lista ---------- */

/* As linhas do Histórico não trazem os responsáveis: vêm do mesmo paciente nas outras abas. */
const responsaveisDoPaciente = (p) => p.responsaveis || pacienteAgenda({ dataset: { id: p.id } })?.responsaveis || [];

/* A linha de "nenhum resultado" de uma aba com a pesquisa ligada. */
function linhaSemResultado(colunas) {
  const tr = document.createElement("tr");
  const td = celula(`Nenhum paciente com “${agenda.pesquisa.texto.trim()}” nesta aba.`, "ag-nada");
  td.colSpan = colunas;
  td.append(" ", botaoLimparPesquisa("ag-limpar-pesquisa"));
  tr.append(td);
  return tr;
}

async function carregarAgenda() {
  aplicarAgenda(await api().tratamentos_listar());
}

function aplicarAgenda(r) {
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  Object.assign(agenda, { ano: r.ano, mes: r.mes, ativos: r.ativos, altas: r.altas, finalizados: r.finalizados,
    proximoMes: r.proximo_mes });
  // A aba entra na conta: o "ir para a aba" (antesDeMostrar) troca a aba antes de carregar.
  if (!desenharSeMudou("agenda", [r, agenda.aba], desenharAgenda) && agenda.aba === "historico") carregarHistorico();
}

function desenharAgenda() {
  $$("#ag-abas .escolha").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.aba === agenda.aba)));
  $("#ag-ativos").hidden = agenda.aba !== "ativos";
  $("#ag-altas").hidden = agenda.aba !== "altas";
  $("#ag-finalizados").hidden = agenda.aba !== "finalizados";
  $("#ag-historico").hidden = agenda.aba !== "historico";
  if (agenda.aba === "historico") carregarHistorico(); // o mês do título é o da roda
  else $("#ag-mes").textContent = `${MESES[agenda.mes - 1]} de ${agenda.ano}`;
  document.dispatchEvent(new Event("omac-mes")); // a roda só aparece no Histórico
  for (const lista of ["ativos", "altas", "finalizados"]) {
    $(`#ag-qtd-${lista}`).textContent = agenda[lista].length ? `(${agenda[lista].length})` : "";
  }
  desenharAtivos();
  desenharAltas();
  desenharFinalizados();
}

function celulaPaciente(p) {
  const td = document.createElement("td");
  const caixa = Object.assign(document.createElement("div"), { className: "paciente" });
  caixa.append(nomeComFicha(p.nome, p.contato_id, "ag-nome"));
  const responsaveis = texto("small", "", "ag-resp");
  for (const r of p.responsaveis || []) {
    const recebe = r.contato_id === p.destino.contato_id;
    const et = Object.assign(document.createElement("span"), {
      className: recebe ? "ag-recebe" : "",
      title: recebe ? "As mensagens deste paciente vão para este responsável" : "Responsável",
    });
    if (recebe) {
      et.innerHTML = '<svg class="ic" aria-hidden="true"><use href="#i-whats"/></svg>';
      et.append(texto("span", "Recebe as mensagens. ", "so-leitor"));
    }
    et.append(`${r.papel}: ${r.nome}`);
    if (responsaveis.childElementCount) responsaveis.append(" · ");
    responsaveis.append(et);
  }
  if (responsaveis.childElementCount) caixa.append(responsaveis);
  td.append(caixa);
  return td;
}

function celulaTelefone(p) {
  const telefone = p.destino.telefone;
  return telefone ? celula(telefoneBR(telefone), "c-telefone") : celula("Sem telefone", "c-telefone ag-sem-dado");
}

function celulaAcoes(p, ...extras) {
  const td = document.createElement("td");
  td.className = extras.length ? "c-acoes-alta" : "c-acoes-regra";
  td.append(...extras, botaoIcone("ag-mensagem", "i-whats", `Mandar mensagem sobre ${p.nome}`, { id: p.id }),
    botaoIcone("ag-editar", "i-lapis", `Alterar ${p.nome}`, { id: p.id }));
  return td;
}

const nomeDoMes = (chave) => MESES[Number(chave.slice(5, 7)) - 1].toLowerCase();
const diaMes = (iso) => dataBR(iso).slice(0, 5);
// Agendado e atendido no mês: vai para a parte de baixo ("Feitos em novembro").
const feitoNoMes = (p) => p.agendado && p.atendido;

function caixaDaAgenda(acao, p, marcada, rotulo, dia) {
  const agendar = acao === "ag-marcar";
  const classe = agendar ? "ag-agendada" : "sit-pago";
  // O próximo passo aparece em destaque: agendar e, só depois de agendado, atender.
  const agora = !marcada && (agendar ? !p.atendido : p.agendado);
  const sit = texto("label", "", `sit ${marcada ? classe : agora ? "ag-falta ag-agora" : "ag-falta"}`);
  const caixa = Object.assign(document.createElement("input"), { type: "checkbox", className: "sit-caixa", checked: marcada });
  caixa.dataset.acao = acao;
  caixa.dataset.id = p.id;
  caixa.setAttribute("aria-label", rotulo);
  if (marcada) {
    sit.innerHTML = '<svg class="ic" aria-hidden="true"><use href="#i-ok"/></svg>';
    sit.append(agendar ? "Agendado" : "Atendido");
    if (dia) sit.append(dia === hojeISO() ? " hoje" : ` ${diaMes(dia)}`);
  } else sit.append(agendar ? "Agendar" : "Atender");
  sit.prepend(caixa);
  return sit;
}

function celulaPacienteDoMes(p) {
  const td = celulaPaciente(p);
  const caixa = td.querySelector(".paciente");
  if (p.atendido) caixa.classList.add("ag-atendido");
  if (p.agendado_antes) {
    const anterior = MESES[(agenda.mes + 10) % 12].toLowerCase();
    caixa.append(texto("small", `Agendado em ${anterior}`, "ag-veio-antes"));
  }
  return td;
}

/* `comTelefone`: a lista de cima mostra; a de "feitos" não (lá a coluna é o próximo mês). */
function linhaAtiva(p, comTelefone = true) {
  const tr = document.createElement("tr");
  const caminho = texto("div", "", "ag-caminho");
  const mes = mesAtualDaAgenda();
  const dia = p.atendidos?.[mes];
  caminho.append(
    caixaDaAgenda("ag-marcar", p, p.agendado, `${p.nome} já tem a manutenção agendada neste mês`, p.consulta),
    texto("i", "", feitoNoMes(p) ? "ag-cheio" : ""),
    caixaDaAgenda("ag-atendido", p, p.atendido, `${p.nome} já foi atendido neste mês`, dia?.startsWith(mes) ? dia : ""),
  );
  tr.append(celulaPacienteDoMes(p), celula(caminho, "ag-etapas"));
  if (comTelefone) tr.append(celulaTelefone(p));
  tr.append(p.valor_centavos == null ? celula("Sem valor", "c-valor ag-sem-dado") : celula(dinheiroCurto(p.valor_centavos), "c-valor"));
  return tr;
}

function botaoProximoMes(p) {
  const nome = nomeDoMes(agenda.proximoMes);
  const b = Object.assign(document.createElement("button"), { type: "button", className: "btn btn-peq ag-proximo" });
  b.dataset.acao = "ag-agendar-proximo";
  b.dataset.id = p.id;
  if (p.proximo.agendado) {
    b.classList.add("ag-proximo-feito");
    b.innerHTML = '<svg class="ic"><use href="#i-ok"/></svg>';
    // A coluna já diz o mês: o botão fica curto ("Agendado · 04/12").
    b.append(`Agendado${p.proximo.consulta ? ` · ${diaMes(p.proximo.consulta)}` : ""}`);
    b.title = `Mudar o dia ou tirar o agendado de ${nome}`;
    b.setAttribute("aria-label", `${p.nome}: ${nome} agendado. Mudar o dia ou tirar`);
  } else {
    b.textContent = "Agendar";
    b.title = `Deixar ${nome} já agendado para ${p.nome}`;
    b.setAttribute("aria-label", `Agendar ${nome} para ${p.nome}`);
  }
  return b;
}

function desenharAtivos() {
  const atendidos = agenda.ativos.filter((p) => p.atendido).length;
  const agendados = agenda.ativos.filter((p) => p.agendado && !p.atendido).length;
  const faltam = agenda.ativos.length - atendidos - agendados;
  const vazio = agenda.ativos.length === 0;
  const terminadas = agenda.altas.filter((p) => p.terminou).length;
  $("#ag-altas-terminadas").hidden = terminadas === 0;
  $("#ag-altas-terminadas-texto").textContent = terminadas === 1
    ? "1 alta temporária já terminou."
    : `${terminadas} altas temporárias já terminaram.`;
  $("#ag-feitos").textContent = String(agendados);
  $("#ag-faltam").textContent = String(faltam);
  $("#ag-atendidos").textContent = String(atendidos);
  [atendidos, agendados, faltam].forEach((n, i) => {
    const parte = $("#ag-prop").children[i];
    parte.hidden = !n;
    parte.style.flexGrow = n;
  });
  $("#ag-resumo").hidden = vazio;
  $("#ag-filtros").hidden = vazio;
  $("#ag-ativos-caixa").hidden = vazio;
  $("#ag-dica").hidden = vazio;
  $("#ag-ativos-vazio").hidden = !vazio;
  $$("#ag-filtros .escolha").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.filtro === agenda.filtro)));

  const filtros = {
    todos: () => true,
    pendentes: (p) => !p.agendado,
    agendados: (p) => p.agendado,
    nao_atendidos: (p) => !p.atendido,
  };
  const pendentes = agenda.ativos.filter((p) => !feitoNoMes(p));
  const visiveis = pendentes.filter(filtros[agenda.filtro] || filtros.todos).filter(agenda.pesquisa.passa);
  if (visiveis.length === 0 && agenda.pesquisa.ativa()) {
    $("#ag-ativos-corpo").replaceChildren(linhaSemResultado(5));
  } else if (visiveis.length === 0) {
    const tr = document.createElement("tr");
    const td = celula(pendentes.length === 0 && agenda.ativos.length
      ? "Todos já foram agendados e atendidos neste mês. Eles estão logo abaixo."
      : {
        pendentes: "Todos os pacientes já estão agendados neste mês.",
        agendados: "Nenhum paciente marcado como agendado neste mês.",
        nao_atendidos: "Todos os pacientes já foram atendidos neste mês.",
        todos: "Nenhum paciente.",
      }[agenda.filtro], "ag-nada");
    td.colSpan = 5;
    tr.append(td);
    $("#ag-ativos-corpo").replaceChildren(tr);
  } else {
    $("#ag-ativos-corpo").replaceChildren(...visiveis.map((p) => {
      const tr = linhaAtiva(p);
      tr.append(celulaAcoes(p));
      return tr;
    }));
  }

  // Feitos no mês: com o botão de já deixar o próximo mês agendado.
  const feitos = agenda.ativos.filter(feitoNoMes).filter(agenda.pesquisa.passa);
  $("#ag-concluidos").hidden = feitos.length === 0;
  $("#ag-concluidos-titulo").textContent = `Feitos em ${MESES[agenda.mes - 1].toLowerCase()} (${feitos.length})`;
  $("#ag-th-proximo").textContent = `${nomeDoMes(agenda.proximoMes)[0].toUpperCase()}${nomeDoMes(agenda.proximoMes).slice(1)}`;
  $("#ag-concluidos-corpo").replaceChildren(...feitos.map((p) => {
    const tr = linhaAtiva(p, false);
    const td = Object.assign(document.createElement("td"), { className: "ag-c-proximo" });
    td.append(botaoProximoMes(p));
    tr.append(td, celulaAcoes(p));
    return tr;
  }));
}

function desenharAltas() {
  const vazio = agenda.altas.length === 0;
  $("#ag-altas-caixa").hidden = vazio;
  $("#ag-altas-vazio").hidden = !vazio;
  const visiveis = agenda.altas.filter(agenda.pesquisa.passa);
  if (!visiveis.length && !vazio) return $("#ag-altas-corpo").replaceChildren(linhaSemResultado(5));
  $("#ag-altas-corpo").replaceChildren(...visiveis.map((p) => {
    const tr = document.createElement("tr");
    const fim = celula(dataBR(p.alta_fim), "c-data");
    if (p.terminou) {
      const aviso = Object.assign(document.createElement("span"), { className: "etiqueta etiqueta-aviso ag-terminou", textContent: "terminou" });
      fim.append(aviso);
    }
    tr.append(celulaPaciente(p), celulaTelefone(p), celula(dataBR(p.alta_inicio), "c-data"), fim,
      celulaAcoes(p, botaoIcone("ag-voltar", "i-atualizar", `Voltar ${p.nome} para Em tratamento`, { id: p.id })));
    return tr;
  }));
}

function desenharFinalizados() {
  const vazio = agenda.finalizados.length === 0;
  $("#ag-finalizados-caixa").hidden = vazio;
  $("#ag-finalizados-vazio").hidden = !vazio;
  const visiveis = agenda.finalizados.filter(agenda.pesquisa.passa);
  if (!visiveis.length && !vazio) return $("#ag-finalizados-corpo").replaceChildren(linhaSemResultado(5));
  $("#ag-finalizados-corpo").replaceChildren(...visiveis.map((p) => {
    const tr = document.createElement("tr");
    tr.append(celulaPaciente(p), celulaTelefone(p),
      p.valor_centavos == null ? celula("Sem valor", "c-valor ag-sem-dado") : celula(dinheiroCurto(p.valor_centavos), "c-valor"),
      celula(dataBR(p.finalizado_em), "c-data"), celulaAcoes(p));
    return tr;
  }));
}

const mesAtualDaAgenda = () => `${agenda.ano}-${String(agenda.mes).padStart(2, "0")}`;

/* Agendado e Atendido perguntam antes de marcar e de desmarcar (a mesma janela do Pago). */
function marcarNaAgenda(caixa, perguntas, gravar) {
  return marcarComConfirmacao(caixa, perguntas, async (marcar) => {
    const r = await gravar(marcar);
    if (r.erro) {
      caixa.checked = !marcar;
      return mostrarToast(r.erro, { erro: true });
    }
    aplicarAgenda(r);
    if (marcar) confirmarNaAgenda(caixa.dataset.acao, caixa.dataset.id);
  });
}

/* O visto na etiqueta que acabou de ser marcada, e o Desfazer. `antes`: o próximo mês já estava
 * agendado e só o dia mudou, então desfazer volta o dia, sem tirar o agendado. */
function confirmarNaAgenda(acao, id, antes = null) {
  const p = [...agenda.ativos, ...agenda.altas].find((x) => x.id === id);
  const el = document.querySelector(`#view-tratamentos [data-acao="${acao}"][data-id="${id}"]`);
  marcarVisto(el?.closest(".sit") || el);
  if (!p) return;
  const [feito, desfazer] = {
    "ag-marcar": ["agendado", () => api().tratamentos_marcar(id, false)],
    "ag-atendido": ["atendido", () => api().tratamentos_marcar_atendido(id, mesAtualDaAgenda(), false)],
    "ag-agendar-proximo": [antes ? `dia da consulta de ${nomeDoMes(agenda.proximoMes)} salvo` : `${nomeDoMes(agenda.proximoMes)} agendado`,
      () => api().tratamentos_agendar_proximo(id, !!antes, antes?.consulta || "")],
  }[acao];
  avisarFeito(`${p.nome}: ${feito}.`, async () => aplicarAgenda(await desfazer()));
}

function marcarAgendado(caixa) {
  const p = pacienteAgenda(caixa);
  if (!p) return;
  const mes = MESES[agenda.mes - 1].toLowerCase();
  if (caixa.checked) {
    // Marcar abre a janela com o dia da consulta (opcional); a caixa só fica marcada se salvar.
    caixa.checked = false;
    return abrirAgendar(p, "mes");
  }
  return marcarNaAgenda(caixa, {
    marcar: ["", ""],
    desmarcar: [`Tirar o agendado de ${p.nome} em ${mes}?`, "Tirar o agendado"],
  }, (marcar) => api().tratamentos_marcar(p.id, marcar));
}

/* ---------- Janela "agendar" (este mês ou o próximo), com o dia da consulta ---------- */

function limitesDoMes(chave) {
  const [a, m] = chave.split("-").map(Number);
  const ultimo = new Date(a, m, 0).getDate();
  return [`${chave}-01`, `${chave}-${String(ultimo).padStart(2, "0")}`];
}

/* `qual`: "mes" (o Agendado deste mês) ou "proximo" (deixar o mês seguinte agendado). */
function abrirAgendar(p, qual) {
  const chave = qual === "mes" ? mesAtualDaAgenda() : agenda.proximoMes;
  const nome = nomeDoMes(chave);
  const jaTem = qual === "proximo" && p.proximo.agendado;
  agenda.agendando = { id: p.id, qual };
  $("#ag-agendar-titulo").textContent = qual === "mes" ? `Agendado em ${nome}` : `Agendar ${nome}`;
  $("#ag-agendar-texto").textContent = qual === "mes"
    ? `${p.nome} já tem a manutenção de ${nome} agendada?`
    : jaTem ? `A manutenção de ${p.nome} em ${nome} já está agendada.`
      : `A manutenção de ${p.nome} em ${nome} já está agendada? Quando ${nome} chegar, ele já aparece como agendado.`;
  const dia = $("#ag-agendar-dia");
  [dia.min, dia.max] = limitesDoMes(chave);
  dia.value = (qual === "mes" ? p.consulta : p.proximo.consulta) || "";
  $("#ag-agendar-sim").textContent = jaTem ? "Salvar o dia" : qual === "mes" ? "Marcar como agendado" : `Marcar ${nome} como agendado`;
  $("#ag-agendar-tirar").hidden = !jaTem;
  $("#ag-agendar-erro").hidden = true;
  $("#ag-agendar").showModal();
  dia.focus();
}

async function salvarAgendar(agendado) {
  const { id, qual } = agenda.agendando || {};
  if (!id) return;
  const dia = agendado ? $("#ag-agendar-dia").value : "";
  const proximo = [...agenda.ativos, ...agenda.altas].find((p) => p.id === id)?.proximo;
  const antes = qual === "proximo" && proximo?.agendado ? { ...proximo } : null;
  const r = qual === "mes"
    ? await api().tratamentos_marcar(id, agendado, dia)
    : await api().tratamentos_agendar_proximo(id, agendado, dia);
  if (r.erro) {
    $("#ag-agendar-erro").textContent = r.erro;
    $("#ag-agendar-erro").hidden = false;
    return;
  }
  $("#ag-agendar").close();
  aplicarAgenda(r);
  if (agendado) confirmarNaAgenda(qual === "mes" ? "ag-marcar" : "ag-agendar-proximo", id, antes);
}

function marcarAtendido(caixa) {
  const p = pacienteAgenda(caixa);
  if (!p) return;
  const mes = MESES[agenda.mes - 1].toLowerCase();
  return marcarNaAgenda(caixa, {
    marcar: [`Marcar ${p.nome} como atendido em ${mes}?`, "Marcar como atendido"],
    desmarcar: [`Tirar o atendido de ${p.nome} em ${mes}?`, "Tirar o atendido"],
  }, (marcar) => api().tratamentos_marcar_atendido(p.id, mesAtualDaAgenda(), marcar));
}

/* ---------- Histórico ----------
 *
 * Um mês por vez, escolhido na roda: a situação de cada paciente nele (clicar marca ou desmarca que
 * veio) e a trilha dos últimos meses. Do mês em que finalizou em diante, a linha fica verde clara. */

const fimDoHistorico = () => agenda.histFim || [agenda.ano, agenda.mes];

/* A roda chama aqui. O mês atual fica guardado como null, para virar sozinho com o mês. */
function irParaMesDoHistorico(ano, mes) {
  agenda.histFim = ano * 12 + mes >= agenda.ano * 12 + agenda.mes ? null : [ano, mes];
  carregarHistorico();
}

async function carregarHistorico() {
  const pedido = ++agenda.pedidoHistorico;
  const [ano, mes] = fimDoHistorico();
  const r = await api().tratamentos_historico(ano, mes, HIST_MESES);
  if (pedido !== agenda.pedidoHistorico || agenda.aba !== "historico") return;
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  const sentido = ano * 12 + mes - (agenda.histNaTela || ano * 12 + mes);
  agenda.histNaTela = ano * 12 + mes;
  agenda.historico = r;
  desenharHistorico();
  acompanharRoda(sentido, $("#ag-hist-caixa"), $("#ag-hist-vazio"));
  document.dispatchEvent(new Event("omac-mes"));
}

function emTratamento(situacao) {
  return ["veio", "nao_veio", "falta_vir"].includes(situacao);
}

const MARCAS = {
  veio: "m5 12 4.5 4.5L19 7",
  nao_veio: "M6.5 6.5l11 11m0-11l-11 11",
  alta: "M9 7v10m6-10v10",
  finalizado: "M7 20V5h10l-2.5 3.75L17 12.5H7",
};

function marcaDoMes(situacao) {
  const span = texto("span", "", `ag-marca ag-${situacao || "fora"}`);
  if (MARCAS[situacao]) span.innerHTML = `<svg class="ic" aria-hidden="true" viewBox="0 0 24 24"><path d="${MARCAS[situacao]}"/></svg>`;
  return span;
}

function botaoDaSituacao(p, situacao, m) {
  const quando = `${MESES[m.mes - 1]} de ${m.ano}`;
  const dia = situacao === "veio" && p.dia ? ` · ${diaMes(p.dia)}` : "";
  const rotulo = { veio: `Veio${dia}`, nao_veio: "Não veio", falta_vir: "Ainda não veio", alta: "De alta", finalizado: "Finalizado" }[situacao] || "—";
  const classe = { veio: "sit-pago", nao_veio: "sit-nao_pago", falta_vir: "ag-falta", alta: "ag-sit-alta", finalizado: "ag-sit-fim" }[situacao] || "";
  // Depois do mês em que finalizou não há o que marcar.
  const marcavel = situacao !== "finalizado" || p.finalizado_em.startsWith(m.chave);
  const sit = texto(marcavel ? "button" : "span", "", `sit ag-hist-sit ${classe}`);
  if (situacao === "veio") sit.innerHTML = '<svg class="ic" aria-hidden="true"><use href="#i-ok"/></svg>';
  sit.append(rotulo);
  if (!marcavel) return sit;
  sit.type = "button";
  Object.assign(sit.dataset, { acao: "ag-hist-marcar", id: p.id, mes: m.chave });
  sit.setAttribute("aria-pressed", String(situacao === "veio"));
  sit.title = situacao === "veio" ? `Clique para tirar o “veio” de ${quando}` : `Clique para marcar que veio em ${quando}`;
  sit.setAttribute("aria-label", `${p.nome}, ${quando}: ${SITUACAO_NO_MES[situacao]}. ${sit.title}.`);
  return sit;
}

function linhaDoHistorico(p, h) {
  const m = h.meses[h.meses.length - 1];
  const situacao = p.meses[p.meses.length - 1];
  const tr = document.createElement("tr");
  if (p.finalizado_em) tr.className = "ag-hist-fim";
  const th = Object.assign(document.createElement("th"), { scope: "row" });
  const nome = Object.assign(document.createElement("button"), { type: "button", className: "ag-hist-nome", textContent: p.nome });
  nome.dataset.acao = "ag-hist-paciente";
  nome.dataset.id = p.id;
  nome.title = `Ver todos os meses de ${p.nome}`;
  th.append(nome);
  if (p.finalizado_em) th.append(texto("small", `Finalizado em ${dataBR(p.finalizado_em)}`));
  const trilha = texto("div", "", "ag-trilha");
  trilha.setAttribute("role", "img");
  trilha.setAttribute("aria-label", h.meses.map((x, i) => `${MESES[x.mes - 1]}: ${SITUACAO_NO_MES[p.meses[i]]}`).join(", "));
  trilha.append(...p.meses.map((s, i) => {
    const passo = texto("span", marcaDoMes(s), emTratamento(s) ? "ag-em-tratamento" : "");
    passo.title = `${MESES[h.meses[i].mes - 1]} de ${h.meses[i].ano}: ${SITUACAO_NO_MES[s]}`;
    return passo;
  }));
  tr.append(th, celula(botaoDaSituacao(p, situacao, m), "ag-hist-c-sit"), celula(trilha, "ag-hist-c-trilha"));
  return tr;
}

function desenharHistorico() {
  const h = agenda.historico;
  const m = h.meses[h.meses.length - 1];
  const vazio = h.pacientes.length === 0;
  for (const id of ["#ag-hist-caixa", "#ag-hist-resumo", "#ag-hist-legenda", "#ag-hist-dica"]) $(id).hidden = vazio;
  $("#ag-hist-vazio").hidden = !vazio;
  $("#ag-mes").textContent = `${MESES[m.mes - 1]} de ${m.ano}`;

  const doMes = h.pacientes.map((p) => p.meses[p.meses.length - 1]);
  const conta = (s) => doMes.filter((x) => x === s).length;
  const atual = m.chave === h.hoje;
  const faltam = conta(atual ? "falta_vir" : "nao_veio");
  $("#ag-hist-vieram").textContent = String(conta("veio"));
  $("#ag-hist-faltam").textContent = String(faltam);
  $("#ag-hist-faltam-rotulo").replaceChildren(texto("i", "", `marca-cor ${atual ? "cor-receber" : "cor-nao"}`), atual ? "Ainda não vieram" : "Não vieram");
  $("#ag-hist-de-alta").textContent = String(conta("alta"));
  $("#ag-hist-finalizados").textContent = String(h.pacientes.filter((p) => p.finalizado_em).length);
  [conta("veio"), atual ? faltam : 0, atual ? 0 : faltam].forEach((n, i) => {
    const parte = $("#ag-hist-prop").children[i];
    parte.hidden = !n;
    parte.style.flexGrow = n;
  });

  $("#ag-hist-meses").replaceChildren(...h.meses.map((x) => {
    const b = Object.assign(document.createElement("button"), { type: "button", textContent: MESES_CURTOS[x.mes - 1] });
    Object.assign(b.dataset, { acao: "ag-hist-ir", mes: x.chave });
    b.title = `Ver ${MESES[x.mes - 1]} de ${x.ano}`;
    b.setAttribute("aria-label", b.title);
    if (x === m) b.setAttribute("aria-current", "date");
    return b;
  }));

  const visiveis = h.pacientes.filter(agenda.pesquisa.passa);
  if (!visiveis.length && !vazio) return $("#ag-hist-corpo").replaceChildren(linhaSemResultado(3));
  // Quem está em tratamento primeiro; depois quem está de alta e quem já finalizou.
  const ordem = (p) => (p.finalizado_em ? 2 : p.meses[p.meses.length - 1] === "alta" ? 1 : 0);
  visiveis.sort((a, b) => ordem(a) - ordem(b)); // dentro de cada grupo continua por nome
  const foco = document.activeElement.closest(".ag-hist-sit")?.dataset.id;
  $("#ag-hist-corpo").replaceChildren(...visiveis.map((p) => linhaDoHistorico(p, h)));
  if (foco) $(`.ag-hist-sit[data-id="${foco}"]`)?.focus({ preventScroll: true });
  if (agenda.vistoNoHistorico) marcarVisto($(`.ag-hist-sit[data-id="${agenda.vistoNoHistorico}"]`));
  agenda.vistoNoHistorico = "";
}

async function marcarNoHistorico(botao) {
  const veio = botao.getAttribute("aria-pressed") !== "true";
  const { id, mes } = botao.dataset;
  const nome = agenda.historico.pacientes.find((p) => p.id === id).nome;
  if (!(await perguntarMarca(botao, veio, {
    marcar: [`Marcar que ${nome} veio em ${nomeDoMes(mes)}?`, "Marcar que veio"],
    desmarcar: [`Tirar o veio de ${nome} em ${nomeDoMes(mes)}?`, "Tirar o veio"],
  }))) return;
  const r = await api().tratamentos_marcar_atendido(id, mes, veio);
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  if (veio) {
    agenda.vistoNoHistorico = id;
    avisarFeito(`${nome}: veio em ${nomeDoMes(mes)}.`,
      async () => aplicarAgenda(await api().tratamentos_marcar_atendido(id, mes, false)));
  }
  aplicarAgenda(r); // já recarrega o histórico, que está aberto
}

async function abrirHistoricoDoPaciente(id) {
  const r = await api().tratamentos_historico_paciente(id);
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  $("#ag-hist-titulo").textContent = `Histórico de ${r.nome}`;
  $("#ag-hist-conta").textContent = r.esperados
    ? `Veio em ${r.veio} de ${r.esperados} ${r.esperados === 1 ? "mês" : "meses"}.`
    : "Ainda não há meses completos no histórico.";
  if (r.finalizado_em) $("#ag-hist-conta").append(` Finalizado em ${dataBR(r.finalizado_em)}.`);
  $("#ag-hist-lista").replaceChildren(...r.meses.map((m) => {
    const li = document.createElement("li");
    if (emTratamento(m.situacao)) li.className = "ag-em-tratamento";
    li.append(marcaDoMes(m.situacao),
      Object.assign(document.createElement("span"), { textContent: `${MESES[m.mes - 1]} de ${m.ano}` }),
      Object.assign(document.createElement("span"), {
        className: "ag-hist-texto",
        // Quem veio mostra o dia (quando se sabe: um mês marcado depois fica só "veio").
        textContent: m.situacao === "veio" && m.dia ? `veio em ${dataBR(m.dia)}` : SITUACAO_NO_MES[m.situacao],
      }));
    return li;
  }));
  $("#ag-hist-paciente").showModal();
}

async function voltarAoTratamento(alvo) {
  const p = pacienteAgenda(alvo);
  const r = await api().tratamentos_voltar_ao_tratamento(p.id);
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  aplicarAgenda(r);
  mostrarToast(`${p.nome} voltou para Em tratamento.`);
}

/* ---------- Mensagem ---------- */

async function abrirMensagem(id) {
  const r = await prepararJanela(api().tratamentos_preparar_mensagens(id));
  if (!r) return;
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  // Para quem vai: o próprio paciente ou um responsável. Começa na última escolha.
  abrirJanelaMensagem({
    titulo: (d) => (d.papel ? `Mensagem para ${d.nome} (${d.papel} de ${r.nome})` : `Mensagem para ${r.nome}`),
    destinos: r.destinos,
    escolhido: r.escolhido,
    rotuloDestino: (d) => (d.papel ? `${d.nome} (${d.papel})` : `${d.nome} (paciente)`),
    // Quem já foi agendado ou atendido neste mês tem duas manutenções: a deste mês e a do seguinte.
    tipos: r.tipos,
    tipo: r.tipo,
    texto: (d, tipo) => d.mensagens[tipo],
    // Sem chave Pix não há cobrança para mandar.
    falta: (d, tipo) => (d && d.mensagens[tipo] === ""
      ? { texto: "Para cobrar, preencha a chave Pix nas Configurações.", botao: "Abrir Configurações", acao: abrirChavePix }
      : null),
    enviar: ({ destino, telefone, texto }) => api().tratamentos_enviar(r.id, destino.contato_id, telefone, texto),
    aoEnviar: aplicarAgenda,
    registro: (d, tipo) => ({ tipo: r.chaves[tipo], paciente_id: r.contato_id }),
  });
}

function abrirChavePix() {
  irPara("config", "cfg-pix");
}

/* ---------- Widget do Início ---------- */

registrarWidget("tratamentos", {
  icone: "i-agenda",
  desenhar(corpo, o) {
    if (!o.ativos) {
      corpo.append(texto("p", "Nenhum paciente em tratamento.", "dica"), rodape(botaoIr("Abrir tratamentos", "tratamentos")));
      return;
    }
    // As mesmas três partes e a mesma barra da tela Tratamentos.
    const so = Math.max(0, o.agendados - o.atendidos);
    const partes = [["cor-pago", o.atendidos, "Atendidos"], ["cor-receber", so, "Agendados"], ["cor-nao", o.ativos - o.atendidos - so, "Faltam"]];
    const barra = texto("div", "", "prop");
    const numerosDoMes = texto("div", "", "ini-partes");
    barra.setAttribute("aria-hidden", "true");
    for (const [cor, n, nome] of partes) {
      const parte = texto("i", "", cor);
      parte.style.flexGrow = n;
      parte.hidden = !n;
      barra.append(parte);
      const p = texto("p", "", cor);
      p.append(texto("b", String(n)), Object.assign(document.createElement("i"), { className: "marca-cor" }), nome);
      numerosDoMes.append(p);
    }
    corpo.append(numerosDoMes, barra);
    const linhas = [];
    if (o.altas_terminadas) linhas.push(plural(o.altas_terminadas, "alta temporária já terminou", "altas temporárias já terminaram"));
    for (const a of o.altas_acabando) linhas.push(`Alta de ${a.nome} acaba em ${dataBR(a.alta_fim).slice(0, 5)}`);
    if (linhas.length) {
      const ul = Object.assign(document.createElement("ul"), { className: "ini-lista ini-lista-aviso" });
      ul.append(...linhas.map((l) => texto("li", l)));
      corpo.append(ul);
    }
    corpo.append(rodape(botaoIr("Abrir tratamentos", "tratamentos", "ativos"), botaoIr("Histórico", "tratamentos", "historico")));
  },
});

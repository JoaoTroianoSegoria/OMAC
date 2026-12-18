"use strict";

/* Ficha do paciente (1.15.0): clicar no nome em Atendimentos ou Tratamentos.
 * Mostra os dados, os responsáveis e dependentes (cada um abre a ficha dele, com "voltar") e um
 * resumo: tratamento, últimos atendimentos e notas. Só mostra: o Editar abre a janela de contato.
 * Os dados vêm de contatos_ficha (omac/contatos/ficha.py). */

const fichaPaciente = { pilha: [], atual: null, pedido: 0 };

Object.assign(acoes, {
  "ficha-abrir": (alvo) => abrirFicha(alvo.dataset.contato),
  "ficha-vinculo": (alvo) => abrirFicha(alvo.dataset.contato, { empilhar: true }),
  "ficha-voltar": () => {
    const anterior = fichaPaciente.pilha.pop();
    if (anterior) abrirFicha(anterior, { voltando: true });
  },
  "ficha-editar": () => editarDaFicha(),
  "ficha-fechar": () => $("#ficha").close(),
  "ficha-mais": verMaisDaFicha,
  "ficha-nota": (alvo) => abrirNotaDaFicha(alvo.dataset.arquivo),
});

/* O nome do paciente numa tabela, como botão que abre a ficha. */
function nomeComFicha(nome, contatoId, classe = "") {
  if (!contatoId || nome === "(contato apagado)") return texto("span", nome, classe);
  const b = Object.assign(document.createElement("button"), { type: "button", className: `ficha-nome ${classe}`.trim(), textContent: nome });
  b.dataset.acao = "ficha-abrir";
  b.dataset.contato = contatoId;
  b.title = `Ver a ficha de ${nome}`;
  return b;
}

async function abrirFicha(contatoId, { empilhar = false, voltando = false } = {}) {
  const pedido = ++fichaPaciente.pedido;
  const aberta = $("#ficha").open;
  const r = await api().contatos_ficha(contatoId);
  if (pedido !== fichaPaciente.pedido || (aberta && !$("#ficha").open)) return;
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  if (empilhar && fichaPaciente.atual) fichaPaciente.pilha.push(fichaPaciente.atual.id);
  if (!empilhar && !voltando) fichaPaciente.pilha = [];
  fichaPaciente.atual = r;
  desenharFichaDoPaciente(r);
  const janela = $("#ficha");
  if (!janela.open) janela.showModal();
  $("#ficha-corpo").scrollTop = 0;
}

function inicialDe(nome) {
  const partes = nome.trim().split(/\s+/);
  return (partes[0].slice(0, 1) + (partes.length > 1 ? partes.at(-1)[0] : "")).toUpperCase();
}

function desenharFichaDoPaciente(f) {
  $("#ficha-inicial").textContent = inicialDe(f.nome);
  $("#ficha-titulo").textContent = f.nome;
  $("#ficha-sub").textContent = f.idade != null ? ` (${plural(f.idade, "ano", "anos")})` : "";
  $("#ficha-sub").hidden = f.idade == null;
  const voltar = $("#ficha-voltar");
  const anterior = fichaPaciente.pilha.length > 0;
  voltar.hidden = !anterior;

  $("#ficha-dados").replaceChildren(...dadosDaPessoa(f));
  $("#ficha-vinculos-bloco").hidden = f.vinculos.length === 0;
  $("#ficha-vinculos").replaceChildren(...f.vinculos.map(cartaoDoVinculo));
  desenharTratamentoDaFicha(f.tratamento);
  desenharAtendimentosDaFicha(f.atendimentos);
  desenharNotasDaFicha(f.notas);
  desenharMensagensDaFicha(f.mensagens || []);
}

/* 1.18.0: as últimas mensagens do histórico (que a pessoa recebeu ou que eram sobre ela). */
function desenharMensagensDaFicha(lista, aberta = false) {
  const linhas = linhasDoHistorico(lista, { comData: false, daFicha: fichaPaciente.atual.id });
  for (const li of linhas) li.querySelector("summary").append(situacaoDaFicha("Enviada", "pago"));
  preencherBloco("mensagens", linhas, lista.length, "Nenhuma mensagem no histórico.", aberta);
  $("#ficha-mensagens-todas").hidden = !lista.length;
}

function dadosDaPessoa(p) {
  return [
    p.telefone ? telefoneBR(p.telefone) : texto("span", "sem telefone", "ficha-falta"),
    p.cpf ? ` · CPF ${p.cpf}` : " · sem CPF",
    p.nascimento ? ` · nasceu em ${dataBR(p.nascimento)}` : " · sem data de nascimento",
  ];
}

function cartaoDoVinculo(v) {
  const b = Object.assign(document.createElement("button"), { type: "button", className: "ficha-vinculo" });
  b.dataset.acao = "ficha-vinculo";
  b.dataset.contato = v.id;
  b.title = `Ver a ficha de ${v.nome}`;
  const topo = texto("span", "", "ficha-vinculo-topo");
  topo.append(texto("strong", v.nome), texto("span", v.relacao, "ficha-suave"));
  const detalhes = [
    v.telefone ? telefoneBR(v.telefone) : "sem telefone",
    v.cpf ? `CPF ${v.cpf}` : "sem CPF",
    v.nascimento ? `nasceu em ${dataBR(v.nascimento)}${v.idade != null ? ` (${v.idade} ${v.idade === 1 ? "ano" : "anos"})` : ""}` : "",
  ].filter(Boolean);
  const inicial = texto("span", inicialDe(v.nome), "ficha-inicial");
  inicial.setAttribute("aria-hidden", "true");
  const pessoa = texto("span", topo);
  pessoa.append(texto("span", detalhes.join(" · "), "ficha-vinculo-detalhe"));
  b.append(inicial, pessoa);
  return b;
}

function desenharTratamentoDaFicha(t) {
  $("#ficha-tratamento-bloco").hidden = !t;
  if (!t) return;
  const partes = [texto("strong", t.situacao)];
  if (t.mes) partes.push(` · ${t.mes}`);
  const linhas = [texto("p", "")];
  linhas[0].append(...partes);
  const mais = [];
  if (t.valor_centavos != null) mais.push(["manutenção de ", dinheiro(t.valor_centavos)]);
  if (t.esperados) mais.push([`veio em ${t.veio} de ${t.esperados} ${t.esperados === 1 ? "mês" : "meses"}`]);
  if (t.proxima_consulta) mais.push([`próxima consulta em ${dataBR(t.proxima_consulta)}`]);
  if (mais.length) linhas.push(frase("p", "ficha-suave", mais));
  $("#ficha-tratamento").replaceChildren(...linhas);
}

function situacaoDaFicha(rotulo, classe) {
  return texto("span", rotulo, `ficha-situacao ficha-pg-${classe}`);
}

function preencherBloco(nome, linhas, total, resumo, aberta) {
  const lista = $(`#ficha-${nome}`);
  const cab = $(`#ficha-${nome}-resumo`);
  cab.replaceChildren(resumo);
  cab.hidden = !resumo;
  lista.closest("section").querySelector("h3").hidden = !linhas.length;
  lista.hidden = !linhas.length;
  lista.replaceChildren(...(aberta ? linhas : linhas.slice(0, 5)));
  const mais = lista.nextElementSibling;
  mais.hidden = total <= 5;
  mais.disabled = false;
  mais.textContent = aberta ? "Ver menos" : "Ver mais";
  mais.setAttribute("aria-expanded", String(aberta));
}

function desenharAtendimentosDaFicha(a, aberta = false) {
  const pago = a.pago_centavos, receber = a.a_receber_centavos;
  $("#ficha-totais").hidden = !a.qtd && !fichaPaciente.atual.notas?.qtd;
  $("#ficha-pago").replaceChildren(dinheiro(pago));
  $("#ficha-receber").replaceChildren(dinheiro(receber));
  $("#ficha-totais .prop").hidden = !pago && !receber;
  $$("#ficha-totais .prop i").forEach((barra, i) => {
    barra.style.flexGrow = i ? receber : pago;
    barra.hidden = !(i ? receber : pago);
  });
  const linhas = a.ultimos.map((x) => {
    const li = texto("li", "", "ficha-item");
    const titulo = [x.tratamento || "Atendimento", x.lista].filter(Boolean).join(" · ");
    li.append(
      texto("span", dataBR(x.data), "ficha-item-data"),
      texto("span", titulo),
      texto("span", x.valor_centavos == null ? "sem valor" : dinheiro(x.valor_centavos), "ficha-item-valor"),
      situacaoDaFicha(x.pagamento, x.situacao),
    );
    return li;
  });
  preencherBloco("atendimentos", linhas, a.qtd,
    a.qtd ? plural(a.qtd, "atendimento", "atendimentos") : "Nenhum atendimento na ficha.", aberta);
}

function desenharNotasDaFicha(n, aberta = false) {
  const linhas = (n?.ultimas || []).map((x) => {
    const li = texto("li", "", `ficha-item${x.cancelada ? " ficha-cancelada" : ""}`);
    const b = Object.assign(document.createElement("button"), { type: "button", className: "ficha-nota", textContent: `Nº ${x.numero}` });
    b.dataset.acao = "ficha-nota";
    b.dataset.arquivo = x.arquivo;
    b.title = "Abrir o PDF da nota";
    const nome = texto("span", b);
    if (x.de) nome.append(` de ${x.de} (como responsável)`);
    li.append(
      texto("span", dataBR(x.competencia), "ficha-item-data"), nome,
      texto("span", dinheiro(x.valor_centavos), "ficha-item-valor"),
      x.cancelada ? situacaoDaFicha("Cancelada", "nao_pago") : situacaoDaFicha("Emitida", "pago"),
    );
    return li;
  });
  const resumo = !n ? "Abra o Relatório mensal para ler as notas."
    : !linhas.length ? "Nenhuma nota na pasta."
    : frase("span", "", [[plural(n.qtd, "nota", "notas")], [dinheiro(n.total_centavos)]]);
  if (n?.parcial) resumo.append(` · Mostrando ${linhas.length}. A busca por nome pode omitir notas vinculadas só pelo CPF.`);
  preencherBloco("notas", linhas, n?.parcial ? linhas.length : n?.qtd || 0, resumo, aberta);
}

// contatos_ficha traz só cinco linhas. A consulta completa só roda a pedido.
async function verMaisDaFicha(botao) {
  const f = fichaPaciente.atual;
  const bloco = botao.getAttribute("aria-controls");
  const abrir = botao.getAttribute("aria-expanded") !== "true";
  const atual = () => fichaPaciente.atual === f && $("#ficha").open;
  botao.disabled = true;
  botao.textContent = "Carregando…";
  try {
    if (bloco === "ficha-mensagens") {
      if (abrir && !f.historico) {
        const r = await api().mensagens_historico({ pessoa: f.id });
        if (!atual()) return;
        if (r.erro) throw new Error(r.erro);
        f.historico = r.itens;
      }
      desenharMensagensDaFicha(f.historico || f.mensagens, abrir);
    } else if (bloco === "ficha-atendimentos") {
      const a = f.atendimentos;
      if (abrir && a.ultimos.length < a.qtd) {
        const todos = await atendimentosDaPessoa(f, atual);
        if (!atual()) return;
        if (todos.length !== a.qtd) throw new Error("Os atendimentos mudaram. Reabra a ficha.");
        a.ultimos = todos;
      }
      desenharAtendimentosDaFicha(a, abrir);
    } else {
      const n = f.notas;
      if (abrir && n.ultimas.length < n.qtd && !n.parcial) {
        const todas = await notasDaPessoa(f);
        if (!atual()) return;
        n.ultimas = todas;
        n.parcial = todas.length < n.qtd;
      }
      desenharNotasDaFicha(n, abrir);
    }
    if (abrir) {
      const primeiraNova = document.getElementById(bloco).children[5];
      if (primeiraNova) {
        primeiraNova.tabIndex = -1;
        primeiraNova.focus({ preventScroll: true });
        primeiraNova.scrollIntoView({ block: "nearest" });
      }
    } else botao.focus();
  } catch (erro) {
    if (!atual()) return;
    botao.disabled = false;
    botao.textContent = "Ver mais";
    mostrarToast(erro.message, { erro: true });
  }
}

async function atendimentosDaPessoa(f, atual) {
  const [ano, mes] = f.atendimentos.ultimos[0].data.split("-").map(Number);
  const primeira = await api().atendimentos_listar(ano, mes, "");
  if (primeira.erro) throw new Error(primeira.erro);
  const todos = [];
  const nomes = { pago: "Pago", aguardando: "A receber", nao_pago: "Não pago" };
  for (const lista of primeira.listas) {
    if (!lista.total || !atual()) continue;
    const base = lista.id === primeira.lista_id ? primeira : await api().atendimentos_listar(ano, mes, lista.id);
    if (base.erro) throw new Error(base.erro);
    for (const [a, m] of [...base.meses].reverse()) {
      if (!atual()) return [];
      const r = a === ano && m === mes ? base : await api().atendimentos_listar(a, m, lista.id);
      if (r.erro) throw new Error(r.erro);
      for (const x of r.atendimentos) {
        if (x.contato_id === f.id) todos.push({ ...x, pagamento: nomes[x.situacao], lista: primeira.listas.length > 1 ? lista.nome : "" });
      }
      if (todos.length === f.atendimentos.qtd) return todos.sort((x, y) => y.data.localeCompare(x.data));
    }
  }
  return todos;
}

// Mesma regra de sobrenomes de texto.mesma_pessoa. A pesquisa não expõe o CPF do PDF.
async function notasDaPessoa(f) {
  const nome = normalizarNome(f.nome).split(" ");
  const corresponde = (s) => {
    const outro = normalizarNome(s).split(" ");
    const [menor, maior] = nome.length <= outro.length ? [nome, outro] : [outro, nome];
    return menor[0] === maior[0] && (menor.length > 1 || maior.length === 1) && menor.every((p) => maior.includes(p));
  };
  const r = await api().notas_pesquisar(nome[0], "ano", 0, 0);
  if (r.erro) throw new Error(r.erro);
  const achadas = new Map(f.notas.ultimas.map((x) => [x.arquivo, x]));
  for (const x of r.notas) {
    if (achadas.has(x.arquivo)) continue;
    if (corresponde(x.paciente)) achadas.set(x.arquivo, x);
    else if (x.dependente && corresponde(x.responsavel)) achadas.set(x.arquivo, { ...x, de: x.paciente });
  }
  const todas = [...achadas.values()].sort((x, y) => y.competencia.localeCompare(x.competencia) || y.numero - x.numero);
  if (todas.length > f.notas.qtd || (todas.length === f.notas.qtd
    && todas.reduce((soma, n) => soma + n.valor_centavos, 0) !== f.notas.total_centavos)) {
    throw new Error("As notas mudaram. Reabra a ficha.");
  }
  return todas;
}

/* Partes (cada uma uma lista de textos e elementos, como o valor com o olho) separadas por " · ". */
function frase(tag, classe, partes) {
  const el = texto(tag, "", classe);
  partes.forEach((parte, i) => el.append(...(i ? [" · "] : []), ...parte));
  return el;
}

async function abrirNotaDaFicha(arquivo) {
  const r = await api().abrir_nota(arquivo);
  if (r.erro) mostrarToast(r.erro, { erro: true });
}

/* Editar: a janela de contato de sempre. Ao salvar, a ficha volta atualizada e a tela de trás recarrega. */
function editarDaFicha() {
  const id = fichaPaciente.atual?.id;
  if (!id) return;
  $("#ficha").close();
  abrirContatoPorId(id, {
    depoisDeSalvar: () => {
      if (estado.view === "atendimentos") carregarFicha();
      abrirFicha(id, { voltando: true });
    },
  });
}

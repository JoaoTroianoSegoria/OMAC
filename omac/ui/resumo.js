/* OMAC — Resumo do ano: notas, extrato e atendimentos. */
"use strict";

const resumoAno = { ano: new Date().getFullYear(), dados: null, pedido: 0 };

modulos.resumo = {
  aoMostrar: carregarResumo,
  async carregar() {
    // mudarMes também pede uma leitura ao sair para o relatório.
    await Promise.resolve();
    if (estado.view === "resumo") return carregarResumo();
  },
  ligar() {
    const seletor = $("#rs-ano");
    const trocar = (passo) => {
      const opcao = seletor.options[seletor.selectedIndex + passo];
      if (!opcao) return;
      selecionarAno(Number(opcao.value));
      carregarResumo();
    };
    seletor.addEventListener("change", () => trocar(0));
    $("#rs-anterior").addEventListener("click", () => trocar(-1));
    $("#rs-proximo").addEventListener("click", () => trocar(1));
  },
};

function selecionarAno(ano) {
  resumoAno.ano = ano;
  const seletor = $("#rs-ano");
  seletor.value = String(ano);
  $("#rs-anterior").disabled = seletor.selectedIndex <= 0;
  $("#rs-proximo").disabled = seletor.selectedIndex === seletor.options.length - 1;
}

async function carregarResumo() {
  const pedido = ++resumoAno.pedido;
  const r = await api().resumo_ano(resumoAno.ano);
  if (pedido !== resumoAno.pedido) return;
  if (r.erro) {
    if (resumoAno.dados) selecionarAno(resumoAno.dados.ano);
    return mostrarToast(r.erro, { erro: true });
  }
  resumoAno.dados = r;
  desenharSeMudou("resumo", r, desenharResumo);
}

acoes["rs-abrir-mes"] = (botao) => {
  const r = resumoAno.dados;
  if (!r || r.ano !== resumoAno.ano) return;
  // Uma busca do relatório anterior não deve esconder o mês escolhido no gráfico.
  if (pesquisando()) limparPesquisa({ aoNavegar: true });
  mudarMes(r.ano, Number(botao.dataset.mes));
  irPara("relatorio", "notas");
  $("#t-relatorio").focus({ preventScroll: true });
};

const emReais = (centavos) => (centavos == null ? "" : dinheiro(centavos));

function listaDeMeses(numeros) {
  const nomes = numeros.map((m) => MESES[m - 1].toLowerCase());
  return nomes.length > 1 ? `${nomes.slice(0, -1).join(", ")} e ${nomes[nomes.length - 1]}` : nomes[0];
}

function desenharResumo() {
  const r = resumoAno.dados;
  $("#rs-ano").replaceChildren(...r.anos.map((a) => new Option(String(a), String(a))));
  selecionarAno(r.ano);

  const faixa = $("#rs-sem-notas");
  if (!r.notas_lidas) {
    faixa.hidden = false;
    $("#rs-sem-notas-texto").textContent = "Escolha a pasta das notas em Notas fiscais para ver o faturamento.";
  } else if (r.sem_notas.length) {
    faixa.hidden = false;
    // Em 2026 as notas antes de agosto estão no formato antigo, que o OMAC não lê.
    const antigas = r.ano === 2026 && r.sem_notas.every((m) => m < 8) ? " As notas antes de agosto de 2026 estão no formato antigo." : "";
    $("#rs-sem-notas-texto").textContent =
      `Sem notas lidas em ${listaDeMeses(r.sem_notas)} de ${r.ano}. O faturamento desses meses fica em branco.${antigas}`;
  } else {
    faixa.hidden = true;
  }

  $("#rs-total").replaceChildren(emReais(r.faturamento_centavos) || "—");
  $("#rs-media").replaceChildren(emReais(r.media_centavos) || "—");
  $("#rs-media-rotulo").textContent = r.meses_na_media
    ? `Média por mês (${r.meses_na_media} ${r.meses_na_media === 1 ? "mês" : "meses"})` : "Média por mês";
  for (const chave of ["melhor", "pior"]) {
    const mes = r[chave];
    const nome = $("#rs-" + chave);
    nome.textContent = mes ? MESES[mes - 1] : "—";
    const botao = nome.closest("button");
    botao.disabled = !mes;
    botao.dataset.mes = mes || "";
  }
  const c = r.comparacao;
  $("#rs-comparacao").textContent = c
    ? `${MESES[c.mes - 1]} faturou ${Math.abs(c.variacao).toLocaleString("pt-BR")}% ${c.variacao >= 0 ? "a mais" : "a menos"} que ${MESES[c.anterior - 1].toLowerCase()}.`
    : "";

  desenharBarras($("#rs-grafico"), r.meses, { ano: r.ano, destaque: r.melhor });
  const corpo = document.createDocumentFragment();
  for (const grupo of agruparMeses(r.meses)) {
    const m = grupo[0];
    if (semDadosDoMes(m)) {
      const intervalo = grupo.length === 1 ? m.nome : `${m.nome} a ${grupo.at(-1).nome.toLowerCase()}`;
      const td = celula(`${intervalo}: sem dados`, "rs-sem-dados");
      td.colSpan = 7;
      corpo.append(texto("tr", td));
      continue;
    }
    const tr = document.createElement("tr");
    const th = Object.assign(document.createElement("th"), { scope: "row", textContent: m.nome });
    tr.append(th,
      celula(m.notas ? String(m.notas) : "", "c-valor"),
      celula(emReais(m.faturamento_centavos), "c-valor"),
      celula(emReais(m.entradas_centavos), "c-valor"),
      celula(emReais(m.saidas_centavos), "c-valor"),
      celula(emReais(m.recebido_centavos), "c-valor"),
      celula(emReais(m.pendente_centavos), "c-valor"));
    corpo.append(tr);
  }
  $("#rs-corpo").replaceChildren(corpo);
}

function semDadosDoMes(m) {
  return !m.notas && m.faturamento_centavos == null && m.entradas_centavos == null
    && m.saidas_centavos == null && m.recebido_centavos == null && m.pendente_centavos == null;
}

function agruparMeses(meses) {
  const grupos = [];
  for (const m of meses) {
    const ultimo = grupos.at(-1);
    if (ultimo && semDadosDoMes(ultimo[0]) && semDadosDoMes(m)) ultimo.push(m);
    else grupos.push([m]);
  }
  return grupos;
}

/* Uma mesma escala para a linha e as barras. As lacunas não viram entradas de zero. */
function linhaDoBanco(meses, topo) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("aria-hidden", "true");
  const ponto = (m) => ({
    x: `${(m.mes - .5) * 100 / 12}%`, y: `${100 - m.entradas_centavos * 100 / topo}%`,
  });
  let anterior;
  for (const m of meses) {
    if (m.entradas_centavos == null) {
      anterior = null;
      continue;
    }
    const atual = ponto(m);
    if (anterior) {
      const linha = document.createElementNS(svg.namespaceURI, "line");
      linha.setAttribute("x1", anterior.x);
      linha.setAttribute("y1", anterior.y);
      linha.setAttribute("x2", atual.x);
      linha.setAttribute("y2", atual.y);
      svg.append(linha);
    }
    const marca = document.createElementNS(svg.namespaceURI, "circle");
    marca.setAttribute("cx", atual.x);
    marca.setAttribute("cy", atual.y);
    svg.append(marca);
    anterior = atual;
  }
  return svg;
}

function desenharBarras(caixa, meses, { ano, destaque = null, compacto = false } = {}) {
  if (compacto) return desenharBarrasDoInicio(caixa, meses, ano);
  const animar = caixa.dataset.ano !== String(ano) && !semAnimacao();
  caixa.dataset.ano = ano;
  const topo = Math.max(1, ...meses.map((m) => Math.max(m.faturamento_centavos || 0, m.entradas_centavos || 0)));
  const area = texto("div", "", "rs-plot");
  const hoje = new Date();
  for (const m of meses) {
    const valor = m.faturamento_centavos;
    const col = texto("button", "", "rs-mensal");
    col.type = "button";
    col.dataset.acao = "rs-abrir-mes";
    col.dataset.mes = m.mes;
    col.classList.toggle("rs-melhor", m.mes === destaque);
    col.style.setProperty("--altura", `${100 * (valor ?? 0) / topo}%`);
    col.style.setProperty("--centro", (m.mes - .5) / 12);
    const barra = texto("span", "", "rs-volume");
    barra.classList.toggle("rs-sem-notas", valor == null);
    const nome = texto("span", m.nome.slice(0, 3), "rs-sigla");
    nome.setAttribute("aria-hidden", "true");
    const descricao = texto("span", `Abrir relatório de ${m.nome} de ${ano}. `, "so-leitor");
    if (ano === hoje.getFullYear() && m.mes === hoje.getMonth() + 1) {
      descricao.append("Mês em andamento. ");
      col.setAttribute("aria-current", "date");
    }
    descricao.append(valor == null ? "Sem notas lidas." : "Faturamento ");
    if (valor != null) descricao.append(dinheiro(valor));
    if (m.entradas_centavos != null) descricao.append(". Entradas do banco ", dinheiro(m.entradas_centavos));
    const dica = texto("span", emReais(valor) || "Sem notas", "rs-valor");
    dica.setAttribute("aria-hidden", "true");
    col.append(descricao, barra, dica, nome);
    area.append(col);
    if (animar && valor != null) {
      barra.animate([{ transform: "scaleY(0)" }, { transform: "scaleY(1)" }], { duration: 400, easing: "ease-out" });
    }
  }
  const banco = meses.some((m) => m.entradas_centavos != null);
  $("#rs-banco").hidden = !banco;
  if (banco) area.append(linhaDoBanco(meses, topo));
  caixa.replaceChildren(area);
}

function desenharBarrasDoInicio(caixa, meses, ano) {
  const hoje = new Date();
  const maior = Math.max(1, ...meses.map((m) => m.faturamento_centavos || 0));
  const passo = Math.pow(10, Math.floor(Math.log10(maior / 100))) * 100;
  const topo = Math.ceil(maior / passo) * passo;
  const area = texto("div", "", "rs-barras rs-compacto");
  area.setAttribute("role", "list");
  for (const m of meses) {
    const emAndamento = ano === hoje.getFullYear() && m.mes === hoje.getMonth() + 1;
    const col = Object.assign(document.createElement("div"), { className: "rs-coluna" });
    col.setAttribute("role", "listitem");
    const valor = m.faturamento_centavos;
    const descricao = valor == null
      ? `${m.nome}: sem notas lidas`
      : `${m.nome}: ${dinheiroTexto(valor)}${emAndamento ? " (mês em andamento)" : ""}`;
    const barra = Object.assign(document.createElement("div"), { className: "rs-barra" });
    if (valor == null) {
      barra.classList.add("rs-vazia");
    } else {
      barra.style.height = `${Math.max(1.5, (valor / topo) * 100)}%`;
      if (emAndamento) barra.classList.add("rs-andamento");
    }
    col.tabIndex = 0;
    col.setAttribute("aria-label", descricao);
    col.dataset.dica = descricao;
    col.append(Object.assign(document.createElement("div"), { className: "rs-trilho" }));
    col.firstChild.append(barra);
    col.append(Object.assign(document.createElement("span"), {
      className: "rs-mes", textContent: MESES[m.mes - 1].slice(0, 3),
    }));
    area.append(col);
  }
  const dica = Object.assign(document.createElement("div"), { className: "rs-dica", hidden: true });
  dica.setAttribute("role", "tooltip");
  area.append(dica);
  const mostrar = (col) => {
    dica.textContent = col.dataset.dica;
    dica.hidden = false;
    const a = area.getBoundingClientRect();
    const c = col.getBoundingClientRect();
    dica.style.left = `${Math.min(Math.max(0, c.left - a.left + c.width / 2 - dica.offsetWidth / 2), a.width - dica.offsetWidth)}px`;
  };
  area.addEventListener("mouseover", (e) => { const col = e.target.closest(".rs-coluna"); if (col) mostrar(col); });
  area.addEventListener("focusin", (e) => { const col = e.target.closest(".rs-coluna"); if (col) mostrar(col); });
  area.addEventListener("mouseleave", () => { dica.hidden = true; });
  area.addEventListener("focusout", () => { dica.hidden = true; });
  caixa.replaceChildren(area);
}

/* ---------- Widget do Início ---------- */

registrarWidget("resumo", {
  icone: "i-grafico",
  desenhar(corpo, r) {
    if (!r.notas_lidas) {
      corpo.append(texto("p", "Escolha a pasta das notas para ver o faturamento.", "dica"), rodape(botaoIr("Ver resumo do ano", "resumo")));
      return;
    }
    corpo.append(numeros([
      [`Faturamento em ${r.ano}`, r.faturamento_centavos == null ? "—" : dinheiro(r.faturamento_centavos)],
      ["Média por mês", r.media_centavos == null ? "—" : dinheiro(r.media_centavos)],
      ["Melhor mês", r.melhor ? MESES[r.melhor - 1] : "—"],
    ]));
    const grafico = Object.assign(document.createElement("div"), { className: "rs-grafico" });
    desenharBarras(grafico, r.meses, { ano: r.ano, compacto: true });
    corpo.append(grafico, rodape(botaoIr("Ver resumo do ano", "resumo")));
  },
});

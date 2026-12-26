/* OMAC — Relatório mensal: uma tela com as abas Notas fiscais, Extrato bancário e Regras do
 * extrato, um seletor de mês só, e a ilha das notas escolhidas para enviar juntas.
 * As abas em si ficam em notas.js e extrato.js. */
"use strict";

const relatorio = {
  aba: "notas",   // "notas" | "extrato" | "regras"
};

modulos.relatorio = {
  aoMostrar() {
    modulos[moduloDaAba()].aoMostrar();
    desenharIlha();
  },
  carregar() { return modulos[moduloDaAba()].carregar(); },
  aoAplicarConfig(cfg) {
    $('#rel-abas [data-aba="regras"]').hidden = !cfg.pasta_extratos;
    mostrarPastaDoRelatorio();
    $$(".rel-avisos").forEach(ajustarAvisos);
  },
  ligar() {
    for (const faixa of $$(".rel-avisos")) {
      // O núcleo já guarda a escolha de recolher. Lembre também de quem pediu para abrir.
      faixa.querySelector(".faixa-cab").addEventListener("click", () => { faixa.dataset.escolheu = "1"; });
    }
    $("#rel-ilha-lista").addEventListener("toggle", (e) => {
      $(".rel-ilha-info").setAttribute("aria-expanded", String(e.newState === "open"));
    });
  },
  aoSair() { $("#rel-ilha-lista").hidePopover(); },
  antesDeMostrar: mostrarAbaDoRelatorio,
  irParaAba: () => {},
};

const moduloDaAba = () => (relatorio.aba === "notas" ? "notas" : "extrato");

Object.assign(acoes, {
  "rel-aba": (alvo) => { mostrarAbaDoRelatorio(alvo.dataset.aba); modulos.relatorio.aoMostrar(); },
  "rel-atualizar": () => modulos.relatorio.carregar(),
  "rel-tirar": (alvo) => {
    const indice = $$("#rel-ilha-lista button").indexOf(alvo);
    escolherParaEnviar(Number(alvo.dataset.numero), false);
    const botoes = $$("#rel-ilha-lista button");
    (botoes[indice] || botoes.at(-1) || $("#rel-busca")).focus();
  },
  "rel-limpar-selecao": limparSelecao,
  "rel-enviar-lote": abrirLote,
});

function mostrarAbaDoRelatorio(aba) {
  relatorio.aba = aba;
  $$("#rel-abas .escolha").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.aba === aba)));
  $("#rel-notas").hidden = aba !== "notas";
  $("#rel-extrato").hidden = aba !== "extrato";
  $("#ext-regras").hidden = aba !== "regras";
  // Botões, pasta e mês de cada aba. As regras valem para todos os meses.
  mostrarPastaDoRelatorio();
  $("#rel-lidas").hidden = aba !== "notas" || !$("#rel-lidas span").textContent;
  const fora = aba === "notas" && notasEstado.escopo !== "mes";
  $("#sel-mes").disabled = fora;
  $("#sel-ano").disabled = fora;
  desenharIlha();
  document.dispatchEvent(new Event("omac-mes"));
}

function mostrarPastaDoRelatorio() {
  const pasta = relatorio.aba === "notas" ? estado.cfg.pasta_notas : estado.cfg.pasta_extratos;
  const ocultar = relatorio.aba === "regras" || !pasta;
  $("#rel-barra").hidden = ocultar;
  $("#rel-atualizar").hidden = ocultar;
  $$("[data-rel-acao]").forEach((b) => { b.hidden = ocultar || b.dataset.relAcao !== relatorio.aba; });
  $$("[data-rel-pasta]").forEach((c) => { c.hidden = c.dataset.relPasta !== relatorio.aba; });
}

/* ---------- Avisos das duas pastas ---------- */

function ajustarAvisos(faixa) {
  if (faixa.dataset.escolheu) return;
  const lista = faixa.querySelector("ul");
  const recolhida = lista.children.length > 2 || estado.cfg.avisos_recolhidos.includes(faixa.dataset.recolhivel);
  faixa.classList.toggle("recolhida", recolhida);
  lista.hidden = recolhida;
  faixa.querySelector(".faixa-cab").setAttribute("aria-expanded", String(!recolhida));
  faixa.querySelector(".faixa-acao").textContent = recolhida ? "Ver avisos" : "Minimizar";
}

function desenharAvisos(faixa, itens) {
  mostrarQtdAvisos(faixa, itens.length);
  faixa.querySelector("ul").replaceChildren(...itens.map(([origem, motivo, botao]) => {
    const li = document.createElement("li");
    li.append(texto("b", origem), texto("span", motivo));
    if (botao) li.append(botao);
    return li;
  }));
  ajustarAvisos(faixa);
}

/* ---------- Ilha das notas escolhidas ---------- */

function mostrarIlha(mostrar) {
  const ilha = $("#rel-ilha");
  if (!mostrar) $("#rel-ilha-lista").hidePopover();
  if (mostrar === (!ilha.hidden && !ilha.inert)) return;
  ilha.inert = !mostrar;
  const fim = () => {
    ilha.hidden = ilha.inert;
    ilha.inert = false;
  };
  const [movimento] = ilha.getAnimations();
  if (semAnimacao() || estado.view !== "relatorio") {
    movimento?.cancel();
    return fim();
  }
  if (movimento) return movimento.reverse();
  ilha.hidden = false;
  ilha.animate([
    { transform: "translateY(calc(100% + 1rem))", opacity: 0 },
    { transform: "translateY(0)", opacity: 1 },
  ], {
    duration: 300, direction: mostrar ? "normal" : "reverse",
    easing: getComputedStyle(ilha).getPropertyValue("--mola"),
  }).onfinish = fim;
}

function desenharIlha() {
  const escolhidas = [...notasEstado.selecao.values()].sort((a, b) => a.numero - b.numero);
  const mostrar = escolhidas.length > 0 && relatorio.aba === "notas";
  const primaria = !mostrar && $("#notas-vazio").hidden;
  $('#view-relatorio [data-formato="xlsx"]').classList.toggle("btn-primario", primaria);
  for (const b of $$("#notas-vazio .btn:not([data-acao='abrir-pasta'])")) b.classList.toggle("btn-primario", !mostrar);
  mostrarIlha(mostrar);
  if (!mostrar) {
    $("#rel-ilha-lista").replaceChildren();
    return;
  }
  const total = escolhidas.reduce((soma, n) => soma + n.valor_centavos, 0);
  $("#rel-ilha-titulo").textContent = plural(escolhidas.length, "nota", "notas");
  $("#rel-ilha-total").replaceChildren(dinheiro(total));
  $("#rel-ilha-lista").replaceChildren(...escolhidas.map((n) => {
    const li = document.createElement("li");
    li.append(texto("span", `Nº ${n.numero} · ${n.paciente} · `));
    li.lastChild.append(dinheiro(n.valor_centavos));
    li.append(botaoIcone("rel-tirar", "i-fechar", `Tirar a nota ${n.numero} da escolha`, { numero: n.numero }));
    return li;
  }));
}

function limparSelecao() {
  notasEstado.selecao.clear();
  $$("#tabela-corpo .rel-escolher").forEach((c) => {
    c.checked = false;
    c.closest("tr").classList.remove("rel-escolhida");
  });
  marcarCabecalho();
  desenharIlha();
}

/* ---------- Enviar notas (uma ou várias) ----------
 * Pela janela de mensagem (mensagem.js). Uma nota só usa o mesmo caminho: o Python escolhe o
 * contato pelo nome que está na nota, e dá para trocar por outro (mãe, pai...). */

function abrirLote() {
  const numeros = [...notasEstado.selecao.keys()];
  if (numeros.length) abrirEnvioDeNotas(numeros, { daEscolha: true });
}

/* `daEscolha`: veio da ilha (limpa a escolha depois). `umaPorVez`: veio da lista de notas a
 * enviar (oferece a próxima). `seFalhar(erro)`: no lugar do aviso, se não der para preparar. */
async function abrirEnvioDeNotas(numeros, { daEscolha = false, umaPorVez = false, seFalhar = null } = {}) {
  const r = await prepararJanela(api().notas_preparar_lote(numeros));
  if (!r) return;
  if (r.erro) return seFalhar ? seFalhar(r.erro) : mostrarToast(r.erro, { erro: true });
  let lote = r;
  let trocas = 0;  // quantas vezes o contato foi trocado (só a resposta da mais nova vale)
  const uma = r.notas.length === 1;
  const itens = r.notas.map((n) => {
    const li = document.createElement("li");
    li.append(`Nº ${n.numero} · ${n.paciente} · ${dataBR(n.competencia)} · `, dinheiro(n.valor_centavos));
    return li;
  });
  if (!uma) {
    const total = texto("li", "Total: ", "rel-lote-total");
    total.append(dinheiro(r.total_centavos));
    itens.push(total);
  }
  abrirJanelaMensagem({
    titulo: uma ? `Enviar a nota nº ${r.notas[0].numero}` : `Enviar ${r.notas.length} notas juntas`,
    itens,
    busca: {
      contatos: r.contatos,
      valor: r.nome,
      dica: r.outro_tomador
        ? `O arquivo da nota nº ${r.outro_tomador.numero} está no nome de ${r.outro_tomador.responsavel}, mas o PDF é de ${r.outro_tomador.tomador}. Confira a nota e escolha quem recebe.`
        : r.homonimos
        ? "Há pessoas diferentes com esse nome (CPFs diferentes nas notas): escolha o contato certo ou escreva o nome completo."
        : r.mesma_pessoa
        ? "Já escolhi pelo nome que está na nota. Para mandar para outra pessoa, digite outro contato."
        : "As notas são de pessoas diferentes: escolha o contato que vai receber (ou escreva um nome novo).",
      trocar: async (nome, contato) => {
        const vez = ++trocas;
        const novo = await api().notas_preparar_lote(numeros, contato ? contato.id : "", contato ? "" : nome);
        if (vez !== trocas || novo.erro) return { erro: novo.erro || "" };  // a janela mostra o erro (ou ignora a troca velha)
        if (novo.conferencia !== r.conferencia) {  // a lista da janela já não é a mesma
          return { erro: "Os PDFs mudaram na pasta desde que esta janela abriu. Feche e prepare de novo." };
        }
        lote = novo;
        return { destinos: novo.destinos, escolhido: novo.escolhido };
      },
    },
    destinos: r.destinos,
    escolhido: r.escolhido,
    texto: (d) => d.mensagem,
    colar: r.colar_disponivel ? { marcado: r.colar_sozinho } : null,
    botao: uma ? "Copiar o PDF e abrir o WhatsApp" : "Copiar os PDFs e abrir o WhatsApp",
    enviar: async ({ destino, telefone, texto: mensagem, colar }) => {
      const x = await api().notas_enviar_lote(numeros, lote.contato_id, destino.contato_id, destino.nome,
        telefone, mensagem, colar, lote.conferencia);
      if (!x.erro && r.colar_disponivel) estado.cfg.colar_sozinho = colar;
      return x;
    },
    depois: (x) => ({ passo: passoDoEnvio(x), acoes: acoesDepoisDoEnvio(numeros, { daEscolha, umaPorVez, conferencia: r.conferencia }) }),
    // O "Já enviei" das notas também guarda no histórico (1.18.0).
    registro: (d, tipo, x) => ({ tipo: numeros.length === 1 ? "nota" : "notas", paciente_id: x.contato_id, contato_id: x.destino_id }),
  });
}

function passoDoEnvio(x) {
  const pdfs = x.qtd === 1 ? "o PDF" : `os ${x.qtd} PDFs`;
  if (x.colando) return `Abri a conversa. Quando ela aparecer, o OMAC cola ${pdfs} sozinho: confira e aperte Enter. Depois volte aqui.`;
  if (x.pdf_copiado) return `Na conversa, aperte Ctrl + V para colar ${pdfs} de uma vez e envie. Depois volte aqui.`;
  return `Abri a pasta das notas: arraste ${pdfs} para a conversa e envie. Depois volte aqui.`;
}

const outrasParaEnviar = (numeros) => whats.notas.filter((n) => !numeros.includes(n.numero));

function acoesDepoisDoEnvio(numeros, { daEscolha, umaPorVez, conferencia }) {
  const proxima = umaPorVez && outrasParaEnviar(numeros).length > 0;
  const acoesDaJanela = [
    { rotulo: "Agora não", acao: () => $("#msg").close() },
    {
      rotulo: numeros.length === 1 ? "Já enviei, marcar como enviada" : `Já enviei, marcar as ${numeros.length} como enviadas`,
      acao: () => marcarNotasEnviadas(numeros, { daEscolha, conferencia }),
      primario: !proxima,
    },
  ];
  if (proxima) {
    acoesDaJanela.push({ rotulo: "Já enviei, próxima nota", acao: () => marcarNotasEnviadas(numeros, { proxima: true, conferencia }), primario: true });
  }
  return acoesDaJanela;
}

async function marcarNotasEnviadas(numeros, { daEscolha = false, proxima = false, conferencia }) {
  const op = janelaMsg.op;
  const r = await api().notas_marcar_enviadas(numeros, true, conferencia);
  if (r.erro) return erroDaJanela(op, r.erro);
  const registro = await registrarEnvioDaJanela(op);
  if (registro) document.dispatchEvent(new CustomEvent("omac-historico-mudou"));
  numeros.forEach((n) => { notasEstado.enviadas.add(n); whats.enviadasAgora.add(n); });
  if (daEscolha) limparSelecao();
  if (notasEstado.dados) desenharNotas();
  // Sem a lista nova, não oferece a próxima: poderia ser esta mesma, que já foi.
  const atualizou = await carregarAEnviar();
  if (registro === false) {  // na janela, o mesmo botão tenta de novo
    return erroDaJanela(op, `${numeros.length === 1 ? "A nota foi marcada" : "As notas foram marcadas"} como enviada${numeros.length === 1 ? "" : "s"}, mas não consegui guardar no histórico de mensagens.`);
  }
  const naJanela = janelaAtual(op);  // fechou ou abriu outra enquanto gravava: não mexe nela
  if (naJanela && proxima && atualizou && whats.notas.length) {
    return abrirEnvioDeNotas([whats.notas[0].numero], {
      umaPorVez: true,
      seFalhar: (erro) => {  // esta já foi: fecha, para não sobrar o "Já enviei" dela
        $("#msg").close();
        mostrarToast(`Nota marcada como enviada. A próxima não abriu: ${erro}`, { erro: true });
      },
    });
  }
  if (naJanela) $("#msg").close();
  mostrarToast(numeros.length === 1 ? "Nota marcada como enviada." : `${numeros.length} notas marcadas como enviadas.`, {
    acoes: [["Desfazer", async () => {
      await api().notas_marcar_enviadas(numeros, false);
      if (registro) await api().mensagens_desfazer_registro(registro.id);
      numeros.forEach((n) => { notasEstado.enviadas.delete(n); whats.enviadasAgora.delete(n); });
      if (notasEstado.dados) desenharNotas();
      carregarAEnviar();
    }]],
  });
}

/* Resposta da tentativa de colar sozinho (vem do Python). */
window.omacColagem = (colou) => {
  mostrarToast(colou
    ? "Colei os PDFs na conversa. Confira e aperte Enter no WhatsApp."
    : "Não consegui colar sozinho. Na conversa, aperte Ctrl + V.");
};

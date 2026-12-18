/* OMAC — Lembretes → Mensagens (1.18.0): mandar uma mensagem para uma ou várias pessoas, e o
 * histórico de tudo o que foi enviado pelo WhatsApp (em qualquer tela).
 *
 * Nova mensagem: escolhe o tópico (pedir avaliação, agendar, confirmar, retorno ou livre), as
 * pessoas e, se quiser, muda o texto só para este envio (as duas versões, paciente e
 * responsável). A prévia mostra como fica para cada pessoa escolhida. Enviar abre a janela de
 * mensagem de sempre (mensagem.js), uma pessoa por vez: "Enviei, próxima" guarda no histórico.
 * Os textos e o histórico vêm do Python (omac/mensagens/).
 */
"use strict";

const mn = {
  carregado: false,
  pedido: 0,
  pedidoPrevia: 0,
  pedidoHistorico: 0,
  topicos: [],
  contatos: [],
  tipo: "avaliacao",
  versao: "paciente",
  rascunhos: {}, // {tipo: {versao: texto}}: só o que foi mudado nesta vez
  pessoas: [], // [{id, nome}] na ordem em que foram escolhidas
  previaDe: "", // id da pessoa da prévia
  filtros: { de: "", ate: "", pessoa: "", tipo: "" },
  fila: [], // envio: quem ainda falta
  enviados: 0,
};

Object.assign(acoes, {
  "mn-topico": (alvo) => escolherTopicoMn(alvo.dataset.tipo),
  "mn-versao": (alvo) => escolherVersaoMn(alvo.dataset.versao),
  "mn-tirar": (alvo) => tirarPessoaMn(alvo.dataset.id),
  "mn-restaurar": () => {
    delete mn.rascunhos[mn.tipo];
    mostrarTextoMn();
  },
  "mn-limpar-filtros": () => {
    mn.filtros = { de: "", ate: "", pessoa: "", tipo: "" };
    carregarHistoricoMn();
  },
  "ficha-mensagens-todas": () => {
    const id = fichaPaciente.atual?.id;
    $("#ficha").close();
    verHistoricoDe(id);
  },
});

omacQuandoPronto(() => {
  $("#form-mn").addEventListener("submit", (e) => { e.preventDefault(); enviarMn(); });
  $("#mn-versoes").addEventListener("keydown", (e) => {
    if (!["ArrowLeft", "ArrowRight"].includes(e.key)) return;
    e.preventDefault();
    escolherVersaoMn(mn.versao === "paciente" ? "responsavel" : "paciente");
    $(`#mn-aba-${mn.versao}`).focus();
  });
  $("#mn-pessoa").addEventListener("change", adicionarPessoaMn);
  $("#mn-pessoa").addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); adicionarPessoaMn(); }
  });
  $("#mn-texto").addEventListener("input", () => {
    (mn.rascunhos[mn.tipo] ||= {})[mn.versao] = $("#mn-texto").value;
    marcarVersoesMn();
    agendarPreviaMn();
  });
  $("#mn-previa-quem").addEventListener("change", () => {
    mn.previaDe = $("#mn-previa-quem").value;
    mostrarPreviaMn(true);
  });
  for (const [id, chave] of [["#mn-f-de", "de"], ["#mn-f-ate", "ate"], ["#mn-f-pessoa", "pessoa"], ["#mn-f-tipo", "tipo"]]) {
    $(id).addEventListener("change", () => {
      mn.filtros[chave] = $(id).value;
      carregarHistoricoMn();
    });
  }
  document.addEventListener("omac-historico-mudou", () => { if (mn.carregado) carregarHistoricoMn(); });
});

/* Chamado ao abrir a aba. */
async function carregarMensagens() {
  const pedido = ++mn.pedido;
  const r = await api().mensagens_avulsas();
  if (pedido !== mn.pedido) return;
  if (r.erro && !mn.carregado) return mostrarToast(r.erro, { erro: true });
  if (!r.erro) {
    Object.assign(mn, { topicos: r.topicos, contatos: r.contatos, carregado: true });
    desenharTopicosMn();
  }
  $("#mn-contatos").replaceChildren(...mn.contatos.map((c) => new Option(c.nome)));
  escolherTopicoMn(mn.tipo);
  carregarHistoricoMn();
}

/* Da ficha do paciente: abre o histórico já filtrado pela pessoa. */
function verHistoricoDe(contatoId) {
  mn.filtros = { de: "", ate: "", pessoa: contatoId || "", tipo: "" };
  irPara("lembretes", "mensagens");
}

/* ---------- Nova mensagem ---------- */

const topicoMn = () => mn.topicos.find((t) => t.tipo === mn.tipo) || mn.topicos[0];

const rotulosMn = {
  "nome-do-paciente": "nome do paciente",
  "primeiro-nome-do-paciente": "primeiro nome do paciente",
  "nome-do-responsavel": "nome de quem recebe",
  "primeiro-nome-do-responsavel": "primeiro nome de quem recebe",
  "mes-atual": "mês atual",
  "mes-seguinte": "mês seguinte",
  "dia-da-consulta": "dia da consulta",
  assinatura: "assinatura",
};

function desenharTopicosMn() {
  $("#mn-topicos").replaceChildren(...mn.topicos.map((t) => {
    const b = Object.assign(document.createElement("button"), { type: "button", className: "mn-topico", textContent: t.tipo === "livre" ? "Escrever uma mensagem livre" : t.titulo });
    b.dataset.acao = "mn-topico";
    b.dataset.tipo = t.tipo;
    return b;
  }));
}

function escolherTopicoMn(tipo) {
  mn.tipo = tipo;
  const t = topicoMn();
  if (!t) return;
  mn.tipo = t.tipo;
  $$("#mn-topicos .mn-topico").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.tipo === mn.tipo)));
  $("#mn-variaveis").replaceChildren(...t.variaveis.map((v) => {
    const b = Object.assign(document.createElement("button"), { type: "button", className: "btn btn-peq", textContent: rotulosMn[v.nome] || v.descricao });
    b.dataset.acao = "cfg-variavel"; // a mesma de Configurações → Mensagens (põe onde está o cursor)
    b.dataset.variavel = v.nome;
    b.title = `[${v.nome}]`;
    return b;
  }));
  mostrarTextoMn();
}

function escolherVersaoMn(versao) {
  mn.versao = versao;
  mostrarTextoMn();
}

const modeloMn = (versao) => mn.rascunhos[mn.tipo]?.[versao] ?? topicoMn().versoes.find((v) => v.versao === versao).modelo;

function mudadaMn(versao) {
  const r = mn.rascunhos[mn.tipo]?.[versao];
  return r != null && r !== topicoMn().versoes.find((v) => v.versao === versao).modelo;
}

function mostrarTextoMn() {
  const area = $("#mn-texto");
  const valor = modeloMn(mn.versao);
  if (area.value !== valor) area.value = valor;
  marcarVersoesMn();
  mostrarPreviaMn();
}

function marcarVersoesMn() {
  $("#mn-editor").setAttribute("aria-labelledby", `mn-aba-${mn.versao}`);
  for (const v of ["paciente", "responsavel"]) {
    const aba = $(`#mn-aba-${v}`);
    aba.setAttribute("aria-selected", String(v === mn.versao));
    aba.tabIndex = v === mn.versao ? 0 : -1;
    aba.querySelector(".cfg-aba-marca").textContent = mudadaMn(v) ? "mudada só agora" : "";
  }
  $("#mn-restaurar").hidden = !mudadaMn("paciente") && !mudadaMn("responsavel");
}

/* O que foi mudado nesta vez (o resto, o Python pega das Configurações). */
function modelosMn() {
  const r = mn.rascunhos[mn.tipo] || {};
  return Object.fromEntries(Object.entries(r).filter(([v]) => mudadaMn(v)));
}

function adicionarPessoaMn() {
  const nome = $("#mn-pessoa").value.trim();
  if (!nome) return;
  const c = mn.contatos.find((x) => normalizarNome(x.nome) === normalizarNome(nome));
  if (!c) {
    erroMn(`Não achei “${nome}” nos contatos. Escolha um nome da lista (contato novo se cria em Contatos).`);
    return;
  }
  erroMn("");
  $("#mn-pessoa").value = "";
  if (!mn.pessoas.some((p) => p.id === c.id)) mn.pessoas.push(c);
  if (!mn.previaDe) mn.previaDe = c.id;
  desenharPessoasMn();
  mostrarPreviaMn(true);
}

function tirarPessoaMn(id) {
  mn.pessoas = mn.pessoas.filter((p) => p.id !== id);
  if (mn.previaDe === id) mn.previaDe = mn.pessoas[0]?.id || "";
  desenharPessoasMn();
  mostrarPreviaMn();
}

function desenharPessoasMn() {
  $("#mn-pessoas").replaceChildren(...mn.pessoas.map((p) => {
    const li = Object.assign(document.createElement("li"), { className: "rel-chip" });
    const x = botaoIcone("mn-tirar", "i-fechar", `Tirar ${p.nome}`, { id: p.id });
    x.className = "rel-chip-tirar";
    li.append(texto("span", p.nome), x);
    return li;
  }));
  const qtd = mn.pessoas.length;
  $("#mn-enviar").disabled = qtd === 0;
  $("#mn-enviar-texto").textContent = qtd > 1 ? `Enviar para ${qtd} pessoas` : "Enviar";
  $("#mn-previa-quem").replaceChildren(...mn.pessoas.map((p) => new Option(p.nome, p.id, false, p.id === mn.previaDe)));
  $("#mn-previa-quem-campo").hidden = qtd < 2;
}

let mnPreviaTimer = 0;
function agendarPreviaMn() {
  mn.pedidoPrevia++;
  clearTimeout(mnPreviaTimer);
  mnPreviaTimer = setTimeout(() => mostrarPreviaMn(), 250);
}

// Mantém a grafia da mensagem original, inclusive no histórico, respeitando o olho.
function trechoMn(conteudo) {
  const trecho = document.createDocumentFragment();
  const partes = conteudo.split(/(R\$[ \u00a0]*\d+(?:\.\d{3})*(?:,\d{1,2})?)/g);
  partes.forEach((parte, i) => {
    if (i % 2 === 0) trecho.append(parte);
    else {
      const valor = Number(parte.slice(2).replaceAll(".", "").replace(",", "."));
      trecho.append(dinheiro(Math.round(valor * 100), () => parte));
    }
  });
  return trecho;
}

function balaoMn(conteudo) {
  return conteudo.split(/\*([^*\n]+)\*/g).map((parte, i) =>
    i % 2 ? texto("strong", trechoMn(parte)) : trechoMn(parte));
}

/* A prévia é da pessoa escolhida, para quem ela costuma receber (paciente ou responsável).
 * `seguirPessoa`: muda a aba do texto para a versão que essa pessoa recebe. */
async function mostrarPreviaMn(seguirPessoa = false) {
  clearTimeout(mnPreviaTimer);
  const pedido = ++mn.pedidoPrevia;
  const tipo = mn.tipo;
  const rotulo = $("#mn-previa-rotulo");
  if (!mn.previaDe) {
    rotulo.textContent = "Como fica";
    $("#mn-previa").textContent = "Escolha quem vai receber para ver como a mensagem fica.";
    $("#mn-previa").classList.add("dica");
    mostrarAvisoMn("");
    return;
  }
  const r = await api().mensagens_previa_avulsa(tipo, modelosMn(), mn.previaDe, "");
  if (pedido !== mn.pedidoPrevia || tipo !== mn.tipo) return;
  if (r.erro) {
    rotulo.textContent = "Prévia indisponível";
    $("#mn-previa").textContent = r.erro;
    $("#mn-previa").classList.add("dica");
    mostrarAvisoMn("");
    return;
  }
  const d = r.destino;
  const versao = d.papel ? "responsavel" : "paciente";
  if (seguirPessoa && versao !== mn.versao) {
    mn.versao = versao;
    mostrarTextoMn();
    return;
  }
  const pessoa = mn.pessoas.find((p) => p.id === mn.previaDe);
  rotulo.textContent = d.papel ? `${d.nome} (${d.papel} de ${pessoa?.nome || ""})` : d.nome;
  $("#mn-previa").classList.remove("dica");
  $("#mn-previa").replaceChildren(...balaoMn(r.texto));
  const avisos = [];
  if (r.desconhecidas.length) avisos.push(`Não conheço ${r.desconhecidas.map((v) => `[${v}]`).join(", ")}: vai sair do jeito que está escrito. Use os botões para pôr as variáveis certas.`);
  if (r.sem_consulta) avisos.push(`${pessoa?.nome || "Esta pessoa"} não tem o dia da consulta marcado em Tratamentos: a mensagem vai sem o dia.`);
  if (versao !== mn.versao) avisos.push(`Esta pessoa recebe o texto “${versao === "responsavel" ? "Para o responsável" : "Para o paciente"}”.`);
  mostrarAvisoMn(avisos.join(" "));
}

function mostrarAvisoMn(textoAviso) {
  $("#mn-aviso").hidden = !textoAviso;
  $("#mn-aviso-texto").textContent = textoAviso;
}

function erroMn(textoErro) {
  $("#mn-erro").hidden = !textoErro;
  $("#mn-erro").textContent = textoErro;
}

/* ---------- Enviar: uma pessoa por vez, na janela de mensagem ---------- */

function enviarMn() {
  if (!mn.pessoas.length) return;
  mn.fila = mn.pessoas.map((p) => p.id);
  mn.enviados = 0;
  abrirProximaMn();
}

async function abrirProximaMn() {
  const fila = mn.fila;
  const pacienteId = fila.shift();
  if (!pacienteId) return terminarFilaMn();
  const tipo = mn.tipo;
  const modelos = modelosMn();
  const r = await prepararJanela(api().mensagens_preparar_avulsa(tipo, modelos, pacienteId));
  if (!r) return;
  if (r.erro) {
    mostrarToast(r.erro, { erro: true });
    return abrirProximaMn();
  }
  const total = mn.pessoas.length;
  const posicao = total - mn.fila.length;
  const titulo = topicoMn().titulo;
  const contagem = total > 1 ? ` · ${posicao} de ${total}` : "";
  abrirJanelaMensagem({
    titulo: (d) => `${titulo}${contagem}: ${d && d.papel ? `${d.nome} (${d.papel} de ${r.nome})` : r.nome}`,
    destinos: r.destinos,
    escolhido: r.escolhido,
    rotuloDestino: (d) => (d.papel ? `${d.nome} (${d.papel})` : `${d.nome} (paciente)`),
    texto: (d) => d.mensagem,
    enviar: ({ destino, telefone, texto: mensagem }) => api().mensagens_abrir_avulsa(r.id, destino.contato_id, telefone, mensagem),
    registro: () => ({ tipo, paciente_id: r.id }),
    // Fechou no meio da fila (Esc ou "Parar aqui"): para e mostra o que já foi. Só a fila desta janela.
    aoFechar: () => { if (mn.fila === fila) terminarFilaMn(); },
    depois: () => ({
      passo: "A conversa abriu no WhatsApp. Conseguiu enviar?",
      acoes: [
        ...(mn.fila.length ? [{ rotulo: "Parar aqui", acao: () => $("#msg").close() }] : []),
        { rotulo: mn.fila.length ? "Não enviei, próxima" : "Não enviei", acao: () => abrirProximaMn() },
        {
          rotulo: mn.fila.length ? "Enviei, próxima" : "Enviei",
          primario: true,
          acao: async () => {
            const op = janelaMsg.op;
            const registro = await registrarEnvioDaJanela(op);
            if (registro === false) return;
            if (!janelaAtual(op)) return avisarRegistro(registro);  // fechou enquanto guardava: a fila já parou
            if (registro) mn.enviados += 1;
            await abrirProximaMn();
          },
        },
      ],
    }),
  });
}

function terminarFilaMn() {
  mn.fila = [];
  if ($("#msg").open) $("#msg").close();
  const n = mn.enviados;
  mn.enviados = 0;
  carregarHistoricoMn();
  document.dispatchEvent(new CustomEvent("omac-historico-mudou"));
  if (!n) return;
  mostrarToast(n === 1 ? "1 mensagem guardada no histórico." : `${n} mensagens guardadas no histórico.`);
  // Enviou: começa de novo, sem as pessoas (o texto mudado também volta ao das Configurações).
  mn.pessoas = [];
  mn.previaDe = "";
  delete mn.rascunhos[mn.tipo];
  desenharPessoasMn();
  mostrarTextoMn();
}

/* ---------- Histórico ---------- */

async function carregarHistoricoMn() {
  const pedido = ++mn.pedidoHistorico;
  const r = await api().mensagens_historico(mn.filtros);
  if (pedido !== mn.pedidoHistorico) return;
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  preencherFiltroMn("#mn-f-pessoa", r.pessoas.map((p) => [p.id, p.nome]), mn.filtros.pessoa);
  preencherFiltroMn("#mn-f-tipo", r.tipos.map((t) => [t.tipo, t.titulo]), mn.filtros.tipo);
  $("#mn-f-de").value = mn.filtros.de;
  $("#mn-f-ate").value = mn.filtros.ate;
  const filtrando = Object.values(mn.filtros).some(Boolean);
  $("#mn-limpar").hidden = !filtrando;
  $("#mn-hist-resumo").textContent = !r.total ? "Nenhuma mensagem guardada ainda. Ao enviar pelo OMAC, aperte “Enviei” e ela aparece aqui."
    : filtrando ? `${plural(r.itens.length, "mensagem encontrada", "mensagens encontradas")} de ${r.total}.`
      : plural(r.total, "mensagem enviada", "mensagens enviadas");
  $("#mn-hist").replaceChildren(...linhasDoHistorico(r.itens));
}

function preencherFiltroMn(sel, opcoes, valor) {
  const select = $(sel);
  // Filtro de alguém que não está mais no histórico continua aparecendo (para dar para tirar).
  if (valor && !opcoes.some(([v]) => v === valor)) opcoes = [[valor, "(escolhido antes)"], ...opcoes];
  select.replaceChildren(new Option("Todas", ""), ...opcoes.map(([v, t]) => new Option(t, v, false, v === valor)));
  select.value = valor;
}

function diaDoHistorico(data, hoje) {
  if (data === hoje) return "Hoje";
  if (Date.parse(hoje) - Date.parse(data) === 86400000) return "Ontem";
  const [ano, mes, dia] = data.split("-");
  return `${Number(dia)} de ${MESES[mes - 1].toLowerCase()}${ano === hoje.slice(0, 4) ? "" : " de " + ano}`;
}

/* Um dia por grupo; cada mensagem abre e mostra o texto que foi. Usado também na ficha. */
/* `daFicha`: o id da pessoa da ficha (não repete "de Fulano" na ficha do próprio Fulano). */
function linhasDoHistorico(itens, { comData = true, daFicha = "" } = {}) {
  const hoje = hojeISO();
  let dia = "";
  const linhas = [];
  for (const x of itens) {
    if (comData && x.data !== dia) {
      dia = x.data;
      linhas.push(texto("li", diaDoHistorico(x.data, hoje), "mn-dia"));
    }
    const li = texto("li", "", "mn-item");
    const det = document.createElement("details");
    const resumo = document.createElement("summary");
    const de = x.de && x.paciente_id !== daFicha ? ` de ${x.de}` : "";
    const para = x.papel ? `${x.para} (${x.papel}${de})` : x.para;
    resumo.append(
      texto("span", comData ? x.hora : dataBR(x.data), "mn-hora"),
      texto("strong", para, "mn-para"),
      texto("span", x.titulo, "mn-titulo"),
    );
    const mensagem = x.texto || "(sem texto)";
    if (comData) resumo.append(texto("span", trechoMn(mensagem), "mn-inicio"));
    det.append(resumo, texto("p", trechoMn(mensagem), "mn-texto"));
    li.append(det);
    linhas.push(li);
  }
  return linhas;
}

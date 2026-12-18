/* OMAC — a janela de mensagem pelo WhatsApp, a mesma para todas as telas (1.12.0).
 *
 * Antes eram quatro (nota, várias notas, Tratamentos e lembretes), cada uma sabendo uma parte.
 * Agora quem chama diz o que tem, e a janela monta só o que precisa:
 *
 *   abrirJanelaMensagem({
 *     titulo,                 // texto, ou (destino) => texto
 *     itens,                  // [elementos] da lista em cima (notas, contas...), opcional
 *     busca,                  // {contatos, valor, dica, trocar(nome, contato) => Promise<parte nova>}, opcional
 *     destinos, escolhido,    // [{contato_id, nome, papel, telefone, ...}]: quem pode receber
 *     rotuloDestino,          // (destino) => texto do botão, opcional
 *     tipos, tipo,            // [{id, rotulo}]: mensagens diferentes (agendar, cobrar...), opcional
 *     texto,                  // (destino, tipo) => mensagem pronta
 *     falta,                  // (destino, tipo) => {texto, botao, acao} | null: o que falta para mandar
 *     semTelefone,            // true: o telefone vem de outro lugar (lembretes para a Dra.)
 *     colar,                  // {marcado}: a opção "colar os PDFs sozinho", opcional
 *     botao,                  // texto do botão principal
 *     enviar,                 // async ({destino, telefone, texto, tipo, colar}) => resposta do Python
 *     depois,                 // (resposta) => {passo, acoes: [{rotulo, acao, primario}]} | null
 *     aoEnviar,               // (resposta) => ..., quando fecha logo depois de abrir a conversa
 *     registro,               // (destino, tipo, resposta) => {tipo, paciente_id, contato_id?, papel?}: histórico
 *   })
 *
 * Histórico (1.18.0): com `registro`, depois de abrir a conversa a janela pergunta "Conseguiu
 * enviar?". "Enviei" guarda no histórico (Lembretes → Mensagens); "Não enviei" só fecha. Quem usa
 * `depois` (notas, envio em fila) chama registrarEnvioDaJanela() no botão dele de "Já enviei".
 */
"use strict";

const janelaMsg = { op: null, destino: "", tipo: "", nomeBuscado: "", acoesDepois: [], enviado: null };

modulos.mensagem = {
  ligar() {
    $("#form-msg").addEventListener("submit", (e) => { e.preventDefault(); enviarDaJanelaMensagem(); });
    $("#msg-contato").addEventListener("change", trocarContatoDaMensagem);
    // O aviso de que fechou chega um instante depois: se outra já abriu, não é dela (1.21.0).
    $("#msg").addEventListener("close", () => { if (!$("#msg").open) janelaMsg.op = null; });
  },
};

Object.assign(acoes, {
  "msg-destino": (alvo) => escolherDestinoDaMensagem(alvo.dataset.id),
  "msg-tipo": (alvo) => escolherTipoDaMensagem(alvo.dataset.tipo),
  "msg-fechar": () => $("#msg").close(),
  "msg-falta": () => {
    const falta = faltaDaMensagem();
    if (!falta) return;
    $("#msg").close();
    falta.acao();
  },
  "msg-depois": (alvo) => janelaMsg.acoesDepois[Number(alvo.dataset.indice)]?.acao(),
});

function abrirJanelaMensagem(op) {
  janelaMsg.op = op;
  janelaMsg.enviado = null;
  janelaMsg.trocando = false;  // uma troca da janela anterior não vale aqui
  janelaMsg.trocas = (janelaMsg.trocas || 0) + 1;
  janelaMsg.tipo = op.tipo || (op.tipos && op.tipos[0] ? op.tipos[0].id : "");
  janelaMsg.nomeBuscado = op.busca ? op.busca.valor : "";
  $("#msg-itens").replaceChildren(...(op.itens || []));
  $("#msg-itens").hidden = !(op.itens && op.itens.length);
  $("#msg-busca-campo").hidden = !op.busca;
  if (op.busca) {
    $("#msg-contatos").replaceChildren(...op.busca.contatos.map((c) => new Option(c.nome)));
    $("#msg-contato").value = op.busca.valor;
    $("#msg-busca-dica").textContent = op.busca.dica || "";
  }
  $("#msg-tipos").hidden = !(op.tipos && op.tipos.length > 1);
  $("#msg-tipos").replaceChildren(...(op.tipos || []).map((t) => {
    const b = Object.assign(document.createElement("button"), { type: "button", className: "escolha", textContent: t.rotulo });
    b.dataset.acao = "msg-tipo";
    b.dataset.tipo = t.id;
    return b;
  }));
  $("#msg-telefone-campo").hidden = !!op.semTelefone;
  $("#msg-colar-campo").hidden = !op.colar;
  if (op.colar) $("#msg-colar").checked = !!op.colar.marcado;
  $("#msg-enviar-texto").textContent = op.botao || "Abrir o WhatsApp";
  $("#msg-erro").hidden = true;
  $("#msg-passo").hidden = true;
  $("#msg-acoes-1").hidden = false;
  $("#msg-acoes-2").hidden = true;
  desenharDestinosDaMensagem(op.escolhido);
  const janela = $("#msg");
  janela.classList.toggle("modal-largo", !!(op.busca || (op.itens && op.itens.length > 2)));
  if (!janela.open) janela.showModal();
  const d = destinoDaMensagem();
  if (!d && op.busca) $("#msg-contato").focus();
  else if (!op.semTelefone && !$("#msg-telefone").value) $("#msg-telefone").focus();
  else $("#msg-texto").focus();
}

const destinoDaMensagem = () => {
  const { destinos } = janelaMsg.op;
  return destinos.find((d) => d.contato_id === janelaMsg.destino) || destinos[0] || null;
};

const faltaDaMensagem = () => {
  const op = janelaMsg.op;
  const d = destinoDaMensagem();
  return op && op.falta ? op.falta(d, janelaMsg.tipo) : null;
};

function desenharDestinosDaMensagem(escolhido) {
  const op = janelaMsg.op;
  const rotulo = op.rotuloDestino || ((d) => (d.papel ? `${d.nome} (${d.papel})` : d.nome));
  $("#msg-destinos").replaceChildren(...op.destinos.map((d) => {
    const b = Object.assign(document.createElement("button"), { type: "button", className: "escolha", textContent: rotulo(d) });
    b.dataset.acao = "msg-destino";
    b.dataset.id = d.contato_id;
    return b;
  }));
  $("#msg-destinos-campo").hidden = op.destinos.length < 2;
  $("#msg-envio").hidden = op.destinos.length === 0;
  escolherDestinoDaMensagem(escolhido);
}

function escolherDestinoDaMensagem(id) {
  const op = janelaMsg.op;
  janelaMsg.destino = id;
  const d = destinoDaMensagem();
  $$("#msg-destinos .escolha").forEach((b) => b.setAttribute("aria-pressed", String(!!d && b.dataset.id === d.contato_id)));
  $("#msg-titulo").textContent = typeof op.titulo === "function" ? op.titulo(d) : op.titulo;
  $("#msg-telefone").value = d && d.telefone ? telefoneBR(d.telefone) : "";
  escolherTipoDaMensagem(janelaMsg.tipo);
}

function escolherTipoDaMensagem(tipo) {
  const op = janelaMsg.op;
  janelaMsg.tipo = tipo;
  $$("#msg-tipos .escolha").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.tipo === tipo)));
  const d = destinoDaMensagem();
  $("#msg-texto").value = d ? op.texto(d, tipo) : "";
  const falta = faltaDaMensagem();
  $("#msg-falta").hidden = !falta;
  if (falta) {
    $("#msg-falta-texto").textContent = falta.texto;
    $("#msg-falta-botao").textContent = falta.botao;
  }
  $("#msg-texto-campo").hidden = !d || !!falta;
  $("#msg-enviar").disabled = !d || !!falta;
}

/* Outro contato digitado ou escolhido na lista (só nas notas): quem chamou refaz os destinos. */
async function trocarContatoDaMensagem() {
  const op = janelaMsg.op;
  if (!op || !op.busca) return;
  const nome = $("#msg-contato").value.trim();
  // O "change" também vem ao sair do campo: com o mesmo nome, não apaga o telefone digitado.
  if (normalizarNome(nome) === normalizarNome(janelaMsg.nomeBuscado)) return;
  janelaMsg.nomeBuscado = nome;
  // 1.21.0: enquanto troca, nada de enviar para o contato de antes; só a troca mais nova vale.
  const vez = (janelaMsg.trocas = (janelaMsg.trocas || 0) + 1);
  janelaMsg.trocando = true;
  $("#msg-enviar").disabled = true;
  const contato = op.busca.contatos.find((c) => normalizarNome(c.nome) === normalizarNome(nome));
  const parte = await op.busca.trocar(nome, contato || null);
  if (janelaMsg.op !== op || vez !== janelaMsg.trocas) return;
  janelaMsg.trocando = false;
  $("#msg-erro").hidden = true;
  if (parte.erro) erroNaJanelaMensagem(parte.erro);
  Object.assign(op, parte.erro ? { destinos: [], escolhido: "" } : parte);  // deu erro: sem destino até trocar de novo
  desenharDestinosDaMensagem(op.escolhido);
}

async function enviarDaJanelaMensagem() {
  const op = janelaMsg.op;
  const destino = destinoDaMensagem();
  if (!op || !destino || faltaDaMensagem() || janelaMsg.trocando || op.enviando) return;
  $("#msg-erro").hidden = true;
  const colar = op.colar ? $("#msg-colar").checked : false;
  // O que foi mandado fica guardado agora: a janela pode fechar ou virar outra antes da resposta (1.21.0).
  const mensagem = $("#msg-texto").value;
  const tipo = janelaMsg.tipo;
  let r;
  op.enviando = true;
  try {
    r = await op.enviar({ destino, telefone: $("#msg-telefone").value, texto: mensagem, tipo, colar });
  } finally {
    op.enviando = false;
  }
  if (r && r.erro) return erroDaJanela(op, r.erro);
  if (janelaMsg.op !== op) {
    op.aoEnviar?.(r);
    mostrarToast("A conversa abriu no WhatsApp, mas a janela já estava fechada: nada foi marcado como enviado.");
    return;
  }
  janelaMsg.enviado = op.registro ? { ...op.registro(destino, tipo, r || {}), texto: mensagem } : null;
  if (janelaMsg.enviado) {
    janelaMsg.enviado.contato_id ||= destino.contato_id;
    janelaMsg.enviado.papel ??= destino.papel || "";
  }
  const depois = op.depois ? op.depois(r) : op.registro ? confirmarEnvio(op, r) : null;
  if (!depois) {
    $("#msg").close();
    op.aoEnviar?.(r);
    mostrarToast("Conversa aberta no WhatsApp. É só conferir e enviar.");
    return;
  }
  mostrarPassoDaMensagem(depois);
}

/* O passo depois de abrir a conversa: a pessoa conta se enviou (notas: marca como enviada). */
function mostrarPassoDaMensagem(depois) {
  $("#msg-passo-texto").textContent = depois.passo;
  $("#msg-passo").hidden = false;
  $("#msg-acoes-1").hidden = true;
  janelaMsg.acoesDepois = depois.acoes;
  $("#msg-acoes-2").replaceChildren(...depois.acoes.map((a, i) => {
    const b = Object.assign(document.createElement("button"), { type: "button", className: `btn${a.primario ? " btn-primario" : ""}` });
    b.dataset.acao = "msg-depois";
    b.dataset.indice = String(i);
    if (a.primario) b.innerHTML = '<svg class="ic"><use href="#i-ok"/></svg>';
    b.append(Object.assign(document.createElement("span"), { textContent: a.rotulo }));
    return b;
  }));
  $("#msg-acoes-2").hidden = false;
  $("#msg-acoes-2 .btn-primario")?.focus();
}

/* "Conseguiu enviar?" (1.18.0): Enviei guarda no histórico; Não enviei só fecha. */
function confirmarEnvio(op, resposta) {
  let tratado = false;
  const fechar = () => {
    tratado = true;
    $("#msg").close();
    op.aoEnviar?.(resposta);
  };
  // Fechou com Esc ou no X: conta como "Não enviei" (a tela de trás ainda se atualiza).
  $("#msg").addEventListener("close", () => { if (!tratado) op.aoEnviar?.(resposta); }, { once: true });
  return {
    passo: "A conversa abriu no WhatsApp. Conseguiu enviar?",
    acoes: [
      { rotulo: "Não enviei", acao: fechar },
      {
        rotulo: "Enviei",
        primario: true,
        acao: async () => {
          const registro = await registrarEnvioDaJanela();
          if (registro === false) return;
          if (janelaMsg.op === op) fechar();
          avisarRegistro(registro);
        },
      },
    ],
  };
}

/* Guarda no histórico o que acabou de ser enviado pela janela. Devolve o registro, null (nada para
 * guardar) ou false (deu erro, mostrado na janela). */
async function registrarEnvioDaJanela(enviado = janelaMsg.enviado) {
  const op = janelaMsg.op;
  if (!enviado) return null;
  if (janelaMsg.enviado === enviado) janelaMsg.enviado = null;  // dois cliques não guardam duas vezes
  const r = await api().mensagens_registrar(enviado);
  if (r.erro) {
    if (janelaMsg.op === op) janelaMsg.enviado = enviado;
    erroDaJanela(op, r.erro);
    return false;
  }
  return r.registro;
}

function avisarRegistro(registro, texto = "Guardei no histórico de mensagens.") {
  if (!registro) return;
  mostrarToast(texto, {
    acoes: [["Desfazer", async () => {
      await api().mensagens_desfazer_registro(registro.id);
      document.dispatchEvent(new CustomEvent("omac-historico-mudou"));
    }]],
  });
  document.dispatchEvent(new CustomEvent("omac-historico-mudou"));
}

/* Para quem chamou: erro dentro da janela (ex.: ao marcar como enviada). */
/* Erro de algo pedido pela janela `op`: aparece nela; se ela já fechou ou virou outra, num aviso. */
function erroDaJanela(op, texto) {
  if (op && janelaMsg.op === op) erroNaJanelaMensagem(texto);
  else mostrarToast(texto, { erro: true });
}

function erroNaJanelaMensagem(texto) {
  $("#msg-erro").textContent = texto;
  $("#msg-erro").hidden = false;
}

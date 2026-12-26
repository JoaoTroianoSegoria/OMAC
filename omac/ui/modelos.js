/* OMAC — Modelos: documentos que a clínica imprime sempre (atestado, receita, termo…). */
"use strict";

const modelosEstado = {
  lista: [],
  pesquisa: null, // criarPesquisa (pesquisa.js)
  editando: null,   // modelo aberto na janela (null = novo)
  arquivo: null,    // arquivo escolhido na janela: {caminho, nome, titulo}
  sugestao: "",     // título sugerido pelo nome do arquivo (trocar o arquivo troca a sugestão)
};

modulos.modelos = {
  aoMostrar: carregarModelos,
  carregar: carregarModelos,
  ligar() {
    modelosEstado.pesquisa = criarPesquisa("#md-busca", {
      campos: [{ rotulo: "título do modelo", valor: (m) => m.titulo }],
      aoMudar: desenharModelos,
    });
    $("#form-md-modelo").addEventListener("submit", salvarModelo);
  },
};

Object.assign(acoes, {
  "md-novo": () => abrirModelo(null),
  "md-editar": (alvo) => abrirModelo(modelosEstado.lista.find((m) => m.id === alvo.dataset.id)),
  "md-escolher-arquivo": escolherArquivoDoModelo,
  "md-fechar": () => $("#md-modelo").close(),
  "md-apagar": apagarModelo,
  "md-imprimir": (alvo) => imprimirModelo(alvo.dataset.id, alvo.closest(".md-cartao")),
  "md-abrir": (alvo) => abrirCopiaDoModelo(alvo.dataset.id),
  "md-baixar": (alvo) => baixarModelo(alvo.dataset.id),
});

async function carregarModelos() {
  const r = await api().modelos_listar();
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  aplicarModelos(r);
}

function aplicarModelos(r) {
  modelosEstado.lista = r.modelos;
  desenharModelos();
  carregarCapas();
}

/* A primeira página de cada PDF, uma por vez e só depois da lista na tela. A imagem fica guardada
 * aqui até o arquivo ser trocado; "" = não deu para desenhar (fica o ícone). */
const capas = new Map();
let pedidoDeCapas = 0;

async function carregarCapas() {
  const pedido = ++pedidoDeCapas;
  for (const m of modelosEstado.lista.filter((x) => x.extensao === "pdf" && x.existe && !capas.has(x.id))) {
    const r = await api().modelos_capa(m.id);
    if (pedido !== pedidoDeCapas) return;
    capas.set(m.id, r.capa || "");
    const papel = document.querySelector(`#md-lista .md-folha[data-id="${m.id}"] .md-papel`);
    if (papel) desenharCapa(papel, m);
  }
}

function desenharCapa(papel, m) {
  const capa = m.extensao === "pdf" ? capas.get(m.id) : "";
  papel.classList.toggle("md-capa", !!capa);
  papel.classList.toggle("md-sem-capa", !capa);
  papel.querySelector(".md-desenho")?.remove();
  if (capa) papel.prepend(Object.assign(new Image(), { className: "md-desenho", src: capa, alt: "", draggable: false }));
  else papel.insertAdjacentHTML("afterbegin", '<svg class="ic md-desenho"><use href="#i-texto"/></svg>');
}

function desenharModelos() {
  const todos = modelosEstado.lista;
  const pesquisa = modelosEstado.pesquisa;
  const lista = todos.filter(pesquisa.passa);
  $("#md-barra").hidden = todos.length < 6 && !pesquisa.ativa();
  $("#md-dica").hidden = todos.length === 0;
  $("#md-lista").replaceChildren(...lista.map(cartaoDeModelo));
  if (lista.length) {
    const adicionar = botaoDeModelo("md-novo", "", "i-mais", "Adicionar modelo", "md-adicionar");
    $("#md-lista").append(texto("li", adicionar, "md-cartao"));
  }
  $("#md-vazio").hidden = lista.length > 0;
  $("#md-vazio-acoes").hidden = todos.length > 0;
  if (!todos.length) {
    $("#md-vazio-titulo").textContent = "Nenhum modelo ainda";
    $("#md-vazio-texto").textContent = "Adicione um PDF, um documento do Word ou uma imagem: atestado, receita, " +
      "termo de consentimento… Depois é só clicar em Imprimir.";
  } else if (!lista.length) {
    $("#md-vazio-titulo").textContent = "Nenhum modelo encontrado";
    $("#md-vazio-texto").textContent = `Nenhum título tem “${pesquisa.texto.trim()}”.`;
  }
}

function botaoDeModelo(acao, id, icone, rotulo, classe = "btn btn-peq") {
  const b = Object.assign(document.createElement("button"), { type: "button", className: classe });
  b.dataset.acao = acao;
  b.dataset.id = id;
  b.innerHTML = `<svg class="ic"><use href="#${icone}"/></svg>`;
  b.append(texto("span", rotulo));
  return b;
}

function cartaoDeModelo(m) {
  const li = texto("li", "", "md-cartao");
  const abrir = Object.assign(texto("button", "", "md-folha"), { type: "button" });
  abrir.dataset.acao = "md-abrir";
  abrir.dataset.id = m.id;
  abrir.setAttribute("aria-label", `Abrir uma cópia de ${m.titulo} (${m.extensao.toUpperCase()})`);
  abrir.title = "Abrir uma cópia";
  const papel = texto("span", "", "md-papel");
  papel.setAttribute("aria-hidden", "true");
  desenharCapa(papel, m);
  const tipo = texto("span", m.extensao.toUpperCase(), "md-tipo");
  if (m.tipo === "PDF") tipo.classList.add("md-pdf");
  tipo.title = m.tipo;
  papel.append(tipo);
  abrir.append(papel);
  li.append(abrir, texto("h2", m.titulo, "md-titulo"));
  if (m.existe) {
    if (m.nome_original) li.append(Object.assign(texto("p", m.nome_original, "md-original"), { title: m.nome_original }));
  } else {
    li.append(texto("p", "O arquivo sumiu da pasta do OMAC. Clique no lápis e troque o arquivo.", "md-sumiu"));
  }
  const acoesDoCartao = Object.assign(document.createElement("div"), { className: "md-acoes" });
  const imprimir = botaoDeModelo("md-imprimir", m.id, "i-impressora", "Imprimir");
  imprimir.setAttribute("aria-label", `Imprimir ${m.titulo}`);
  const baixar = botaoIcone("md-baixar", "i-baixar", `Baixar uma cópia de ${m.titulo}`, { id: m.id });
  for (const b of [imprimir, abrir, baixar]) b.disabled = !m.existe;
  acoesDoCartao.append(imprimir, baixar, botaoIcone("md-editar", "i-lapis", `Alterar o modelo ${m.titulo}`, { id: m.id }));
  li.append(acoesDoCartao);
  return li;
}

/* ---------- Janela: novo ou alterar ---------- */

function abrirModelo(m) {
  modelosEstado.editando = m || null;
  modelosEstado.arquivo = null;
  modelosEstado.sugestao = "";
  $("#md-modelo-titulo").textContent = m ? "Alterar modelo" : "Novo modelo";
  $("#md-titulo").value = m ? m.titulo : "";
  $("#md-apagar").hidden = !m;
  $("#md-modelo-erro").hidden = true;
  mostrarArquivoDoModelo();
  $("#md-modelo").showModal();
  if (m) $("#md-titulo").focus();
  else $("#md-escolher").focus();
}

function mostrarArquivoDoModelo() {
  const { editando: m, arquivo } = modelosEstado;
  const nome = arquivo ? arquivo.nome : m ? (m.existe ? m.nome_original || "Arquivo guardado" : "O arquivo sumiu") : "";
  $("#md-arquivo-nome").textContent = nome || "Nenhum arquivo escolhido";
  $("#md-arquivo-nome").classList.toggle("md-arquivo-vazio", !nome);
  $("#md-escolher").textContent = m || arquivo ? "Trocar arquivo" : "Escolher arquivo";
}

async function escolherArquivoDoModelo() {
  const r = await api().modelos_escolher_arquivo();
  if (!r || r.cancelado) return;
  if (r.erro) {
    $("#md-modelo-erro").textContent = r.erro;
    $("#md-modelo-erro").hidden = false;
    return;
  }
  $("#md-modelo-erro").hidden = true;
  // O título acompanha o arquivo enquanto a pessoa não escreveu outro.
  const atual = $("#md-titulo").value.trim();
  if (!atual || atual === modelosEstado.sugestao) $("#md-titulo").value = r.titulo;
  modelosEstado.sugestao = r.titulo;
  modelosEstado.arquivo = r;
  mostrarArquivoDoModelo();
  $("#md-titulo").focus();
}

async function salvarModelo(e) {
  e.preventDefault();
  const { editando, arquivo } = modelosEstado;
  const r = await api().modelos_salvar({
    id: editando ? editando.id : "",
    titulo: $("#md-titulo").value,
    caminho: arquivo ? arquivo.caminho : "",
  });
  if (r.erro) {
    $("#md-modelo-erro").textContent = r.erro;
    $("#md-modelo-erro").hidden = false;
    return;
  }
  $("#md-modelo").close();
  capas.delete(r.id); // o arquivo pode ter mudado
  aplicarModelos(r);
  mostrarToast(editando ? "Modelo alterado." : "Modelo adicionado. Já dá para imprimir.");
}

async function apagarModelo() {
  const m = modelosEstado.editando;
  const r = await api().modelos_apagar(m.id);
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  $("#md-modelo").close();
  aplicarModelos(r);
  mostrarToast(`Modelo “${m.titulo}” apagado.`, {
    acoes: [["Desfazer", async () => {
      const volta = await api().modelos_restaurar(r.apagado, r.posicao);
      if (volta.erro) return mostrarToast(volta.erro, { erro: true });
      aplicarModelos(volta);
    }]],
  });
}

/* ---------- Imprimir, abrir, baixar ---------- */

async function imprimirModelo(id, cartao) {
  if (cartao && !semAnimacao()) {
    const papel = cartao.querySelector(".md-papel");
    papel.getAnimations().forEach((a) => a.cancel());
    papel.animate([{ transform: "none" }, { transform: "translateY(.35rem)" }, { transform: "none" }],
      { duration: 300, easing: "ease-in-out" });
  }
  const r = await api().modelos_imprimir(id);
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  mostrarToast(r.impresso
    ? `“${r.titulo}” foi para a impressora.`
    : `Abri “${r.titulo}”. Para imprimir, aperte Ctrl + P.`);
}

async function abrirCopiaDoModelo(id) {
  const r = await api().modelos_abrir(id);
  if (r.erro) mostrarToast(r.erro, { erro: true });
}

async function baixarModelo(id) {
  const r = await api().modelos_baixar(id);
  if (!r || r.cancelado) return;
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  toastDeArquivo(`Cópia salva: ${r.caminho.split(/[\\/]/).pop()}`, r.caminho);
}

/* ---------- Widget do Início ---------- */

registrarWidget("modelos", {
  icone: "i-impressora",
  desenhar(corpo, o) {
    if (!o.modelos.length) {
      corpo.append(texto("p", "Nenhum modelo ainda. Guarde aqui o que você imprime sempre.", "dica"),
        rodape(botaoIr("Adicionar modelo", "modelos")));
      return;
    }
    const ul = Object.assign(document.createElement("ul"), { className: "ini-lista" });
    for (const m of o.modelos.slice(0, 6)) {
      const li = Object.assign(document.createElement("li"), { className: "ini-conta" });
      const b = botaoDeModelo("md-imprimir", m.id, "i-impressora", "Imprimir");
      b.setAttribute("aria-label", `Imprimir ${m.titulo}`);
      li.append(texto("span", m.titulo), b);
      ul.append(li);
    }
    corpo.append(ul);
    if (o.modelos.length > 6) corpo.append(texto("p", `e mais ${o.modelos.length - 6}`, "dica"));
    corpo.append(rodape(botaoIr("Ver modelos", "modelos")));
  },
});

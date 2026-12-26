/* OMAC — atualizações (1.20.0): modo usuário (só estáveis) e desenvolvedor (também as versões de
 * teste dos PRs, procuradas a cada 5 minutos). "Atualizar agora" baixa, confere e troca a pasta do
 * programa (atualizacao/troca.py); o navegador continua como plano B. */
"use strict";

const CINCO_MINUTOS = 5 * 60 * 1000;
const att = { versao: "", pedido: 0, dados: null, tag: "", bits: 64, andando: false, timer: 0, outras: false, busca: null };

modulos.atualizacao = {
  // Nada disso é urgente: espera a primeira tela aparecer, para não disputar com ela.
  aoIniciar: () => setTimeout(async () => {
    await mostrarResultadoDaTroca();
    await prepararAtualizacao();
    procurarAtualizacao(false);
    // Modo desenvolvedor: confere de tempos em tempos (o modo pode mudar com o OMAC aberto).
    setInterval(() => { if (estado.cfg.atualizacao_modo === "dev") procurarAtualizacao(false, true); }, CINCO_MINUTOS);
  }, 3000),
  // Voltou para o modo usuário: as outras versões são só do desenvolvedor.
  aoAplicarConfig() { if (att.busca && estado.cfg.atualizacao_modo !== "dev") guardarBusca({}); },
  ligar() {
    // Enquanto baixa e troca, a janela não fecha com Esc.
    $("#atualizacao").addEventListener("cancel", (e) => { if (att.andando) e.preventDefault(); });
  },
};

const PAPEL_DO_BUILD = { estavel: "estável", teste: "teste", local: "rodando pelo Python" };

function descreverBuild(versao, b) {
  if (b.canal === "teste") return `${versao} · teste do PR #${b.pr} (${b.commit.slice(0, 7)})`;
  return `${versao} · ${PAPEL_DO_BUILD[b.canal] || b.canal}`;
}

/* Configurações → Sistema → Atualizações. */
async function prepararAtualizacao() {
  const r = await api().atualizacao_info();
  if (r.erro) {
    $("#atualizacao-estado").textContent = `OMAC ${$("#sobre-versao").textContent}, sem verificação`;
    return;
  }
  att.versao = r.versao;
  $("#atualizacao-estado").textContent = `OMAC ${r.versao} instalado`;
  $("#atualizacao-instalada").textContent = `${descreverBuild(r.versao, r.build)} · ${r.bits} bits`;
  $("#atualizacao-procurar").disabled = !r.disponivel;
  $("#atualizacao-indisponivel").hidden = r.disponivel;
  $("#atualizacao-voltar").hidden = !r.anterior;
  const link = await api().atualizacao_link();
  if (!link.erro) $("#atualizacao-link").textContent = link.link;
}

/* Na abertura depois de uma troca: deu certo? */
async function mostrarResultadoDaTroca() {
  const r = await api().atualizacao_resultado();
  // Uma troca que falhou traz "ok: false" e o motivo em "erro": tem que chegar ao aviso (antes da
  // 1.20.2 o "erro" fazia parar aqui). Sem "ok" é erro da própria chamada, ou não houve troca.
  if (!r || r.ok === undefined) return;
  if (r.ok && r.voltou) mostrarToast(`O OMAC voltou para a versão ${r.para}.`);
  else if (r.ok) mostrarToast(`OMAC atualizado: ${r.de} → ${r.para}.`);
  else mostrarToast(`A atualização não terminou e o OMAC continua na versão de antes. (${r.erro})`, { erro: true, fica: true });
}

Object.assign(acoes, {
  "atualizacao-procurar": () => procurarAtualizacao(true),
  "atualizacao-ver-outras": () => { if (att.busca) abrirJanelaDeAtualizacao(att.busca, true); },
  "atualizacao-outras": () => {
    listarVersoes(true);
    escolherVersao(att.tag);
    $("#atualizacao-versoes [aria-pressed='true']")?.focus(); // o botão clicado sumiu
  },
  "atualizacao-agora-nao": async () => {
    $("#atualizacao").close();
    if (!temNova(att.dados)) return; // só olhando as outras versões: não há aviso para adiar
    const r = await api().atualizacao_adiar();
    if (r.erro) mostrarToast(r.erro, { erro: true });
  },
  "atualizacao-ignorar": async () => {
    const v = versaoEscolhida();
    $("#atualizacao").close();
    const r = await api().atualizacao_ignorar(v.numero);
    if (r.erro) return mostrarToast(r.erro, { erro: true });
    mostrarToast(`O OMAC não vai mais avisar da ${v.numero}. Quando sair uma versão mais nova, ele avisa de novo.`);
  },
  "atualizacao-versao": (alvo) => escolherVersao(alvo.dataset.tag),
  "atualizacao-bits": (alvo) => escolherBits(Number(alvo.dataset.bits)),
  "atualizacao-atualizar": atualizarAgora,
  "atualizacao-voltar": voltarVersaoAnterior,
  "atualizacao-github": async () => {
    const r = await api().atualizacao_abrir_pagina();
    if (r.erro) mostrarToast(r.erro, { erro: true });
  },
  "atualizacao-copiar-link": async () => {
    const link = $("#atualizacao-link").textContent;
    if (link && await copiarTexto(link)) mostrarToast("Link copiado.");
  },
  "atualizacao-pagina": async () => {
    if (att.andando) return;
    $("#atualizacao").close();
    const r = await api().atualizacao_abrir_pagina();
    if (r.erro) mostrarToast(r.erro, { erro: true });
  },
});

async function procurarAtualizacao(pedidoNaTela, deFundo = false) {
  if (att.andando || $("#atualizacao").open) return;
  if ($("#atualizacao-procurar").disabled) return;
  const pedido = ++att.pedido;
  const modo = estado.cfg.atualizacao_modo;
  const situacao = $("#atualizacao-estado");
  const nome = `OMAC ${att.versao || $("#sobre-versao").textContent}`;
  if (pedidoNaTela) {
    situacao.textContent = `${nome}, procurando atualizações…`;
    $("#atualizacao-procurar").disabled = true;
  }
  let r;
  try {
    r = await api().atualizacao_procurar(pedidoNaTela, deFundo);
  } finally {
    if (pedidoNaTela) $("#atualizacao-procurar").disabled = false;
  }
  if (pedido !== att.pedido) return;
  if (modo !== estado.cfg.atualizacao_modo) {
    situacao.textContent = `${nome} instalado`;
    return;
  }
  // O retorno vazio da consulta automática também pode significar que ela foi adiada.
  const nova = temNova(r);
  if (pedidoNaTela || nova) guardarBusca(r);
  if (nova) situacao.textContent = `${nome}, atualização disponível`;
  else if (pedidoNaTela) situacao.textContent = r.erro || r.indisponivel ? `${nome}, sem verificação` : `${nome}, em dia`;
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  if (!nova) {
    if (pedidoNaTela && !r.indisponivel) mostrarToast("Você já está com a versão mais recente.");
    return;
  }
  if (!deFundo) return abrirJanelaDeAtualizacao(r);
  // De fundo (modo desenvolvedor): só um aviso, que não interrompe; cada versão avisa uma vez.
  const v = r.versoes.find((x) => x.tag === r.novas[0]);
  await api().atualizacao_marcar_vistas(r.novas);
  mostrarToast(v.canal === "teste" ? `Versão de teste pronta: PR #${v.pr} (${v.numero}).` : `Versão nova: ${v.numero}.`,
    { fica: true, acoes: [["Ver", () => abrirJanelaDeAtualizacao(r)]] });
}

const temNova = (r) => Boolean(r?.versoes?.some((v) => v.situacao === "nova"));

/* Modo desenvolvedor: o que não é novidade fica em "Ver outras versões", ao lado de "Procurar agora". */
function guardarBusca(r) {
  att.busca = r.modo === "dev" && r.versoes?.length ? r : null;
  $("#atualizacao-ver-outras").hidden = !att.busca;
}

function versaoEscolhida() {
  return att.dados.versoes.find((v) => v.tag === att.tag) || att.dados.versoes[0];
}

function abrirJanelaDeAtualizacao(r, outras = false) {
  if (att.andando) return;
  att.dados = r;
  att.tag = (outras && r.versoes.find((v) => v.situacao === "instalada")?.tag) || r.novas?.[0]
    || (r.versoes.find((v) => v.situacao === "nova") || r.versoes[0]).tag;
  att.bits = r.bits;
  const dev = r.modo === "dev";
  $("#atualizacao-detalhes").open = outras;
  $("#atualizacao-titulo").textContent = outras ? "Outras versões do OMAC" : dev ? "Atualizar o OMAC" : `Nova versão disponível: ${r.versoes[0].numero}`;
  $("#atualizacao-atual").textContent = `Você está com a ${descreverBuild(r.atual.versao, r.atual)}.`;
  $("#atualizacao-versoes-campo").hidden = !dev;
  $("#atualizacao-mais-tarde").textContent = temNova(r) ? "Mais tarde" : "Fechar";
  listarVersoes(outras);
  $("#atualizacao-erro").hidden = true;
  $("#atualizacao-andamento").hidden = true;
  travarJanelaDeAtualizacao(false);
  escolherVersao(att.tag);
  const janela = $("#atualizacao");
  if (!janela.open) janela.showModal();
}

/* Só as novas; as outras aparecem quando a pessoa pede. */
function listarVersoes(todas) {
  att.outras = todas;
  const lista = att.dados.versoes.filter((v) => todas || v.situacao === "nova");
  $("#atualizacao-versoes").replaceChildren(...lista.map(botaoDeVersao));
  $("#atualizacao-outras").hidden = lista.length === att.dados.versoes.length;
}

const MARCA_DA_VERSAO = { nova: "nova", instalada: "instalada", anterior: "voltar para esta" };

function botaoDeVersao(v) {
  const b = Object.assign(document.createElement("button"), { type: "button", className: "escolha" });
  b.dataset.acao = "atualizacao-versao";
  b.dataset.tag = v.tag;
  const ic = v.canal === "teste" ? "i-sistema" : "i-ok";
  const nome = v.canal === "teste" ? `Teste do PR #${v.pr} · ${v.numero}` : `Estável · ${v.numero}`;
  const quando = v.publicada ? new Date(v.publicada).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "";
  const detalhe = [v.titulo, v.commit && `commit ${v.commit}`, quando].filter(Boolean).join(" · ");
  b.innerHTML = `<svg class="ic"><use href="#${ic}"/></svg><span></span>`;
  const marca = att.outras ? ` · ${MARCA_DA_VERSAO[v.situacao]}` : "";
  b.querySelector("span").append(nome + marca, Object.assign(document.createElement("small"), { textContent: detalhe }));
  return b;
}

function escolherVersao(tag) {
  att.tag = tag;
  const v = versaoEscolhida();
  for (const b of $$("#atualizacao-versoes .escolha")) b.setAttribute("aria-pressed", String(b.dataset.tag === v.tag));
  $("#atualizacao-novidades").replaceChildren(...v.novidades.map((n) =>
    Object.assign(document.createElement("li"), { textContent: n })));
  // "Não mostrar de novo" vale para as estáveis (até sair uma mais nova).
  $("#atualizacao-ignorar").hidden = v.canal !== "estavel" || att.dados.modo === "dev";
  if (!v.bits.includes(att.bits)) att.bits = v.bits[0];
  escolherBits(att.bits);
}

function escolherBits(bits) {
  const v = versaoEscolhida();
  att.bits = bits;
  for (const b of $$("#atualizacao-bits .escolha")) {
    const n = Number(b.dataset.bits);
    b.disabled = !v.bits.includes(n) || (n === 64 && !att.dados.pode_64);
    b.setAttribute("aria-pressed", String(n === bits));
  }
  $("#atualizacao-atualizar-texto").textContent = v.situacao === "nova" ? "Atualizar agora"
    : v.situacao === "anterior" ? "Voltar para esta"
      : bits === att.dados.bits ? "Instalar de novo" : `Trocar para ${bits} bits`;
  $("#atualizacao-como").textContent = v.situacao === "anterior"
    ? "O OMAC guarda uma cópia dos dados e reinicia nesta versão. Volta só o programa: os dados continuam como estão agora."
    : `O OMAC guarda uma cópia dos dados e reinicia ${v.situacao === "nova" ? "na versão nova" : "na mesma versão"}. `
      + "Suas configurações, contatos, pacientes e atalho continuam como estão.";
  $("#atualizacao-resumo").textContent = `Versão ${v.numero} · ${bits} bits · novidades e opções`;
  const igual = bits === att.dados.bits;
  $("#atualizacao-bits-dica").textContent = !att.dados.pode_64
    ? "Este Windows é de 32 bits: só o programa de 32 bits funciona nele."
    : igual ? `É o mesmo de agora (${bits} bits).` : `Troca o programa de ${att.dados.bits} para ${bits} bits.`;
}

function travarJanelaDeAtualizacao(travar) {
  att.andando = travar;
  for (const b of $$("#atualizacao button")) b.disabled = travar;
  if (!travar && att.dados) escolherBits(att.bits); // devolve as regras dos bits
}

const ETAPAS = {
  backup: "Fazendo uma cópia dos dados…",
  baixando: "Baixando…",
  conferindo: "Conferindo o arquivo e testando o OMAC novo…",
  pronto: "Pronto. O OMAC vai fechar e abrir de novo na versão escolhida.",
};

async function atualizarAgora() {
  const v = versaoEscolhida();
  $("#atualizacao-erro").hidden = true;
  const r = await api().atualizacao_preparar(v.tag, att.bits);
  if (r.erro) return mostrarErroDaAtualizacao(r.erro);
  travarJanelaDeAtualizacao(true);
  $("#atualizacao-andamento").hidden = false;
  acompanharAtualizacao();
}

async function acompanharAtualizacao() {
  const p = await api().atualizacao_progresso();
  const etapa = p.etapa || "backup";
  let texto = ETAPAS[etapa] || "";
  let pct = { backup: 3, conferindo: 95, pronto: 100 }[etapa] ?? 0;
  if (etapa === "baixando" && p.total) {
    pct = 5 + Math.round((p.feito / p.total) * 88);
    texto = `Baixando… ${megas(p.feito)} de ${megas(p.total)} MB`;
  }
  $("#atualizacao-cheio").style.transform = `scaleX(${pct / 100})`;
  $("#atualizacao-barra").setAttribute("aria-valuenow", String(pct));
  $("#atualizacao-etapa").textContent = texto;
  if (etapa === "erro") return mostrarErroDaAtualizacao(p.erro);
  if (etapa !== "pronto") {
    att.timer = setTimeout(acompanharAtualizacao, 400);
    return;
  }
  const fim = await api().atualizacao_aplicar();
  if (fim.erro) mostrarErroDaAtualizacao(fim.erro);
  // Deu certo: o OMAC fecha sozinho em instantes e o novo abre no lugar.
}

const megas = (n) => (n / 1048576).toLocaleString("pt-BR", { maximumFractionDigits: 1 });

function mostrarErroDaAtualizacao(texto) {
  clearTimeout(att.timer);
  travarJanelaDeAtualizacao(false);
  $("#atualizacao-andamento").hidden = true;
  $("#atualizacao-erro").textContent = texto;
  $("#atualizacao-erro").hidden = false;
}

async function voltarVersaoAnterior() {
  const ok = await confirmarAcao(
    "Voltar para a versão anterior do OMAC? Ele fecha e abre de novo na versão de antes. Isso volta só o "
    + "programa: os dados (contatos, atendimentos, lembretes) continuam como estão agora. Se uma versão "
    + "estragou algum dado, restaure a cópia feita antes de atualizar (pasta “OMAC - backup antes de "
    + "atualizar”, em Configurações → Backup → Restaurar).",
    "Voltar");
  if (!ok) return;
  const r = await api().atualizacao_voltar();
  if (r.erro) mostrarToast(r.erro, { erro: true });
  else mostrarToast("Voltando para a versão anterior…");
}

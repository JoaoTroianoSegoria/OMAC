/* OMAC — Início: o que importa hoje, em widgets que a pessoa escolhe e organiza.
 *
 * O Início não conhece os módulos. Os dados vêm de uma chamada só (inicio_painel), que
 * percorre o registro do Python; o desenho de cada widget fica no .js do módulo dele
 * (registrarWidget). A ordem, quais aparecem e quais são largos ficam em
 * estado.cfg.inicio_cartoes; o Python devolve a lista já completa em painel.cartoes.
 */
"use strict";

const inicio = { painel: null, editando: false, arrastando: false, redesenhar: false };

modulos.inicio = {
  aoMostrar: carregarInicio,
  carregar: carregarInicio,
  // O gráfico do resumo tem a dica em texto: desenha de novo para ela esconder ou mostrar o valor.
  // Só se estiver na tela: fora dela, a volta já redesenha (o olho entra no desenharSeMudou).
  aoMudarValores: () => { if (inicio.painel && estado.view === "inicio") desenharInicio(); },
  ligar() {
    const grade = $("#ini-grade");
    const cartoes = () => [...grade.querySelectorAll(":scope > .ini-cartao")];
    ordenar(grade, {
      ativo: () => inicio.editando,
      pegar: (e) => !e.target.closest(".ini-ferramentas, input, select, textarea") && e.target.closest(".ini-cartao"),
      lugares: (item) => [...cartoes().filter((c) => c !== item), null].map((antes) => ({ pai: grade, antes })),
      andam: cartoes,
      rola: $("#conteudo"),
      aoLevantar: () => { inicio.arrastando = true; },
      aoSoltar: (mudou) => {
        if (mudou) guardarOrdemDaTela(cartoes());
      },
      aoPousar: () => {
        inicio.arrastando = false;
        if (inicio.redesenhar) desenharInicio();
      },
    });
  },
};

Object.assign(acoes, {
  "ini-atualizar": carregarInicio,
  "ini-personalizar": async () => {
    inicio.editando = !inicio.editando;
    if (inicio.editando) {
      // Fora do Personalizar os escondidos nem são calculados: agora eles vêm também.
      const r = await api().inicio_painel(true);
      if (!r.erro) inicio.painel = r;
    }
    desenharInicio();
  },
  "ini-restaurar": restaurarCartoes,
  "ini-subir": (alvo) => moverCartao(alvo.dataset.id, -1),
  "ini-descer": (alvo) => moverCartao(alvo.dataset.id, 1),
  "ini-visivel": (alvo) => trocarCartao(alvo.dataset.id, "visivel"),
  "ini-largo": (alvo) => trocarCartao(alvo.dataset.id, "largo"),
});

async function carregarInicio() {
  // Fora do Personalizar, o Python só calcula os cartões que aparecem.
  const r = await api().inicio_painel(inicio.editando);
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  inicio.painel = r;
  desenharSeMudou("inicio", r, desenharInicio);
}

/* Recarrega o Início se ele estiver na tela (depois de mudar algo em outro lugar). */
function atualizarInicioSeAberto() {
  if (estado.view === "inicio") carregarInicio();
}

/* A lista vazia volta ao padrão: quem sabe a ordem padrão é o registro do Python. */
async function restaurarCartoes() {
  const r = await api().salvar_config({ inicio_cartoes: [] });
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  estado.cfg.inicio_cartoes = r.inicio_cartoes;
  ultimosDesenhos.delete("inicio"); // a ordem mudou só na tela: o painel pode vir igual ao último desenhado
  carregarInicio();
}

/* ---------- Ordem e escolhas ---------- */

function salvarCartoes(lista) {
  inicio.painel.cartoes = lista;
  mudarConfig({ inicio_cartoes: lista });
  desenharInicio();
}

function moverCartao(id, passo) {
  const lista = [...inicio.painel.cartoes];
  const i = lista.findIndex((c) => c.id === id);
  const j = i + passo;
  if (j < 0 || j >= lista.length) return;
  [lista[i], lista[j]] = [lista[j], lista[i]];
  salvarCartoes(lista);
  // O botão clicado foi redesenhado: o foco volta para ele, no cartão que mudou de lugar.
  $(`.ini-cartao[data-id="${id}"] [data-acao="${passo < 0 ? "ini-subir" : "ini-descer"}"]`)?.focus();
}

/* Depois de arrastar, a tela é a verdade. Um widget sem desenho nesta tela fica onde estava. */
function guardarOrdemDaTela(cartoes) {
  const porId = new Map(inicio.painel.cartoes.map((c) => [c.id, c]));
  const naTela = cartoes.map((c) => c.dataset.id);
  const fila = naTela.map((id) => porId.get(id));
  inicio.painel.cartoes = inicio.painel.cartoes.map((c) => (naTela.includes(c.id) ? fila.shift() : c));
  mudarConfig({ inicio_cartoes: inicio.painel.cartoes });
  // Sem redesenhar (cortaria o encaixe): só as setas da primeira e do último mudam.
  cartoes.forEach((c, i) => {
    c.querySelector('[data-acao="ini-subir"]').disabled = i === 0;
    c.querySelector('[data-acao="ini-descer"]').disabled = i === cartoes.length - 1;
  });
}

function trocarCartao(id, campo) {
  salvarCartoes(inicio.painel.cartoes.map((c) => (c.id === id ? { ...c, [campo]: !c[campo] } : c)));
  $(`.ini-cartao[data-id="${id}"] [data-acao="ini-${campo}"]`)?.focus();
}

/* ---------- Desenho ---------- */

function desenharInicio() {
  // Chegou algo novo com um cartão no ar: desenha quando ele pousar.
  inicio.redesenhar = inicio.arrastando;
  if (inicio.arrastando) return;
  const hoje = new Date();
  const hora = hoje.getHours();
  const saudacao = hora < 12 ? "Bom dia" : hora < 18 ? "Boa tarde" : "Boa noite";
  const nome = (estado.cfg.assistente_nome || "").trim().split(" ")[0];
  $("#t-inicio").textContent = nome ? `${saudacao}, ${nome}` : saudacao;
  const data = hoje.toLocaleDateString("pt-BR", { weekday: "long", day: "numeric", month: "long" });
  $("#ini-data").textContent = data[0].toUpperCase() + data.slice(1);
  $("#ini-personalizar").setAttribute("aria-pressed", String(inicio.editando));
  $("#ini-editando").hidden = !inicio.editando;
  $("#ini-grade").classList.toggle("ini-editando", inicio.editando);
  if (!inicio.painel) return;

  // Widget sem desenho nesta tela (de uma versão mais nova do Python) fica de fora.
  const lista = inicio.painel.cartoes.filter((c) => widgets[c.id]);
  const visiveis = lista.filter((c) => inicio.editando || c.visivel);
  $("#ini-grade").replaceChildren(...visiveis.map((c) => montarCartao(c, lista.indexOf(c), lista.length)));
  if (!visiveis.length) {
    $("#ini-grade").replaceChildren(texto("p", "Todos os widgets estão escondidos. Clique em Personalizar para mostrar algum.", "dica"));
  }
}

function montarCartao(c, posicao, total) {
  const def = widgets[c.id];
  const titulo = inicio.painel.titulos[c.id] || c.id;
  const sec = Object.assign(document.createElement("section"), { className: "ini-cartao vidro" });
  sec.dataset.id = c.id;
  sec.classList.toggle("ini-largo", c.largo);
  sec.classList.toggle("ini-escondido", !c.visivel);
  sec.setAttribute("aria-labelledby", `ini-t-${c.id}`);

  const cab = Object.assign(document.createElement("header"), { className: "ini-cab" });
  const h2 = Object.assign(document.createElement("h2"), { id: `ini-t-${c.id}` });
  h2.innerHTML = `<svg class="ic"><use href="#${def.icone}"/></svg>`;
  h2.append(titulo);
  cab.append(h2);
  if (inicio.editando) {
    const barra = Object.assign(document.createElement("div"), { className: "ini-ferramentas" });
    const subir = botaoIcone("ini-subir", "i-cima", `Subir ${titulo}`, { id: c.id });
    subir.disabled = posicao === 0;
    const descer = botaoIcone("ini-descer", "i-seta", `Descer ${titulo}`, { id: c.id });
    descer.disabled = posicao === total - 1;
    const largo = botaoIcone("ini-largo", "i-largura", c.largo ? `Deixar ${titulo} normal` : `Deixar ${titulo} largo`, { id: c.id });
    largo.setAttribute("aria-pressed", String(c.largo));
    const olho = botaoIcone("ini-visivel", c.visivel ? "i-olho" : "i-olho-fechado",
      c.visivel ? `Esconder ${titulo}` : `Mostrar ${titulo}`, { id: c.id });
    olho.setAttribute("aria-pressed", String(!c.visivel));
    barra.append(subir, descer, largo, olho);
    cab.append(barra);
  }
  sec.append(cab);

  const corpo = Object.assign(document.createElement("div"), { className: "ini-corpo" });
  sec.append(corpo); // antes de desenhar: o widget pode mudar o cartão
  const dados = inicio.painel.widgets[c.id];
  if (dados && dados.erro) {
    corpo.append(texto("p", dados.erro, "modal-erro"));
  } else {
    try {
      def.desenhar(corpo, dados, inicio.painel.widgets);
    } catch (e) {
      // Um widget com defeito de desenho não apaga os outros.
      corpo.replaceChildren(texto("p", `Não consegui mostrar: ${e.message}`, "modal-erro"));
    }
  }
  return sec;
}

/* ---------- Hoje (o único widget do próprio Início) ---------- */

function avisoDoBackup(b) {
  if (b.erro) return [`O backup automático não deu certo: ${b.erro}`, "config", "backup"];
  if (!b.pasta) return b.atrasado ? ["Você ainda não tem backup. Escolha uma pasta em Configurações", "config", "backup"] : null;
  if (b.dias == null) return ["Ainda não foi feito nenhum backup", "config", "backup"];
  if (b.atrasado) return [`Último backup há ${b.dias} dias`, "config", "backup"];
  if (b.arquivos_erro) return [`O backup não copiou todas as notas e extratos. ${b.arquivos_erro}`, "config", "backup"];
  return null;
}

/* O "Hoje" junta o que está para hoje em todos os widgets (mesmo nos escondidos). */
function pendenciasDeHoje(w) {
  const itens = [];
  const ok = (x) => x && !x.erro;
  if (ok(w.hoje)) {
    const backup = avisoDoBackup(w.hoje.backup);
    if (backup) itens.push(backup);
  }
  if (ok(w.lembretes)) {
    const contas = w.lembretes.abertas.filter((c) => c.perto);
    if (contas.length) itens.push([`${plural(contas.length, "conta vence", "contas vencem")} até amanhã ou já venceu`, "lembretes", "contas"]);
    const notas = w.lembretes.notas_enviar;
    if (notas && notas.qtd) itens.push([`${plural(notas.qtd, "nota", "notas")} para enviar no WhatsApp`, "lembretes", "enviar"]);
    else if (notas && notas.sem_acesso) itens.push([`Não consegui abrir “${notas.sem_acesso}”: confira se falta nota para enviar`, "lembretes", "enviar"]);
    const livres = w.lembretes.livres || [];
    if (livres.length) itens.push([`${plural(livres.length, "lembrete em aberto", "lembretes em aberto")}`, "lembretes", "livres"]);
  }
  if (ok(w.tratamentos) && w.tratamentos.consultas_hoje && w.tratamentos.consultas_hoje.length) {
    const nomes = w.tratamentos.consultas_hoje;
    const lista = nomes.length <= 3 ? `: ${nomes.join(", ")}` : "";
    itens.push([`${plural(nomes.length, "paciente de orto tem consulta hoje", "pacientes de orto têm consulta hoje")}${lista}`, "tratamentos", "ativos"]);
  }
  if (ok(w.tratamentos)) {
    const faltam = w.tratamentos.ativos - w.tratamentos.agendados;
    if (faltam > 0) itens.push([`${plural(faltam, "paciente de orto", "pacientes de orto")} para agendar no mês`, "tratamentos", "ativos"]);
  }
  if (ok(w.atendimentos) && w.atendimentos.sem_nota) {
    itens.push([`${plural(w.atendimentos.sem_nota, "atendimento", "atendimentos")} do mês sem nota`, "atendimentos"]);
  }
  const f = w.relatorio;
  if (ok(f) && f.dia_lembrete && new Date().getDate() >= f.dia_lembrete && f.lancamentos === 0) {
    itens.push([`Falta o extrato de ${f.nome_mes.toLowerCase()} para o fechamento`, "relatorio", "extrato"]);
  }
  if (ok(w.contatos) && w.contatos.a_conferir) {
    itens.push([`${plural(w.contatos.a_conferir, "contato para conferir", "contatos para conferir")}`, "contatos"]);
  }
  return itens;
}

function pendenciasAnteriores(w) {
  const itens = [];
  const ok = (x) => x && !x.erro;
  if (ok(w.lembretes) && w.lembretes.nao_pagas_mes_passado.length) {
    itens.push([`Contas do mês passado sem marcar como pagas: ${w.lembretes.nao_pagas_mes_passado.join(", ")}`, "lembretes", "contas"]);
  }
  if (ok(w.tratamentos) && w.tratamentos.nao_vieram_mes_passado) {
    itens.push([`${plural(w.tratamentos.nao_vieram_mes_passado, "paciente de orto não veio", "pacientes de orto não vieram")} no mês passado`, "tratamentos", "historico-anterior"]);
  }
  if (ok(w.tratamentos) && w.tratamentos.altas_terminadas) {
    itens.push([plural(w.tratamentos.altas_terminadas, "alta temporária terminou", "altas temporárias terminaram"), "tratamentos", "altas"]);
  }
  return itens;
}

const ICONE_DO_AVISO = { lembretes: "i-sino", atendimentos: "i-notas", tratamentos: "i-agenda", contatos: "i-pessoas", relatorio: "i-banco", config: "i-cofre" };

/* [[frase, tela, aba], ...] em linhas com ícone. Frase que começa com número mostra ele à direita. */
function linhasDeAviso(itens) {
  const ul = Object.assign(document.createElement("ul"), { className: "ini-avisos" });
  ul.append(...itens.map(([frase, view, aba]) => {
    const b = Object.assign(document.createElement("button"), { type: "button", className: "ini-aviso" });
    const [, numero, resto] = /^(\d+) (.+)$/.exec(frase) || [];
    const icone = aba === "enviar" ? "i-whats" : aba === "contas" ? "i-conta" : ICONE_DO_AVISO[view] || "i-sino";
    b.innerHTML = `<span class="ini-aviso-icone"><svg class="ic"><use href="#${icone}"/></svg></span>`;
    b.append(texto("span", numero ? resto[0].toUpperCase() + resto.slice(1) : frase, "ini-aviso-texto"));
    if (numero) b.append(texto("b", numero));
    b.insertAdjacentHTML("beforeend", '<svg class="ic ini-vai"><use href="#i-seta"/></svg>');
    b.setAttribute("aria-label", frase);
    b.dataset.acao = "ir-para";
    b.dataset.view = view;
    if (aba) b.dataset.aba = aba;
    const li = document.createElement("li");
    li.append(b);
    return li;
  }));
  return ul;
}

registrarWidget("hoje", {
  icone: "i-casa",
  desenhar(corpo, _dados, w) {
    const esquerda = texto("div", "", "ini-coluna");
    const direita = texto("div", "", "ini-coluna");
    const hoje = pendenciasDeHoje(w);
    esquerda.append(texto("h3", "Para hoje"), hoje.length ? linhasDeAviso(hoje) : texto("p", "Nada urgente para hoje.", "ini-tudo-certo"));
    const antes = pendenciasAnteriores(w);
    if (antes.length) direita.append(texto("h3", "Ficou para trás", "ini-atras"), linhasDeAviso(antes));
    const contas = w.lembretes && !w.lembretes.erro ? w.lembretes.abertas : [];
    if (contas.length) {
      direita.append(texto("h3", "Contas do mês"), linhasDeAviso(contas.slice(0, 4).map((c) =>
        [`${c.nome} ${c.venceu ? "venceu" : "vence"} em ${dataBR(c.vencimento).slice(0, 5)}`, "lembretes", "contas"])));
    }
    corpo.closest(".ini-cartao").classList.add("ini-hoje");
    corpo.append(esquerda);
    if (direita.childElementCount) corpo.append(direita);
  },
});

/* OMAC — a roda dos meses, em cima da folha, nas telas que têm mês: Atendimentos (o mês da ficha),
 * Relatório mensal (o mês do relatório) e o Histórico de Tratamentos. Gira com inércia e encaixa no
 * mês; aceita rodinha do mouse, setas, Page Up/Down (um ano) e clique. Clicar no mês do meio abre a
 * bolha para pular anos.
 *
 * Quem manda no mês continua sendo cada módulo: a roda só lê (fonteDaRoda) e pede a troca.
 * O evento "omac-mes" avisa que o mês, os totais ou a tela mudaram. */
"use strict";

const roda = { el: null, mola: null, largura: 800, rem: 16, pecas: [], contagem: new Map(), espera: 0, ano: 0 };
const PASSO_DA_RODA = 0.215; // ângulo entre dois meses
// Com texto grande a roda cresce, para os meses vizinhos não entrarem embaixo da lente.
const raioDaRoda = () => Math.max(520, roda.largura / 2 / Math.sin(1.1), (roda.rem * 7) / PASSO_DA_RODA);
const deIndice = (i) => [Math.floor(i / 12), (((i % 12) + 12) % 12) + 1];

/* De onde vêm o mês, as contagens e a troca, conforme a tela. null = tela sem mês. */
function fonteDaRoda() {
  if (estado.view === "atendimentos") {
    return { ano: ficha.ano, mes: ficha.mes, meses: ficha.meses || [], nome: ["ficha", "fichas"], ir: irParaMesDaFicha };
  }
  if (estado.view === "relatorio" && relatorio.aba !== "regras") {
    const notas = relatorio.aba === "notas";
    return {
      ano: estado.ano, mes: estado.mes, ir: mudarMes,
      meses: (notas ? notasEstado.dados?.competencias : extrato.dados?.meses) || [],
      nome: notas ? ["nota", "notas"] : ["lançamento", "lançamentos"], curto: notas ? null : ["lanç.", "lanç."],
      parada: notas && notasEstado.escopo !== "mes", // pesquisando no ano ou num período: o mês não vale
    };
  }
  if (estado.view === "tratamentos" && agenda.aba === "historico") {
    const [ano, mes] = fimDoHistorico();
    return { ano, mes, meses: agenda.historico?.contagem || [], nome: ["paciente veio", "pacientes vieram"], curto: ["veio", "vieram"],
      ir: irParaMesDoHistorico, ate: agenda.ano * 12 + agenda.mes - 1 };
  }
  return null;
}

modulos.roda = {
  ligar() {
    montarRoda();
    document.addEventListener("omac-mes", atualizarRoda);
    $("#bolha-mes").addEventListener("click", clicarNaBolhaDoMes);
    atualizarRoda();
  },
};

Object.assign(acoes, {
  "roda-antes": () => girarPara(Math.round(roda.mola.alvo) - 1),
  "roda-depois": () => girarPara(Math.round(roda.mola.alvo) + 1),
});

function atualizarRoda() {
  const f = fonteDaRoda();
  const caixa = $("#roda-caixa");
  const aparecendo = caixa.hidden && !!f;
  caixa.hidden = !f;
  if (!f || !f.ano) return;
  caixa.inert = !!f.parada || document.documentElement.dataset.lado === "1";
  roda.nome = f.nome;
  roda.curto = f.curto || f.nome;
  roda.contagem = new Map(f.meses.map(([a, m, n]) => [a * 12 + m - 1, n]));
  roda.pecas.forEach((p) => { p.indice = null; }); // as contagens mudaram: escreve de novo
  const alvo = f.ano * 12 + f.mes - 1;
  if (roda.espera) return desenharRoda(roda.mola.x); // ainda girando: quem manda é a mão
  if (aparecendo || !roda.mola.x) roda.mola.ja(alvo);
  else if (roda.mola.alvo !== alvo) roda.mola.para(alvo);
  else desenharRoda(roda.mola.x);
}

/* Gira já e só pede o mês quando a pessoa para: passar por cinco meses não lê os cinco. */
function girarPara(indice, v, esperar = 160) {
  const { ate } = fonteDaRoda() || {};
  if (ate != null) indice = Math.min(indice, ate); // depois do mês atual não há histórico: volta
  roda.mola.amort = v ? 0.84 : 1; // só quica se a mão jogou
  roda.mola.para(indice, v);
  clearTimeout(roda.espera);
  roda.espera = setTimeout(() => {
    roda.espera = 0;
    const f = fonteDaRoda();
    const [ano, mes] = deIndice(Math.round(roda.mola.alvo));
    if (f && (f.ano !== ano || f.mes !== mes)) f.ir(ano, mes);
  }, esperar);
}

function montarRoda() {
  const el = roda.el = $("#roda");
  // Duas fitas iguais: a de baixo apagada, e a de cima, maior, que só aparece dentro da lente.
  for (const [k, fita] of $$(".roda-fita", el).entries()) {
    for (let n = 0; n < 11; n++) {
      const span = Object.assign(document.createElement("span"), { className: "roda-mes" });
      span.append(document.createElement("b"), document.createElement("small"));
      fita.append(span);
      roda.pecas.push({ el: span, n, lente: k === 1, indice: null });
    }
  }
  for (let n = 0; n < 40; n++) {
    const i = document.createElement("i");
    if (n % 4 === 0) i.className = "m";
    el.firstElementChild.append(i);
    roda.pecas.push({ el: i, n: n / 4, traco: true });
  }
  roda.mola = new Mola(0, desenharRoda, { resposta: 0.42, amort: 0.84, eps: 0.0015 });

  let x0 = 0;
  arrastar(el, {
    folga: 3,
    comecar: () => { x0 = roda.mola.x; roda.mola.ja(x0); clearTimeout(roda.espera); roda.espera = -1; el.classList.add("pega"); },
    mover: (dx) => roda.mola.ja(x0 - dx / (raioDaRoda() * PASSO_DA_RODA)),
    soltar: ({ andou, vx, e }) => {
      el.classList.remove("pega");
      const porMes = raioDaRoda() * PASSO_DA_RODA;
      if (andou) return girarPara(Math.round(roda.mola.x - (vx * 0.249) / porMes), -vx / porMes, 60);
      const c = el.getBoundingClientRect();
      const clicado = Math.round(roda.mola.x + (e.clientX - c.left - c.width / 2) / porMes);
      const noMeio = clicado === Math.round(roda.mola.x);
      girarPara(clicado, 0, 0);
      if (noMeio && e.type === "pointerup") setTimeout(abrirBolhaDoMes, 0);
    },
  });
  let soma = 0;
  let zera = 0;
  el.addEventListener("wheel", (e) => {
    e.preventDefault();
    soma += e.deltaY || e.deltaX;
    if (Math.abs(soma) > 40) {
      girarPara(Math.round(roda.mola.alvo) + Math.sign(soma));
      soma = 0;
    }
    clearTimeout(zera);
    zera = setTimeout(() => { soma = 0; }, 200);
  }, { passive: false });
  el.addEventListener("keydown", (e) => {
    const passo = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1, PageUp: 12, PageDown: -12 }[e.key];
    if (passo) {
      e.preventDefault();
      girarPara(Math.round(roda.mola.alvo) + passo);
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      abrirBolhaDoMes();
    }
  });
  new ResizeObserver(() => { roda.largura = el.clientWidth; roda.rem = parseFloat(getComputedStyle(document.documentElement).fontSize); if (roda.largura) desenharRoda(roda.mola.x); }).observe(el);
}

function desenharRoda(p) {
  const R = raioDaRoda();
  const centro = Math.round(p);
  for (const peca of roda.pecas) {
    const i = centro - 5 + peca.n;
    const angulo = (i - p) * PASSO_DA_RODA;
    const s = peca.el.style;
    if (Math.abs(angulo) > 1.25) { s.visibility = "hidden"; continue; }
    s.visibility = "";
    const cos = Math.cos(angulo);
    if (peca.traco) {
      s.transform = `translateX(${Math.sin(angulo) * R}px)`;
      s.opacity = Math.max(0, cos * 1.4 - 0.5);
      continue;
    }
    if (peca.indice !== i) escreverMes(peca, i);
    s.transform = `translate(-50%, -50%) translateX(${Math.sin(angulo) * R * (peca.lente ? 1.12 : 1)}px) scaleX(${peca.lente ? 1 : cos})`;
    s.opacity = peca.lente ? 1 : Math.max(0, cos * 1.5 - 0.5);
  }
  const [ano, mes] = deIndice(centro);
  roda.el.setAttribute("aria-valuenow", String(centro));
  roda.el.setAttribute("aria-valuetext", `${MESES[mes - 1]} de ${ano}`);
}

function escreverMes(peca, i) {
  peca.indice = i;
  const [ano, mes] = deIndice(i);
  const n = roda.contagem.get(i);
  peca.el.firstChild.textContent = MESES[mes - 1].slice(0, 3).toLowerCase();
  peca.el.lastChild.textContent = peca.lente || mes === 1 || mes === 12 ? String(ano) : n ? plural(n, ...roda.curto) : "";
}

/* ---------- Bolha do mês: pular de ano ---------- */

function abrirBolhaDoMes() {
  roda.ano = deIndice(Math.round(roda.mola.alvo))[0];
  desenharBolhaDoMes();
  abrirBolha(roda.el, $("#bolha-mes"));
  $("#bolha-mes [aria-current]")?.focus({ preventScroll: true });
}

function desenharBolhaDoMes() {
  const atual = Math.round(roda.mola.alvo);
  $("#bolha-mes-ano").textContent = String(roda.ano);
  $("#bolha-mes-lista").replaceChildren(...MESES.map((nome, m) => {
    const i = roda.ano * 12 + m;
    const b = Object.assign(document.createElement("button"), { type: "button", textContent: nome.slice(0, 3) });
    const n = roda.contagem.get(i);
    b.append(texto("small", n ? String(n) : ""));
    b.setAttribute("aria-label", `${nome} de ${roda.ano}${n ? `, ${plural(n, ...roda.nome)}` : ""}`);
    b.dataset.indice = i;
    if (i === atual) b.setAttribute("aria-current", "true");
    b.disabled = i > (fonteDaRoda()?.ate ?? Infinity);
    return b;
  }));
}

function clicarNaBolhaDoMes(e) {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.passo) {
    roda.ano += Number(b.dataset.passo);
    return desenharBolhaDoMes();
  }
  $("#bolha-mes").hidePopover();
  girarPara(Number(b.dataset.indice), 0, 0);
  roda.el.focus({ preventScroll: true });
}

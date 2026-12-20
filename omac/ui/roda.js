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
  const aparecendo = !gaveta.aberta && !!f;
  if (gaveta.aberta !== !!f) moverGaveta(!!f);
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

/* ---------- A gaveta: a folha desce e descobre a roda, ou sobe e cobre ----------
 * A tela já fica montada no lugar final; só a folha desliza (transform). `mola.x` é quanto ela
 * desceu a partir da posição sem roda, então trocar de aba no meio inverte dali mesmo.
 * A roda surge do fundo junto: opacidade e tamanho saem da mesma mola. */
const gaveta = { aberta: false, curso: 0, mola: null, cheia: 1 };

/* Quanto a folha desce: a altura da roda menos a folga que a folha já tem em cima (.625rem). */
const cursoDaGaveta = () => $("#roda-caixa").offsetHeight - 0.625 * parseFloat(getComputedStyle(document.documentElement).fontSize);

function moverGaveta(abrir) {
  const caixa = $("#roda-caixa");
  if (!estado.viewAnterior || semAnimacao()) { // a primeira tela já abre pronta
    gaveta.aberta = abrir;
    if (gaveta.mola) return gaveta.mola.ja(abrir ? 1 : 0); // e se estava andando, arruma
    caixa.hidden = !abrir;
    return;
  }
  const app = $(".app");
  const andando = app.classList.contains("gaveta");
  gaveta.mola ??= new Mola(0, porGaveta, { resposta: 0.36 });
  const antes = andando ? gaveta.mola.x : gaveta.aberta ? cursoDaGaveta() : 0;
  if (!abrir && !andando) gaveta.cheia = Number(getComputedStyle(caixa).opacity); // parada, ela já é mais clara
  gaveta.aberta = abrir;
  caixa.hidden = false;
  caixa.inert = !abrir;
  caixa.classList.toggle("saindo", !abrir);
  gaveta.curso = cursoDaGaveta();
  app.classList.add("gaveta");
  app.style.setProperty("--curso", abrir ? `${gaveta.curso}px` : "0px");
  $(`#view-${estado.view}`).style.setProperty("--vem", 0); // quem se mexe é a folha, não o conteúdo dela
  gaveta.mola.x = antes;
  gaveta.mola.para(abrir ? gaveta.curso : 0);
  porGaveta(antes); // já no lugar de onde sai, antes do primeiro quadro
}

function porGaveta(x) {
  const { mola, aberta, curso } = gaveta;
  const caixa = $("#roda-caixa");
  if (Mola.todas.has(mola)) {
    const p = Math.min(1, Math.max(0, x / curso));
    if (aberta) gaveta.cheia = caixa.inert ? 0.45 : 1;
    caixa.style.opacity = p * p * gaveta.cheia; // ao quadrado: surge depois da folha e some antes dela
    caixa.style.transform = `scale(${0.9 + 0.1 * p})`;
    $(".folha").style.transform = `translateY(${x - (aberta ? curso : 0)}px)`;
    return;
  }
  caixa.hidden = !aberta;
  caixa.style.opacity = caixa.style.transform = "";
  caixa.classList.remove("saindo");
  $(".app").classList.remove("gaveta");
  $(".folha").style.transform = "";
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

/* ---------- O vidro da lente ----------
 * Fica parado no centro, por cima dos meses: a borda entorta o que passa embaixo (refração), ele
 * cresce quando é apertado e estica com a velocidade da roda, assentando com um leve balanço.
 * Só na escolha "Vidro" (Configurações → Geral); na "Sólida", no Otimizado e no alto contraste fica parada. */
const vidro = { el: null, cima: null, aperto: null, estica: null, medida: "", volta: 0, antes: [0, 0] };

function montarVidro() {
  vidro.el = $(".roda-lente", roda.el);
  vidro.cima = $(".roda-cima", roda.el);
  vidro.aperto = new Mola(0, porVidro, { resposta: 0.26, amort: 0.7, eps: 0.004 });
  vidro.estica = new Mola(0, porVidro, { resposta: 0.34, amort: 0.5, eps: 0.002 });
}

const comVidro = () => document.documentElement.dataset.lente === "vidro" && document.documentElement.dataset.contraste !== "alto" && !semAnimacao();
const apertarVidro = (quanto) => vidro.aperto.para(comVidro() ? quanto : 0);

/* A velocidade sai do desenho, e não da mola, para valer também com a mão arrastando. */
function esticarVidro(p) {
  const agora = performance.now();
  const [px, quando] = vidro.antes;
  const dt = agora - quando;
  if (dt < 4) return;
  vidro.antes = [p, agora];
  const v = dt < 100 ? (Math.abs(p - px) * raioDaRoda() * PASSO_DA_RODA * 1000) / dt : 0; // px/s
  vidro.estica.para(comVidro() ? Math.min(v / 7000, 0.15) : 0);
  clearTimeout(vidro.volta);
  if (v) vidro.volta = setTimeout(() => vidro.estica.para(0), 50); // a mão parou sem soltar
}

function porVidro() {
  const { el, cima, aperto, estica } = vidro;
  const sx = 1 + aperto.x * 0.14 + estica.x;
  const sy = 1 + aperto.x * 0.14 - estica.x * 0.5;
  const parado = sx === 1 && sy === 1;
  el.style.scale = parado ? "" : `${sx} ${sy}`;
  // O mês grande aparece até a borda do vidro, do tamanho que ele estiver.
  const x = (cima.offsetWidth - el.offsetWidth * sx) / 2;
  const y = (el.offsetHeight * (1 - sy)) / 2;
  const pe = cima.offsetHeight - el.offsetTop - el.offsetHeight;
  cima.style.clipPath = parado ? "" : `inset(${el.offsetTop + y}px ${x}px ${pe + y}px round 1.8rem)`;
}

/* Refração: um mapa de deslocamento com a forma do vidro. Só a borda puxa o fundo; o meio fica nítido. */
function fazerRefracao() {
  const [w, h] = [vidro.el.offsetWidth, vidro.el.offsetHeight];
  if (!w || vidro.medida === `${w}x${h}`) return;
  vidro.medida = `${w}x${h}`;
  const r = Math.min(1.8 * roda.rem, h / 2);
  const borda = 0.2 * h;
  const fino = 2; // o mapa com o dobro dos pontos: sem serrilhado na borda
  const tela = Object.assign(document.createElement("canvas"), { width: w * fino, height: h * fino });
  const desenho = tela.getContext("2d");
  const mapa = desenho.createImageData(w * fino, h * fino);
  for (let j = 0, k = 0; j < h * fino; j++) {
    for (let i = 0; i < w * fino; i++, k += 4) {
      const px = (i + 0.5) / fino - w / 2;
      const py = (j + 0.5) / fino - h / 2;
      const qx = Math.abs(px) - (w / 2 - r);
      const qy = Math.abs(py) - (h / 2 - r);
      const [ax, ay] = [Math.max(qx, 0), Math.max(qy, 0)];
      const l = Math.hypot(ax, ay);
      const dentro = r - l - Math.min(Math.max(qx, qy), 0); // distância até a borda
      const [nx, ny] = l > 0 ? [ax / l, ay / l] : qx > qy ? [1, 0] : [0, 1];
      const t = Math.min(Math.max(1 - dentro / borda, 0), 1);
      const f = t * t;
      mapa.data[k] = 128 - Math.sign(px) * nx * f * 127;
      mapa.data[k + 1] = 128 - Math.sign(py) * ny * f * 127;
      mapa.data[k + 2] = 128;
      mapa.data[k + 3] = 255;
    }
  }
  desenho.putImageData(mapa, 0, 0);
  $("#vidro-filtro")?.remove();
  document.body.insertAdjacentHTML("beforeend", `<svg id="vidro-filtro" width="0" height="0" style="position:absolute" aria-hidden="true"><filter id="f-vidro" x="0" y="0" width="${w}" height="${h}" filterUnits="userSpaceOnUse" primitiveUnits="userSpaceOnUse" color-interpolation-filters="sRGB"><feImage href="${tela.toDataURL()}" x="0" y="0" width="${w}" height="${h}" result="m" preserveAspectRatio="none"/><feDisplacementMap in="SourceGraphic" in2="m" scale="${0.12 * h}" xChannelSelector="R" yChannelSelector="G"/></filter></svg>`);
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
  montarVidro();

  let x0 = 0;
  arrastar(el, {
    folga: 3,
    comecar: (e) => { const l = vidro.el.getBoundingClientRect(); apertarVidro(e.clientX > l.left && e.clientX < l.right ? 1 : 0.4); x0 = roda.mola.x; roda.mola.ja(x0); clearTimeout(roda.espera); roda.espera = -1; el.classList.add("pega"); },
    mover: (dx) => roda.mola.ja(x0 - dx / (raioDaRoda() * PASSO_DA_RODA)),
    soltar: ({ andou, vx, e }) => {
      apertarVidro(0);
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
  new ResizeObserver(() => { roda.largura = el.clientWidth; roda.rem = parseFloat(getComputedStyle(document.documentElement).fontSize); if (roda.largura) { desenharRoda(roda.mola.x); fazerRefracao(); } }).observe(el);
}

function desenharRoda(p) {
  const R = raioDaRoda();
  const centro = Math.round(p);
  esticarVidro(p);
  for (const peca of roda.pecas) {
    const i = centro - 5 + peca.n;
    const angulo = (i - p) * PASSO_DA_RODA;
    const s = peca.el.style;
    if (Math.abs(angulo) > 1.25) { s.visibility = "hidden"; continue; }
    s.visibility = "";
    const cos = Math.cos(angulo);
    if (peca.traco) {
      s.transform = `translateX(${Math.sin(angulo) * R}px)`;
      const atras = Math.abs(Math.sin(angulo) * R) < roda.rem * 0.5; // atrás da marca da lente
      s.opacity = atras ? 0 : Math.max(0, cos * 1.4 - 0.5);
      continue;
    }
    if (peca.indice !== i) escreverMes(peca, i);
    s.transform = `translate(-50%, -50%) translateX(${Math.sin(angulo) * R * (peca.lente ? 1.12 : 1)}px) scaleX(${peca.lente ? 1 : cos})`;
    // O mês pequeno apaga ao entrar na lente: lá dentro quem aparece é o grande (no vidro, dá para ver).
    const fora = Math.min(1, Math.max(0, (Math.abs(Math.sin(angulo) * R) / roda.rem - 4.6) / 1.6));
    s.opacity = peca.lente ? 1 : Math.max(0, cos * 1.5 - 0.5) * fora;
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

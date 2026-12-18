/* OMAC — as peças do visual que valem para todas as telas:
 *   - a gota que desliza para a opção escolhida (.escolhas e o menu lateral);
 *   - a barra de rolagem da folha;
 *   - a bolha (popover) que nasce do botão clicado;
 *   - o cabeçalho de cada tela, que encolhe ao rolar.
 * Se este arquivo falhar, a tela continua funcionando: a opção escolhida fica marcada pelo CSS. */
"use strict";

modulos.visual = {
  ligar() {
    ligarJanelas();
    ligarGotas();
    ligarCabecalhos();
    ligarRolagem($("#conteudo"));
    for (const faixa of $$('input[type="range"]')) {
      const encher = () => faixa.style.setProperty("--cheio", `${((faixa.value - faixa.min) / (faixa.max - faixa.min)) * 100}%`);
      faixa.addEventListener("input", encher);
      faixa.encher = encher;
      encher();
    }
  },
  aoAplicarConfig() { $$('input[type="range"]').forEach((f) => f.encher?.()); },
};

Object.assign(acoes, {
  // data-alvo: o id da bolha de explicação (um popover no index.html).
  bolha: (alvo) => abrirBolha(alvo, document.getElementById(alvo.dataset.alvo)),
});

/* ---------- Janelas e folha ---------- */

/* Toda janela cresce a partir do que a pessoa clicou (ou do botão com o foco, no teclado) e, ao
 * fechar, volta para lá (janelas.css). A conta é a partir do centro, onde a janela fica. */
function ligarJanelas() {
  let clique = null;
  document.addEventListener("pointerdown", (e) => { clique = [e.clientX, e.clientY]; }, { capture: true, passive: true });
  document.addEventListener("keydown", () => { clique = null; }, { capture: true, passive: true });
  const abrir = HTMLDialogElement.prototype.showModal;
  HTMLDialogElement.prototype.showModal = function () {
    const foco = document.activeElement;
    const r = !clique && foco && foco !== document.body ? foco.getBoundingClientRect() : null;
    const [x, y] = clique || (r ? [r.left + r.width / 2, r.top + r.height / 2] : [innerWidth / 2, innerHeight / 2]);
    this.style.setProperty("--de-x", `calc(50% + ${Math.round(x - innerWidth / 2)}px)`);
    this.style.setProperty("--de-y", `calc(50% + ${Math.round(y - innerHeight / 2)}px)`);
    return abrir.call(this);
  };
}

/* Trocou o mês: a lista chega do mesmo lado que a roda girou (sentido > 0 = mês à frente). */
function acompanharRoda(sentido, ...elementos) {
  if (!sentido || semAnimacao()) return;
  const de = { opacity: 0.15, translate: `${sentido > 0 ? 1.25 : -1.25}rem 0` };
  for (const el of elementos) if (!el.hidden) el.animate([de, { opacity: 1, translate: "0 0" }], { duration: 220, easing: "cubic-bezier(.2, .8, .2, 1)" });
}

/* ---------- Gota ---------- */

const SELETOR_GOTA = ".escolhas:not(.escolhas-cartao), .menu";

/* O menu tem uma tela aberta (aria-current); as escolhas, uma opção apertada. Nenhuma ou várias
 * apertadas: sem gota, e o CSS pinta cada uma. */
function escolhidaDa(caixa) {
  const marcadas = caixa.matches(".menu")
    ? caixa.querySelectorAll('.menu-item[aria-current="page"]')
    : caixa.querySelectorAll('.escolha[aria-pressed="true"]');
  return marcadas.length === 1 ? marcadas[0] : null;
}

function porGota(caixa, deslizar) {
  const b = escolhidaDa(caixa);
  if (!b || !b.offsetWidth) {
    if (caixa.offsetWidth) caixa.classList.remove("com-gota", "gota-anda");
    return;
  }
  // Só desliza se já havia gota: a primeira vez aparece no lugar.
  caixa.classList.toggle("gota-anda", deslizar && caixa.classList.contains("com-gota"));
  const base = caixa.getBoundingClientRect();
  const r = b.getBoundingClientRect();
  const z = caixa.offsetWidth / base.width || 1; // a janela pode estar crescendo (animação de abrir)
  const s = caixa.style;
  s.setProperty("--gx", `${(r.left - base.left) * z - caixa.clientLeft + caixa.scrollLeft}px`);
  s.setProperty("--gy", `${(r.top - base.top) * z - caixa.clientTop + caixa.scrollTop}px`);
  s.setProperty("--gw", `${b.offsetWidth}px`);
  s.setProperty("--gh", `${b.offsetHeight}px`);
  caixa.classList.add("com-gota");
}

function ligarGotas() {
  const tamanho = new ResizeObserver((itens) => requestAnimationFrame(() => itens.forEach((i) => porGota(i.target, false))));
  const conhecer = (caixa) => {
    if (caixa.dataset.gota) return;
    caixa.dataset.gota = "1";
    tamanho.observe(caixa);
    if (!caixa.matches(".menu")) arrastarGota(caixa);
  };
  $$(SELETOR_GOTA).forEach(conhecer);
  new MutationObserver((mudancas) => {
    const mexidas = new Map(); // caixa → desliza?
    for (const m of mudancas) {
      const caixa = m.target.closest?.(SELETOR_GOTA);
      if (caixa) mexidas.set(caixa, mexidas.get(caixa) || m.type === "attributes");
      for (const n of m.addedNodes) {
        if (n.nodeType !== 1) continue;
        if (n.matches(SELETOR_GOTA)) conhecer(n);
        n.querySelectorAll(SELETOR_GOTA).forEach(conhecer);
      }
    }
    for (const [caixa, desliza] of mexidas) porGota(caixa, desliza);
  }).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["aria-pressed", "aria-current", "data-menu-editando"] });
}

/* Pegar a gota e levar até outra opção: ao soltar, é o mesmo que clicar nela. */
function arrastarGota(caixa) {
  let atual = null;
  let x0 = 0;
  arrastar(caixa, {
    comecar: (e) => {
      atual = escolhidaDa(caixa);
      x0 = atual?.offsetLeft ?? 0;
      return !!atual && e.target.closest(".escolha") === atual;
    },
    mover: (dx) => {
      caixa.classList.add("gota-presa");
      const x = elastico(x0 + dx, 2, caixa.clientWidth - atual.offsetWidth - 2, 24);
      caixa.style.setProperty("--gx", `${x}px`);
    },
    soltar: ({ andou, vx }) => {
      if (!andou) return;
      const centro = parseFloat(caixa.style.getPropertyValue("--gx")) + atual.offsetWidth / 2 + Math.max(-45, Math.min(45, vx * 0.07));
      const mesmaLinha = [...caixa.querySelectorAll(".escolha:not(:disabled)")].filter((b) => b.offsetTop === atual.offsetTop);
      const longe = (b) => Math.abs(b.offsetLeft + b.offsetWidth / 2 - centro);
      const perto = mesmaLinha.reduce((a, b) => (longe(b) < longe(a) ? b : a), atual);
      caixa.classList.remove("gota-presa");
      if (perto === atual) return porGota(caixa, true);
      setTimeout(() => {
        perto.click();
        porGota(caixa, true); // a ação pode demorar (ou não trocar): a gota volta para a que vale
      }, 0);
    },
  });
}

/* ---------- Cabeçalho ---------- */

/* O título das colunas gruda logo abaixo do cabeçalho da tela, que muda de altura (texto maior,
 * botões em duas linhas). Cabeçalho alto demais para a janela: para de grudar. */
function ligarCabecalhos() {
  const conteudo = $("#conteudo");
  const medir = new ResizeObserver((itens) => requestAnimationFrame(() => {
    for (const { target } of itens) {
      const alto = target.offsetHeight;
      if (!alto) continue;
      const view = target.closest(".view");
      view.style.setProperty("--topo", `${alto}px`);
      view.classList.toggle("topo-solto", alto > conteudo.clientHeight * 0.3);
      $(".folha").style.setProperty("--topo", `${alto}px`);
    }
  }));
  $$(".view > .topo").forEach((t) => medir.observe(t));
  conteudo.addEventListener("scroll", () => conteudo.classList.toggle("rolou", conteudo.scrollTop > 12), { passive: true });
}

/* ---------- Barra de rolagem da folha ----------
 * A rolagem continua a do navegador (rodinha, teclado, toque): só o desenho e o arrastar são daqui.
 * Em Atendimentos, o balão diz a data de onde a lista está. */
function ligarRolagem(el) {
  const trilho = Object.assign(document.createElement("div"), { className: "rolagem" });
  trilho.setAttribute("aria-hidden", "true");
  trilho.innerHTML = '<div class="rolagem-polegar"><span class="rolagem-balao"></span></div>';
  el.after(trilho);
  const polegar = trilho.firstChild;
  const balao = polegar.firstChild;
  let curso = 0;
  let some = 0;
  const por = () => {
    const max = el.scrollHeight - el.clientHeight;
    polegar.style.transform = `translateY(${max > 0 ? (el.scrollTop / max) * curso : 0}px)`;
  };
  const medir = () => {
    trilho.hidden = el.scrollHeight <= el.clientHeight + 1;
    if (trilho.hidden) return;
    const alto = trilho.clientHeight;
    const tamanho = Math.max(48, (alto * el.clientHeight) / el.scrollHeight);
    curso = alto - tamanho;
    polegar.style.height = `${tamanho}px`;
    por();
  };
  const falar = () => {
    const frase = dataNoAltoDaLista();
    balao.textContent = frase;
    balao.hidden = !frase;
  };
  el.addEventListener("scroll", () => {
    por();
    trilho.classList.add("ativa");
    clearTimeout(some);
    some = setTimeout(() => trilho.classList.remove("ativa"), 900);
  }, { passive: true });
  let base = 0;
  arrastar(polegar, {
    folga: 0,
    comecar: () => { base = el.scrollTop; trilho.classList.add("pega"); falar(); },
    mover: (_dx, dy) => { el.scrollTop = base + (dy / curso) * (el.scrollHeight - el.clientHeight); falar(); },
    soltar: () => trilho.classList.remove("pega"),
  });
  trilho.addEventListener("pointerdown", (e) => {
    if (e.target !== trilho) return;
    const acima = e.clientY < polegar.getBoundingClientRect().top;
    el.scrollBy({ top: (acima ? -1 : 1) * el.clientHeight * 0.85, behavior: semAnimacao() ? "auto" : "smooth" });
  });
  trilho.addEventListener("wheel", (e) => { el.scrollTop += e.deltaY; }, { passive: true });
  const tamanho = new ResizeObserver(() => requestAnimationFrame(medir));
  tamanho.observe(el);
  $$(".view", el).forEach((v) => tamanho.observe(v));
}

function dataNoAltoDaLista() {
  if (estado.view !== "atendimentos" || $("#pg-caixa").hidden) return "";
  const linha = $("#pg-caixa thead").getBoundingClientRect().bottom;
  const tr = $$("#pg-corpo tr").find((l) => l.getBoundingClientRect().bottom > linha + 4);
  return tr?.querySelector(".c-data")?.lastChild?.textContent.slice(0, 5) || "";
}

/* ---------- Balão: o texto inteiro por cima, sem mexer na lista ----------
 *
 * Aparece ao parar o mouse (ou chegar com o teclado) num texto cortado (.corta) ou num valor curto
 * (data-balao). Passando de um para outro, o seguinte abre na hora. */
modulos.balao = {
  ligar() {
    const el = $("#balao");
    let alvo = null, espera = 0, fechouEm = 0;
    const fechar = () => {
      clearTimeout(espera);
      alvo = null;
      if (el.matches(":popover-open")) { el.hidePopover(); fechouEm = performance.now(); }
    };
    const abrir = () => {
      if (!alvo?.isConnected) return;
      el.textContent = alvo.dataset.balao || alvo.textContent;
      const a = alvo.getBoundingClientRect();
      el.showPopover();
      const [w, h] = [el.offsetWidth, el.offsetHeight];
      const emCima = a.top > h + 12;
      const x = Math.max(12, Math.min(innerWidth - w - 12, alvo.dataset.balao ? a.right - w + 12 : a.left - 12));
      Object.assign(el.style, { left: `${x}px`, top: `${emCima ? a.top - h - 6 : a.bottom + 6}px`, transformOrigin: `${a.left + Math.min(a.width, w) / 2 - x}px ${emCima ? h : 0}px` });
    };
    const ver = (e) => {
      const novo = e.target.closest?.("[data-balao], .corta");
      if (novo === alvo) return;
      fechar();
      if (!novo || (!novo.dataset.balao && novo.scrollWidth <= novo.clientWidth)) return;
      alvo = novo;
      if (performance.now() - fechouEm < 300) abrir();
      else espera = setTimeout(abrir, 220);
    };
    document.addEventListener("pointerover", ver);
    document.addEventListener("focusin", ver);
    document.addEventListener("focusout", fechar);
    document.documentElement.addEventListener("pointerleave", fechar);
    for (const tipo of ["pointerdown", "scroll", "wheel"]) document.addEventListener(tipo, fechar, { capture: true, passive: true });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") fechar(); });
  },
};

/* ---------- Bolha ---------- */

/* `el`: um elemento com o atributo popover (o navegador fecha com Esc ou clicando fora). Abre
 * embaixo do botão, ou em cima se não couber, crescendo a partir dele. */
function abrirBolha(ancora, el) {
  if (el.fechouAgora === ancora) return; // o clique que fechou não abre de novo
  el.style.visibility = "hidden";
  el.showPopover();
  const a = ancora.getBoundingClientRect();
  const [w, h] = [el.offsetWidth, el.offsetHeight];
  const embaixo = a.bottom + h + 16 < innerHeight || a.top < h + 16;
  const x = Math.max(12, Math.min(innerWidth - w - 12, a.left + a.width / 2 - w / 2));
  const y = Math.max(12, Math.min(innerHeight - h - 12, embaixo ? a.bottom + 8 : a.top - h - 8));
  Object.assign(el.style, { left: `${x}px`, top: `${y}px`, transformOrigin: `${a.left + a.width / 2 - x}px ${embaixo ? 0 : h}px`, visibility: "" });
  ancora.setAttribute("aria-expanded", "true");
  el.addEventListener("toggle", (e) => {
    if (e.newState !== "closed") return;
    ancora.setAttribute("aria-expanded", "false");
    el.fechouAgora = ancora;
    setTimeout(() => { el.fechouAgora = null; }, 250);
  }, { once: true });
}

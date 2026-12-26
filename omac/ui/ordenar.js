/* OMAC — mudar de lugar arrastando, como os ícones do celular (cartões do Início e menu lateral).
 *
 * O item levanta e segue o mouse; os outros deslizam e abrem espaço onde ele vai cair. Soltou,
 * encaixa; Esc devolve ao lugar. O item já está no lugar novo dentro da página o tempo todo: o que
 * se vê é só um deslocamento (translate) por cima, com as molas de fisica.js.
 *
 * Ao levantar, o item passa por todos os lugares possíveis e anota onde ficaria em cada um. Durante
 * o arrasto vale o lugar mais perto dele: a escolha não depende dos outros, que estão andando. */
"use strict";

/* `caixa` não sai do lugar e segura os itens; tudo é medido a partir do offsetParent deles.
 *   ativo()    → dá para arrastar agora?
 *   pegar(e)   → o item sob o mouse, ou nada
 *   lugares(item) → [{ pai, antes }] (antes: null = no fim)
 *   andam()    → quem desliza para abrir espaço
 *   rola       → quem rola quando o mouse chega perto da borda
 *   aoLevantar(), aoSoltar(mudou), aoPousar() */
function ordenar(caixa, { ativo, pegar, lugares, andam, rola, soVertical = false, aoLevantar, aoSoltar, aoPousar }) {
  const BORDA = 56; // px perto da borda em que a tela rola
  const molas = new WeakMap(); // elemento → { x, y }
  let d = null; // o arrasto de agora
  let candidato = null;

  const lugarDe = (el) => [el.offsetLeft, el.offsetTop];
  const molasDe = (el) => {
    if (!molas.has(el)) {
      const m = {};
      const por = () => {
        const [x, y] = [m.x?.x || 0, m.y?.x || 0];
        el.style.translate = x || y ? `${x}px ${y}px` : "";
        if (el.classList.contains("pousando") && !x && !y) {
          el.classList.remove("pousando");
          aoPousar?.();
        }
      };
      m.x = new Mola(0, por, { resposta: 0.32 });
      m.y = new Mola(0, por, { resposta: 0.32 });
      molas.set(el, m);
    }
    return molas.get(el);
  };

  /* Muda a página de uma vez e deixa cada um sair de onde estava na tela. */
  function mudarDeLugar({ pai, antes }) {
    const outros = andam().filter((el) => el !== d.item);
    const de = outros.map(lugarDe);
    pai.insertBefore(d.item, antes);
    outros.forEach((el, i) => {
      const [x, y] = lugarDe(el);
      const [dx, dy] = [de[i][0] - x, de[i][1] - y];
      if (!dx && !dy) return;
      const m = molasDe(el);
      m.x.amort = m.y.amort = 1; // abrir espaço não quica
      m.x.x += dx;
      m.y.x += dy;
      m.x.para(0);
      m.y.para(0);
    });
  }

  function levantar(item) {
    const casa = { pai: item.parentNode, antes: item.nextSibling };
    const m = molasDe(item);
    const [x, y] = lugarDe(item);
    // Pego de novo enquanto ainda voltava: sai de onde está na tela.
    d = { item, casa, x0: x + m.x.x, y0: y + m.y.x, rolado: rola.scrollTop, dx: 0, dy: 0, my: 0, quadro: 0 };
    d.vagas = lugares(item).map((vaga) => {
      vaga.pai.insertBefore(item, vaga.antes);
      const [vx, vy] = lugarDe(item);
      return { ...vaga, x: vx, y: vy };
    });
    casa.pai.insertBefore(item, casa.antes);
    d.vaga = d.vagas.find((v) => v.x === x && v.y === y) || null;
    const xs = d.vagas.map((v) => v.x);
    const ys = d.vagas.map((v) => v.y);
    d.limites = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    for (const mola of [m.x, m.y]) mola.ja(mola.x);
    item.classList.remove("pousando");
    item.classList.add("no-ar");
    document.documentElement.classList.add("arrastando");
    document.addEventListener("keydown", aoTeclar, true);
    aoLevantar?.();
  }

  function seguir() {
    const [x1, x2, y1, y2] = d.limites;
    const x = soVertical ? elastico(d.x0 + d.dx, d.x0, d.x0, 16) : elastico(d.x0 + d.dx, x1, x2, 40);
    const y = elastico(d.y0 + d.dy + rola.scrollTop - d.rolado, y1, y2, 24);
    const longe = (v) => Math.hypot(soVertical ? 0 : v.x - x, v.y - y);
    const perto = d.vagas.reduce((a, b) => (longe(b) < longe(a) ? b : a));
    // Só troca quando o outro lugar ganha com folga: na metade do caminho a mão treme.
    if (perto !== d.vaga && (!d.vaga || longe(perto) + 6 < longe(d.vaga))) {
      d.vaga = perto;
      mudarDeLugar(perto);
    }
    const [lx, ly] = lugarDe(d.item);
    const m = molasDe(d.item);
    m.x.ja(x - lx);
    m.y.ja(y - ly);
  }

  /* Perto da borda, rola cada vez mais rápido, mesmo com o mouse parado. */
  function rolar() {
    d.quadro = 0;
    const r = rola.getBoundingClientRect();
    const falta = d.my < r.top + BORDA ? d.my - r.top - BORDA : d.my > r.bottom - BORDA ? d.my - r.bottom + BORDA : 0;
    if (!falta) return;
    const antes = rola.scrollTop;
    rola.scrollTop += Math.sign(falta) * Math.ceil(Math.min(Math.abs(falta) / BORDA, 1) * 14);
    if (rola.scrollTop === antes) return;
    seguir();
    d.quadro = requestAnimationFrame(rolar);
  }

  function largar(desistiu, vx = 0, vy = 0) {
    const { item, casa, quadro } = d;
    cancelAnimationFrame(quadro);
    document.removeEventListener("keydown", aoTeclar, true);
    document.documentElement.classList.remove("arrastando");
    const m = molasDe(item);
    const saiu = () => item.parentNode !== casa.pai || item.nextSibling !== casa.antes;
    if (desistiu && saiu()) {
      const [x, y] = lugarDe(item);
      mudarDeLugar(casa);
      const [nx, ny] = lugarDe(item);
      m.x.x += x - nx;
      m.y.x += y - ny;
    }
    const mudou = saiu();
    d = null;
    item.classList.remove("no-ar");
    item.classList.add("pousando");
    // O balanço vem do empurrão da mão; desistir volta sem balanço.
    for (const [mola, v] of [[m.x, vx], [m.y, vy]]) {
      mola.amort = desistiu ? 1 : 0.78;
      mola.para(0, desistiu ? 0 : Math.max(-1500, Math.min(1500, v)));
    }
    aoSoltar(mudou);
  }

  function aoTeclar(e) {
    if (e.key !== "Escape") return;
    e.preventDefault();
    e.stopPropagation();
    candidato = null; // o resto deste gesto, até soltar o botão, não faz nada
    largar(true);
  }

  arrastar(caixa, {
    comecar: (e) => {
      candidato = !d && ativo() ? pegar(e) : null;
      return !!candidato;
    },
    mover: (dx, dy, e) => {
      if (!candidato) return;
      if (!d) levantar(candidato);
      d.dx = dx;
      d.dy = dy;
      d.my = e.clientY;
      seguir();
      if (!d.quadro) d.quadro = requestAnimationFrame(rolar);
    },
    soltar: ({ vx, vy, e }) => {
      if (d) largar(e.type === "pointercancel", soVertical ? 0 : vx, vy);
      candidato = null;
    },
  });
  // O arrastar do próprio navegador (imagens, links) tomaria o mouse no meio.
  caixa.addEventListener("dragstart", (e) => { if (ativo()) e.preventDefault(); });
}

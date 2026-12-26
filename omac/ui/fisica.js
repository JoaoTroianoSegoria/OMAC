/* OMAC — física das peças que se mexem: molas que podem ser interrompidas a qualquer momento e o
 * arrastar 1:1 com a velocidade do soltar. Sem animação (Otimizado, Reduzir animações), vai direto.
 * resposta = rapidez (s); amort = 1 para sem quique, menor que 1 quica. */
"use strict";

class Mola {
  static todas = new Set();
  static quadro = 0;
  static ultimo = 0;

  constructor(x, aplicar, { resposta = 0.35, amort = 1, eps = 0.1 } = {}) {
    Object.assign(this, { x, v: 0, alvo: x, aplicar, resposta, amort, eps });
  }

  static passo(t) {
    const dt = Math.min(Math.max((t - Mola.ultimo) / 1000, 0.001), 0.05);
    Mola.ultimo = t;
    for (const m of [...Mola.todas]) m.anda(dt);
    Mola.quadro = Mola.todas.size ? requestAnimationFrame(Mola.passo) : 0;
  }

  para(alvo, v = this.v) {
    this.alvo = alvo;
    this.v = v;
    if (semAnimacao()) return this.ja(alvo);
    Mola.todas.add(this);
    if (!Mola.quadro) {
      Mola.ultimo = performance.now();
      Mola.quadro = requestAnimationFrame(Mola.passo);
    }
  }

  ja(x) {
    this.x = this.alvo = x;
    this.v = 0;
    Mola.todas.delete(this);
    this.aplicar(x);
  }

  anda(dt) {
    const n = Math.ceil(dt / 0.004);
    const h = dt / n;
    const w = (2 * Math.PI) / this.resposta;
    for (let i = 0; i < n; i++) {
      this.v += (w * w * (this.alvo - this.x) - 2 * this.amort * w * this.v) * h;
      this.x += this.v * h;
    }
    if (Math.abs(this.alvo - this.x) < this.eps && Math.abs(this.v) < this.eps * 10) return this.ja(this.alvo);
    this.aplicar(this.x);
  }
}

/* Passou do limite: segue a mão cada vez menos, em vez de parar seco. */
function elastico(x, min, max, folga = 60) {
  const sobra = x < min ? x - min : x > max ? x - max : 0;
  return x - sobra + (sobra * folga * 0.55) / (folga + 0.55 * Math.abs(sobra));
}

/* Só vira arrasto depois de alguns pixels; antes disso é clique. `comecar` devolve false para
 * não pegar. O soltar de um arrasto não vira clique no que estiver embaixo. */
function arrastar(el, { comecar, mover, soltar, folga = 5 }) {
  el.addEventListener("pointerdown", (e) => {
    if (e.button || comecar?.(e) === false) return;
    const [x0, y0] = [e.clientX, e.clientY];
    let andou = false;
    let rastro = [];
    const mexeu = (m) => {
      if (m.pointerId !== e.pointerId) return;
      const [dx, dy] = [m.clientX - x0, m.clientY - y0];
      if (!andou && Math.hypot(dx, dy) < folga) return;
      if (!andou) {
        andou = true;
        el.setPointerCapture(e.pointerId);
      }
      rastro.push([m.timeStamp, m.clientX, m.clientY]);
      rastro = rastro.filter((p) => m.timeStamp - p[0] < 90);
      mover(dx, dy, m);
    };
    const fim = (u) => {
      if (u.pointerId !== e.pointerId) return;
      window.removeEventListener("pointermove", mexeu);
      window.removeEventListener("pointerup", fim);
      window.removeEventListener("pointercancel", fim);
      const [a, b] = [rastro[0], rastro[rastro.length - 1]];
      const dt = a && b && b[0] > a[0] && u.timeStamp - b[0] < 80 ? (b[0] - a[0]) / 1000 : 0;
      if (andou) {
        const engolir = (c) => { c.stopPropagation(); c.preventDefault(); };
        el.addEventListener("click", engolir, { capture: true, once: true });
        setTimeout(() => el.removeEventListener("click", engolir, true), 0);
      }
      soltar?.({ andou, vx: dt ? (b[1] - a[1]) / dt : 0, vy: dt ? (b[2] - a[2]) / dt : 0, e: u });
    };
    // Na janela, e não no elemento: um primeiro movimento rápido já sai de cima dele.
    window.addEventListener("pointermove", mexeu);
    window.addEventListener("pointerup", fim);
    window.addEventListener("pointercancel", fim);
  });
}

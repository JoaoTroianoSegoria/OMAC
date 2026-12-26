/* OMAC — núcleo da interface: configurações, navegação, avisos e ações.
 *
 * Fala com o Python por window.pywebview.api.<método>(), que devolve uma
 * Promise. Erros do Python chegam como { erro: "mensagem" }.
 *
 * Cada módulo (notas.js, extrato.js…) se registra assim:
 *   modulos.nome = { aoMostrar() {}, aoSair() {}, carregar() {}, ligar() {}, aoIniciar() {}, aoAplicarConfig(cfg) {},
 *                    antesDeMostrar(aba) {}, irParaAba(aba) {} };   // nome = data-view do menu
 *   Object.assign(acoes, { "minha-acao": (alvo) => {} }); // data-acao dos botões
 *   registrarWidget("id", { icone: "i-...", desenhar(corpo, dados, painel) {} }); // widget do Início
 * Os dados de cada widget vêm do Python (@widget no módulo); o Início só percorre o registro.
 */
"use strict";

const MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
  "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"];
const PASSOS_FONTE = [1, 1.15, 1.3, 1.5, 1.75, 2];

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));
const real = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });

const estado = {
  cfg: null,
  ano: 0,
  mes: 0,
  view: "",
  viewAnterior: "",
};

const modulos = {};
const acoes = {};
const widgets = {};

function registrarWidget(id, definicao) {
  widgets[id] = definicao;
}

const api = () => window.pywebview.api;

/* ---------- Início ---------- */

/* Um script vazio ou cortado não gera erro nenhum: sem esta conferência, a tela fica muda. */
const MODULOS_ESPERADOS = ["inicio", "relatorio", "notas", "extrato", "lembretes", "modelos", "contatos", "tratamentos", "atendimentos",
  "backup", "resumo", "atualizacao", "configuracoes", "emitir", "menu", "mensagem", "textos",
  "config", "cfgMenu", "visual", "balao", "roda"];
const ARQUIVO_DO_MODULO = { config: "cfg-menu", cfgMenu: "cfg-menu" };

async function conferirModulos() {
  for (const nome of MODULOS_ESPERADOS.filter((m) => !modulos[m])) {
    let detalhe = "";
    try {
      const resposta = await fetch(`${ARQUIVO_DO_MODULO[nome] || nome}.js`);
      detalhe = `HTTP ${resposta.status}, ${(await resposta.text()).length} letras`;
    } catch (e) {
      detalhe = `não abriu (${e.message})`;
    }
    omacMostrarErroDeTela(`Módulo ${nome} não rodou: ${detalhe}`);
  }
}

async function iniciar() {
  conferirModulos();
  const r = await api().estado();
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  estado.cfg = r.config;
  // A passagem dos dados para o formato novo falhou: o app abre, mas nada é gravado.
  if (r.erro_dados) mostrarToast(r.erro_dados, { erro: true });
  $("#sobre-versao").textContent = r.versao;

  [estado.ano, estado.mes] = mesDoRelatorio(new Date(), estado.cfg.relatorio_mes_anterior_ate);

  aplicarConfig();
  ligarEventos();
  ligarOlho();
  ligarMural($("#ini-grade"));
  ligarTabelasLargas();
  abrirTelaInicial(estado.cfg.abrir_em);
  carregarInicioAutomatico();
  Object.values(modulos).forEach((m) => m.aoIniciar?.());
}

// Espera os scripts dos módulos, que o index.html carrega depois deste.
omacQuandoPronto(() => {
  if (window.pywebview && window.pywebview.api) iniciar();
  else window.addEventListener("pywebviewready", iniciar, { once: true });
});

/* ---------- Configurações ---------- */

const temaEscuroSistema = window.matchMedia("(prefers-color-scheme: dark)");
temaEscuroSistema.addEventListener("change", () => { if (estado.cfg) aplicarConfig(); });

/* O mês em que o Relatório mensal (notas e extrato) abre: no começo do mês o relatório costuma
 * ser do mês anterior. Até o dia `ate` (Configurações → Geral; 0 = nunca), abre no anterior. */
function mesDoRelatorio(hoje, ate) {
  const base = hoje.getDate() <= (Number(ate) || 0) ? new Date(hoje.getFullYear(), hoje.getMonth() - 1, 1) : hoje;
  return [base.getFullYear(), base.getMonth() + 1];
}

function aplicarConfig() {
  const c = estado.cfg;
  const html = document.documentElement;
  const escuro = c.tema === "escuro" || (c.tema === "sistema" && temaEscuroSistema.matches);
  html.dataset.tema = escuro ? "escuro" : "claro";
  html.dataset.cor = c.cor || "verde"; // cores.css
  html.dataset.visual = c.visual;
  html.dataset.lente = c.roda_lente; // a bolinha do mês na roda (roda.js)
  html.style.setProperty("--escala", c.escala_fonte);
  if (c.alto_contraste) html.dataset.contraste = "alto"; else delete html.dataset.contraste;
  if (c.reduzir_movimento) html.dataset.movimento = "reduzido"; else delete html.dataset.movimento;

  $$(".escolhas[data-config]").forEach((grupo) => {
    grupo.querySelectorAll(".escolha").forEach((b) => {
      b.setAttribute("aria-pressed", String(b.dataset.valor === c[grupo.dataset.config]));
    });
  });
  $$("[data-config-bool]").forEach((b) => b.setAttribute("aria-checked", String(!!c[b.dataset.configBool])));
  $$("[data-config-campo]").forEach((el) => {
    // Não mexe no campo em que a pessoa está digitando.
    if (el !== document.activeElement) el.value = c[el.dataset.configCampo];
  });
  $("#escala").value = c.escala_fonte;
  $("#escala-valor").textContent = `${Math.round(c.escala_fonte * 100)}%`;
  mostrarPastas();
  desenharFaixasRecolhiveis();
  ajustarTrilho();
  Object.values(modulos).forEach((m) => m.aoAplicarConfig?.(c));
}

let salvarTimer = null;
let configPendente = {};
function mudarConfig(parcial) {
  Object.assign(estado.cfg, parcial);
  Object.assign(configPendente, parcial);
  aplicarConfig();
  clearTimeout(salvarTimer);
  salvarTimer = setTimeout(async () => {
    // Só o que mudou aqui: o Python também salva coisas, como a última pasta de exportação.
    const mudancas = configPendente;
    configPendente = {};
    const r = await api().salvar_config(mudancas);
    if (r && r.erro) mostrarToast(`Não consegui salvar as configurações: ${r.erro}`, { erro: true });
  }, 300);
}

function mudarFonte(direcao) {
  const atual = estado.cfg.escala_fonte;
  let novo;
  if (direcao === 0) novo = 1;
  else if (direcao > 0) novo = PASSOS_FONTE.find((p) => p > atual + 0.001) ?? 2;
  else novo = [...PASSOS_FONTE].reverse().find((p) => p < atual - 0.001) ?? 1;
  mudarConfig({ escala_fonte: novo });
}

async function carregarInicioAutomatico() {
  const r = await api().inicio_automatico();
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  desenharInicioAutomatico(r);
}

function desenharInicioAutomatico({ disponivel, ligado }) {
  const chave = $("#chave-inicio");
  chave.disabled = !disponivel;
  chave.setAttribute("aria-checked", String(ligado));
  $("#inicio-indisponivel").hidden = disponivel;
}

async function alternarInicioAutomatico(chave) {
  const r = await api().definir_inicio_automatico(chave.getAttribute("aria-checked") !== "true");
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  desenharInicioAutomatico(r);
}

/* Menu lateral só com ícones quando não cabe (janela estreita ou letra grande),
 * e com os itens mais juntos quando a janela é baixa, para não precisar rolar. */
function ajustarTrilho() {
  const rem = 16 * (estado.cfg ? estado.cfg.escala_fonte : 1);
  const html = document.documentElement;
  if (window.innerWidth / rem < 58) html.dataset.trilho = "1";
  else delete html.dataset.trilho;
  if (window.innerHeight / rem < 30) html.dataset.menuCompacto = "1";
  else delete html.dataset.menuCompacto;
}
window.addEventListener("resize", ajustarTrilho);

function mostrarPastas() {
  $$("[data-pasta]").forEach((el) => {
    const pasta = estado.cfg[el.dataset.pasta];
    // O <bdi> evita que o direction:rtl (que corta o começo do caminho) embaralhe as barras.
    el.replaceChildren(Object.assign(document.createElement("bdi"), {
      textContent: pasta || "Nenhuma pasta escolhida",
    }));
    el.title = pasta || "";
  });
}

async function escolherPasta(chave) {
  const r = await api().escolher_pasta(chave);
  if (!r || r.cancelado) return;
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  estado.cfg = r.config;
  aplicarConfig();
  irPara("relatorio", chave === "pasta_extratos" ? "extrato" : "notas");
  await modulos.relatorio.carregar();
}

/* ---------- Navegação ---------- */

function mostrarView(nome) {
  const anterior = estado.view;
  const lugar = (v) => $$(".menu-item").findIndex((b) => b.dataset.view === v);
  $(`#view-${nome}`).style.setProperty("--vem", lugar(nome) < lugar(anterior) ? -1 : 1);
  estado.view = nome;
  $$(".view").forEach((v) => {
    const ativa = v.id === `view-${nome}`;
    v.hidden = !ativa;
    if (ativa) {
      v.classList.remove("view-entrando");
      void v.offsetWidth; // reinicia a animação
      v.classList.add("view-entrando");
    }
  });
  $$(".menu-item").forEach((b) => {
    if (b.dataset.view === nome) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  $("#conteudo").scrollTop = 0;
  estado.viewAnterior = anterior; // as Configurações voltam para ela
  if (anterior && anterior !== nome) modulos[anterior]?.aoSair?.();
  modulos[nome]?.aoMostrar?.();
  document.dispatchEvent(new Event("omac-mes")); // a roda dos meses aparece ou some
}

/* ---------- Mês e ano (são os mesmos em todos os módulos) ---------- */

function preencherSeletores(selMes, selAno, contagens) {
  const qtd = new Map(contagens.map(([a, m, n]) => [`${a}-${m}`, n]));
  const anos = new Set(contagens.map(([a]) => a));
  anos.add(estado.ano);
  anos.add(new Date().getFullYear());

  selAno.replaceChildren(...[...anos].sort().map((a) => new Option(String(a), String(a))));
  selAno.value = String(estado.ano);

  selMes.replaceChildren(...MESES.map((nome, i) => {
    const n = qtd.get(`${estado.ano}-${i + 1}`);
    return new Option(n ? `${nome} (${n})` : nome, String(i + 1));
  }));
  selMes.value = String(estado.mes);
  document.dispatchEvent(new Event("omac-mes"));
}

function mudarMes(ano, mes) {
  estado.ano = ano;
  estado.mes = mes;
  modulos[estado.view]?.carregar?.();
}

/* Botões para ir direto aos meses que têm dados, os mais recentes primeiro. */
function botoesDeMeses(contagens, singular, plural) {
  return [...contagens].reverse().slice(0, 8).map(([a, m, n]) => {
    const b = document.createElement("button");
    b.className = "btn btn-peq";
    b.dataset.acao = "ir-mes";
    b.dataset.ano = a;
    b.dataset.mes = m;
    b.textContent = `${MESES[m - 1]} ${a} · ${n} ${n === 1 ? singular : plural}`;
    return b;
  });
}

function dataBR(iso) {
  const [a, m, d] = iso.split("-");
  return `${d}/${m}/${a}`;
}

/* Cada item: [título, mensagem] ou [título, mensagem, elemento no fim (ex.: um botão)]. */
function listaDeAvisos(itens) {
  return itens.map(([titulo, msg, extra]) => {
    const li = document.createElement("li");
    if (titulo) li.append(Object.assign(document.createElement("b"), { textContent: `${titulo}: ` }));
    li.append(msg);
    if (extra) li.append(extra);
    return li;
  });
}

/* ---------- Peças usadas por vários módulos ---------- */

/* Copia exatamente o texto guardado. O jeito do navegador primeiro; se ele não deixar,
 * o jeito antigo (uma caixa de texto escondida). */
async function copiarTexto(textoDele) {
  try {
    await navigator.clipboard.writeText(textoDele);
    return true;
  } catch {
    const area = Object.assign(document.createElement("textarea"), { value: textoDele });
    area.setAttribute("readonly", "");
    area.style.cssText = "position:fixed;top:-100px;opacity:0";
    document.body.append(area);
    area.select();
    const ok = document.execCommand("copy");
    area.remove();
    return ok;
  }
}

/* Voltar a uma tela quase sempre traz os mesmos dados: aí não desenha de novo (é o que fazia a
 * lista "piscar" e gastava tempo em PC fraco). `chave` separa as listas; o olho entra na conta
 * porque algumas dicas ao passar o mouse mostram o valor. Devolve true quando desenhou.
 * Quem muda só o filtro, a aba ou a busca chama o desenhar direto, sem passar por aqui. */
const ultimosDesenhos = new Map();
function desenharSeMudou(chave, dados, desenhar) {
  const json = JSON.stringify([dados, valores.visiveis]);
  if (ultimosDesenhos.get(chave) === json) return false;
  ultimosDesenhos.set(chave, json);
  desenhar();
  return true;
}

/* Espera a pessoa parar de digitar antes de fazer `fn` (pesquisas). */
function depoisDeDigitar(fn, ms = 150) {
  let espera = null;
  return (...args) => {
    clearTimeout(espera);
    espera = setTimeout(() => fn(...args), ms);
  };
}

function botaoIcone(acao, icone, rotulo, dados) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "btn-linha";
  b.dataset.acao = acao;
  Object.assign(b.dataset, dados);
  b.title = rotulo;
  b.setAttribute("aria-label", rotulo);
  b.innerHTML = `<svg class="ic"><use href="#${icone}"/></svg>`;
  return b;
}

/* `conteudo` pode ser texto ou um elemento (ex.: dinheiro(...)). */
function celula(conteudo, classe = "") {
  const td = Object.assign(document.createElement("td"), { className: classe });
  td.append(conteudo ?? "");
  return td;
}

/* ---------- Valores escondidos (o olho) ----------
 *
 * Todo valor em reais da tela passa por dinheiro(): o valor de verdade e "R$ ----" ficam
 * os dois no mesmo lugar, e o CSS mostra um ou outro conforme <html data-valores>: nada anda. Assim o
 * olho troca tudo na hora, em todas as telas, sem desenhar nada de novo. O app sempre
 * abre com os valores escondidos; depois de alguns minutos parado, eles se escondem de novo.
 */
const OCULTO = "R$ ----";
const valores = { visiveis: false, ultimoUso: Date.now() };

function dinheiro(centavos, formatar = (v) => real.format(v)) {
  const span = Object.assign(document.createElement("span"), { className: "dinheiro" });
  const oculto = Object.assign(document.createElement("span"), { className: "d-oculto", textContent: OCULTO });
  oculto.setAttribute("aria-label", "valor escondido");
  span.append(Object.assign(document.createElement("span"), { className: "d-real", textContent: formatar(centavos / 100) }), oculto);
  return span;
}

/* Nas listas e nos totais o valor tem lugar para "R$ 99.999,99". Acima disso aparece curto
 * ("R$ 123,5 mil") e inteiro no balão (data-balao, visual.js) e para o leitor de tela. */
const realCurto = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL", notation: "compact", minimumFractionDigits: 0, maximumFractionDigits: 1 });

function dinheiroCurto(centavos) {
  if (Math.abs(centavos) < 1e7) return dinheiro(centavos);
  const span = dinheiro(centavos, (v) => realCurto.format(v));
  const inteiro = real.format(centavos / 100);
  const curto = span.querySelector(".d-real");
  curto.dataset.balao = inteiro;
  curto.tabIndex = 0;
  curto.setAttribute("role", "img");
  curto.setAttribute("aria-label", inteiro);
  return span;
}

/* Para textos fora da tela (a dica ao passar o mouse): já sai escondido ou não. */
function dinheiroTexto(centavos) {
  return valores.visiveis ? real.format(centavos / 100) : OCULTO;
}

function mostrarValores(visiveis) {
  valores.visiveis = visiveis;
  valores.ultimoUso = Date.now();
  document.documentElement.dataset.valores = visiveis ? "visiveis" : "ocultos";
  const rotulo = visiveis ? "Esconder os valores" : "Mostrar os valores";
  $$(".olho").forEach((b) => {
    b.setAttribute("aria-pressed", String(visiveis));
    b.title = rotulo;
    b.setAttribute("aria-label", rotulo);
    b.querySelector("use").setAttribute("href", visiveis ? "#i-olho" : "#i-olho-fechado");
  });
  Object.values(modulos).forEach((m) => m.aoMudarValores?.(visiveis));
}

/* ---------- Mural (Início) ----------
 *
 * Numa grade comum, cada linha tem a altura do bloco mais alto dela, e um bloco baixo ao lado
 * de um alto deixa um buraco embaixo. No mural, a grade tem linhas de 2px e cada bloco ocupa
 * as linhas da sua altura: o de baixo sobe até encostar no de cima, na mesma coluna. A ordem
 * continua da esquerda para a direita, e o bloco largo continua ocupando a linha toda.
 * Quando um bloco muda de altura (abriu uma lista, mudou a janela ou o tamanho do texto),
 * o ResizeObserver acerta só ele. Sem JS, fica a grade comum (que funciona, com os buracos).
 */
function ligarMural(grade) {
  grade.classList.add("mural");
  const ajustar = (item) => {
    const estilo = getComputedStyle(grade);
    const linha = parseFloat(estilo.gridAutoRows) || 2;
    const espaco = parseFloat(estilo.columnGap) || 16;
    const altura = item.getBoundingClientRect().height;
    item.style.gridRowEnd = `span ${Math.max(1, Math.ceil((altura + espaco) / linha))}`;
  };
  // O ajuste fica para o próximo quadro: mudar o tamanho na hora do aviso faz o navegador
  // reclamar ("ResizeObserver loop") quando a barra de rolagem aparece e muda as larguras.
  const pendentes = new Set();
  let quadro = 0;
  const observador = new ResizeObserver((itens) => {
    itens.forEach((i) => pendentes.add(i.target));
    if (quadro) return;
    quadro = requestAnimationFrame(() => {
      quadro = 0;
      pendentes.forEach(ajustar);
      pendentes.clear();
    });
  });
  const vigiar = (mudancas = []) => {
    for (const m of mudancas) m.removedNodes.forEach((n) => { if (n.nodeType === 1) observador.unobserve(n); });
    // Blocos novos já saem com a altura certa, antes de a tela ser pintada (sem o "pulo").
    for (const item of grade.children) {
      if (!item.style.gridRowEnd) ajustar(item);
      observador.observe(item); // observar de novo não repete
    }
  };
  new MutationObserver(vigiar).observe(grade, { childList: true });
  vigiar();
}

/* O cabeçalho das colunas gruda no topo ao descer a lista (estilo.css, .tabela-caixa). Só a tabela
 * que não cabe na largura ganha rolagem para o lado (.larga): conferido quando a caixa ou a tabela
 * muda de tamanho (janela, texto maior, linhas novas). */
function ligarTabelasLargas() {
  const conferir = (caixa) => {
    const tabela = caixa?.querySelector("table");
    if (tabela) caixa.classList.toggle("larga", tabela.offsetWidth > caixa.clientWidth + 1);
  };
  const observador = new ResizeObserver((itens) => requestAnimationFrame(() => itens.forEach((i) => conferir(i.target.closest(".tabela-caixa")))));
  for (const caixa of $$(".tabela-caixa")) {
    observador.observe(caixa);
    const tabela = caixa.querySelector("table");
    if (tabela) observador.observe(tabela);
  }
}

function ligarOlho() {
  acoes.olho = () => mostrarValores(!valores.visiveis);
  for (const evento of ["pointermove", "pointerdown", "keydown", "wheel"]) {
    document.addEventListener(evento, () => { valores.ultimoUso = Date.now(); }, { passive: true });
  }
  setInterval(() => {
    const minutos = estado.cfg ? estado.cfg.ocultar_valores_minutos : 5;
    if (valores.visiveis && minutos > 0 && Date.now() - valores.ultimoUso > minutos * 60000) mostrarValores(false);
  }, 15000);
  mostrarValores(false);
}

/* 000.000.000-00 (o Python guarda só os números). Outra coisa volta como veio. */
function cpfBR(texto) {
  const n = String(texto || "").replace(/\D/g, "");
  return n.length === 11 ? `${n.slice(0, 3)}.${n.slice(3, 6)}.${n.slice(6, 9)}-${n.slice(9)}` : String(texto || "");
}

function telefoneBR(digitos) {
  const m = /^55(\d{2})(\d{4,5})(\d{4})$/.exec(digitos);
  return m ? `(${m[1]}) ${m[2]}-${m[3]}` : digitos;
}

/* Mesmo jeito do Python (texto.normalizar): sem acento, maiúsculas, sem espaço repetido. */
function normalizarNome(texto) {
  return String(texto || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toUpperCase()
    .split(/\s+/).filter(Boolean).join(" ");
}

/* Hoje como "AAAA-MM-DD" (o dia do computador). */
/* Visual otimizado, "reduzir movimento" ou o pedido do Windows: sem animação. */
function semAnimacao() {
  const html = document.documentElement;
  return html.dataset.visual === "otimizado" || html.dataset.movimento === "reduzido"
    || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function hojeISO() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function valorParaCampo(centavos) {
  return centavos == null ? "" : (centavos / 100).toFixed(2).replace(".", ",");
}

const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;

/* Troca os botões de uma barra de opções (com data-id) sem o teclado perder o lugar.
 * O id da primeira lista de Atendimentos é vazio. */
function refazerOpcoes(caixa, botoes) {
  const foco = caixa.contains(document.activeElement) ? document.activeElement.dataset.id : null;
  caixa.replaceChildren(...botoes);
  if (foco !== null) botoes.find((b) => b.dataset.id === foco)?.focus({ preventScroll: true });
}

/* ---------- Peças dos widgets do Início ---------- */

function texto(tag, conteudo, classe = "") {
  const el = Object.assign(document.createElement(tag), { className: classe });
  el.append(conteudo ?? "");
  return el;
}

function botaoIr(rotulo, view, aba = "") {
  const b = Object.assign(document.createElement("button"), { type: "button", className: "btn btn-peq", textContent: rotulo });
  b.dataset.acao = "ir-para";
  b.dataset.view = view;
  if (aba) b.dataset.aba = aba;
  return b;
}

function numeros(pares) {
  const dl = Object.assign(document.createElement("dl"), { className: "ini-numeros" });
  for (const [rotulo, valor, classe] of pares) {
    const div = document.createElement("div");
    div.append(texto("dt", rotulo), texto("dd", valor, classe || ""));
    dl.append(div);
  }
  return dl;
}

function rodape(...botoes) {
  const div = Object.assign(document.createElement("div"), { className: "ini-rodape" });
  div.append(...botoes);
  return div;
}

/* Lista de frases que levam a uma tela: [[frase, view, aba], ...] */
function listaDeLinks(itens) {
  const ul = Object.assign(document.createElement("ul"), { className: "ini-lista ini-lista-links" });
  for (const [frase, view, aba] of itens) {
    const li = document.createElement("li");
    const b = Object.assign(document.createElement("button"), { type: "button", className: "ini-link", textContent: frase });
    b.dataset.acao = "ir-para";
    b.dataset.view = view;
    if (aba) b.dataset.aba = aba;
    li.append(b);
    ul.append(li);
  }
  return ul;
}

/* Abrir uma tela já numa aba: cada módulo diz como (modulos.x.irParaAba). */
/* A tela de Configurações → Geral → "Ao abrir o OMAC, mostrar". "notas" e "extrato" são as abas
 * do Relatório mensal ("notas" é também o valor de antes da 1.19.0). Tela que não existe: o Início. */
function abrirTelaInicial(tela) {
  if (tela === "notas" || tela === "extrato") irPara("relatorio", tela);
  else if (tela !== "config" && $(`.menu-item[data-view="${tela}"]`)) mostrarView(tela);
  else mostrarView("inicio");
}

function irPara(view, aba) {
  if (aba) modulos[view]?.antesDeMostrar?.(aba);
  mostrarView(view);
  if (aba) modulos[view]?.irParaAba?.(aba);
}

/* Faixas de aviso que dá para minimizar: seguem visíveis, mostrando só a quantidade. */
function desenharFaixasRecolhiveis() {
  $$("[data-recolhivel]").forEach((faixa) => {
    const recolhida = estado.cfg.avisos_recolhidos.includes(faixa.dataset.recolhivel);
    faixa.classList.toggle("recolhida", recolhida);
    faixa.querySelector(".lista-simples").hidden = recolhida;
    const cabecalho = faixa.querySelector(".faixa-cab");
    cabecalho.setAttribute("aria-expanded", String(!recolhida));
    cabecalho.querySelector(".faixa-acao").textContent = recolhida ? "Ver avisos" : "Minimizar";
  });
}

function recolherFaixa(faixa, recolher) {
  const id = faixa.dataset.recolhivel;
  const outras = estado.cfg.avisos_recolhidos.filter((r) => r !== id);
  mudarConfig({ avisos_recolhidos: recolher ? [...outras, id] : outras });
}

function mostrarQtdAvisos(faixa, qtd) {
  faixa.hidden = qtd === 0;
  faixa.querySelector(".faixa-qtd").textContent = `${qtd} ${qtd === 1 ? "aviso" : "avisos"}`;
}

/* ---------- Notificações ---------- */

/* `fica`: não some sozinho (o erro também não). */
function mostrarToast(texto, { erro = false, acoes: botoes = [], fica = false } = {}) {
  const t = document.createElement("div");
  t.className = `toast vidro${erro ? " erro" : ""}`;
  t.setAttribute("role", erro ? "alert" : "status");
  t.innerHTML = `<svg class="ic"><use href="#${erro ? "i-alerta" : "i-ok"}"/></svg>`;
  t.append(Object.assign(document.createElement("span"), { className: "toast-texto", textContent: texto }));

  const caixa = document.createElement("div");
  caixa.className = "toast-acoes";
  for (const [rotulo, fn] of botoes) {
    const b = Object.assign(document.createElement("button"), { className: "btn btn-peq", textContent: rotulo });
    // Desfazer e Renomear valem uma vez só: o aviso sai junto. ("Abrir" e "Mostrar na pasta" ficam.)
    b.addEventListener("click", ["Desfazer", "Renomear"].includes(rotulo) ? () => { tirarAviso(t); fn(); } : fn);
    caixa.append(b);
  }
  const fechar = Object.assign(document.createElement("button"), { className: "btn btn-peq btn-icone" });
  fechar.setAttribute("aria-label", "Fechar aviso");
  fechar.innerHTML = '<svg class="ic"><use href="#i-fechar"/></svg>';
  fechar.addEventListener("click", () => tirarAviso(t));
  caixa.append(fechar);
  t.append(caixa);

  $("#toasts").append(t);
  // Erro fica até fechar; o resto some sozinho (com tempo de sobra para ler).
  if (!erro && !fica) setTimeout(() => tirarAviso(t), 12000);
}

/* Sai por onde entrou (para baixo). Sem animação, some direto. */
function tirarAviso(t) {
  if (semAnimacao() || !t.isConnected) return t.remove();
  t.inert = true;
  t.animate({ opacity: 0, transform: "translateY(.8rem) scale(.97)" }, { duration: 140, easing: "ease-in" }).finished.finally(() => t.remove());
}

/* Pergunta antes de fazer (marcar Pago, Agendado, Atendido...). Uma janela só para todos.
 * Enter confirma (o botão principal já vem com o foco); Esc ou Cancelar desistem. */
function confirmarAcao(texto, rotuloSim) {
  return escolherAcao(texto, rotuloSim).then((r) => r === "sim");
}

/* Como confirmarAcao, com uma segunda opção (`rotuloOutro`): devolve "sim", "outro" ou ""
 * (Cancelar/Esc = desistir). */
function escolherAcao(texto, rotuloSim, rotuloOutro = "") {
  const janela = $("#confirmar");
  $("#confirmar-texto").textContent = texto;
  $("#confirmar-sim").textContent = rotuloSim;
  $("#confirmar-outro").textContent = rotuloOutro;
  $("#confirmar-outro").hidden = !rotuloOutro;
  janela.returnValue = "";
  janela.showModal();
  $("#confirmar-sim").focus();
  return new Promise((resolver) => {
    janela.addEventListener("close", () => resolver(["sim", "outro"].includes(janela.returnValue) ? janela.returnValue : ""),
      { once: true });
  });
}

/* A pergunta de todo "marcar como feito" (e de desmarcar). Desistiu: o foco volta para o botão. */
async function perguntarMarca(alvo, marcar, perguntas) {
  const sim = await confirmarAcao(...(marcar ? perguntas.marcar : perguntas.desmarcar));
  if (!sim) alvo.focus();
  return sim;
}

/* Caixa de marcar que pede confirmação: o clique já trocou a marca, então ela volta até a
 * pessoa confirmar. `fazer(marcar)` grava; se der erro, a caixa fica como estava. */
async function marcarComConfirmacao(caixa, perguntas, fazer) {
  const marcar = caixa.checked;
  caixa.checked = !marcar;
  if (!(await perguntarMarca(caixa, marcar, perguntas))) return;
  caixa.checked = marcar;
  await fazer(marcar);
  // A lista se redesenha: o foco volta para a mesma caixa, para seguir com o teclado.
  document.querySelector(`[data-acao="${caixa.dataset.acao}"][data-id="${caixa.dataset.id}"]`)?.focus();
}

function toastDeArquivo(texto, caminho) {
  mostrarToast(texto, {
    acoes: [
      ["Abrir", () => api().abrir(caminho)],
      ["Mostrar na pasta", () => api().mostrar_na_pasta(caminho)],
    ],
  });
}

/* ---------- Eventos ---------- */

Object.assign(acoes, {
  "escolher-pasta": (alvo) => escolherPasta(alvo.dataset.chave),
  "abrir-pasta": (alvo) => api().abrir_pasta(alvo.dataset.chave),
  "ir-mes": (alvo) => mudarMes(Number(alvo.dataset.ano), Number(alvo.dataset.mes)),
  "fonte-mais": () => mudarFonte(1),
  "fonte-menos": () => mudarFonte(-1),
  "alternar-inicio": alternarInicioAutomatico,
  "alternar-avisos": (alvo) => {
    const faixa = alvo.closest("[data-recolhivel]");
    recolherFaixa(faixa, !faixa.classList.contains("recolhida"));
  },
  "abrir-pasta-dados": () => api().abrir_pasta_dados(),
  "ir-para": (alvo) => irPara(alvo.dataset.view, alvo.dataset.aba),
});

function ligarEventos() {
  $$(".menu-item").forEach((b) => {
    b.title = b.querySelector(".rotulo").firstChild.textContent.trim(); // aparece quando o menu mostra só ícones
    b.addEventListener("click", () => mostrarView(b.dataset.view));
  });

  $$(".escolhas[data-config] .escolha").forEach((b) => b.addEventListener("click", () => {
    const qual = b.closest(".escolhas").dataset.config;
    const mudar = () => mudarConfig({ [qual]: b.dataset.valor });
    if (!["tema", "cor"].includes(qual) || estado.cfg[qual] === b.dataset.valor) return mudar();
    const r = b.getBoundingClientRect();
    espalharCor(mudar, r.left + r.width / 2, r.top + r.height / 2);
  }));
  $$("[data-config-bool]").forEach((b) => b.addEventListener("click", () => {
    mudarConfig({ [b.dataset.configBool]: !estado.cfg[b.dataset.configBool] });
  }));
  $$("[data-config-campo]").forEach((el) => {
    const evento = el.tagName === "SELECT" ? "change" : "input";
    el.addEventListener(evento, () => {
      const valor = el.dataset.tipo === "numero" ? Number(el.value) : el.value;
      mudarConfig({ [el.dataset.configCampo]: valor });
    });
  });
  $("#escala").addEventListener("input", (e) => mudarConfig({ escala_fonte: Number(e.target.value) }));
  // Campo de CPF: ao sair dele, 11 números (de qualquer jeito escritos) ficam 000.000.000-00.
  document.addEventListener("change", (e) => {
    if (e.target.classList?.contains("campo-cpf")) e.target.value = cpfBR(e.target.value.trim());
  });
  document.addEventListener("input", filtrarCampo, true);

  $$("[data-sel-mes]").forEach((s) => s.addEventListener("change", (e) => mudarMes(estado.ano, Number(e.target.value))));
  $$("[data-sel-ano]").forEach((s) => s.addEventListener("change", (e) => mudarMes(Number(e.target.value), estado.mes)));

  document.addEventListener("click", (e) => {
    const alvo = e.target.closest("[data-acao]");
    if (!alvo || alvo.disabled) return;
    acoes[alvo.dataset.acao]?.(alvo);
  });

  document.addEventListener("keydown", (e) => {
    if (!e.ctrlKey || e.altKey) return;
    if (e.key === "+" || e.key === "=") { e.preventDefault(); mudarFonte(1); }
    else if (e.key === "-" || e.key === "_") { e.preventDefault(); mudarFonte(-1); }
    else if (e.key === "0") { e.preventDefault(); mudarFonte(0); }
    else if (e.key.toLowerCase() === "f" && !e.shiftKey && focarPesquisaDaTela()) e.preventDefault();
  });

  Object.values(modulos).forEach((m) => m.ligar?.());
}

/* ---------- Campos de pessoa (1.15.0) ----------
 * Nome (.campo-nome), CPF (.campo-cpf) e telefone (type="tel"): o que não cabe nem entra no campo.
 * O Python confere de novo ao salvar (texto.nome_de_pessoa, contatos/cpf.py, normalizar_telefone).
 * Escolher um nome da lista de sugestões (insertReplacementText) passa sem filtro: é um contato que
 * já existe, mesmo que tenha sido salvo antes dessa regra. */
const FILTROS_DE_CAMPO = {
  nome: [/[^\p{L}\s.'’-]/gu, "No nome entram só letras e espaços (e hífen, apóstrofo ou ponto, como em Ana-Clara, D'Ávila e Dra. Ana)."],
  cpf: [/[^\d.-]/g, "No CPF entram só números, pontos e traço, como 000.000.000-00."],
  telefone: [/[^\d\s()+.-]/g, "No telefone entram só números, espaço, parênteses e traço, como (61) 90000-0000."],
};
let avisoDeCampoEm = 0;

function tipoDoCampo(el) {
  if (el.classList?.contains("campo-cpf")) return "cpf";
  if (el.classList?.contains("campo-nome")) return "nome";
  return el.type === "tel" ? "telefone" : "";
}

function filtrarCampo(e) {
  const el = e.target;
  const tipo = tipoDoCampo(el);
  if (!tipo || e.inputType === "insertReplacementText") return;
  const [proibido, aviso] = FILTROS_DE_CAMPO[tipo];
  const limpo = el.value.replace(proibido, "");
  if (limpo === el.value) return;
  const cursor = Math.max(0, (el.selectionEnd ?? el.value.length) - (el.value.length - limpo.length));
  el.value = limpo;
  el.setSelectionRange?.(cursor, cursor);
  if (Date.now() - avisoDeCampoEm > 4000) {  // um aviso só, mesmo digitando várias letras
    avisoDeCampoEm = Date.now();
    mostrarToast(aviso);
  }
}

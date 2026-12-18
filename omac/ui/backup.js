/* OMAC — Backup (Configurações > Backup).
 *
 * O automático é conferido ao abrir o OMAC e de hora em hora com ele aberto; o Python
 * decide se já passou a data. Falha nunca trava o app: vira aviso aqui e no Início.
 */
"use strict";

const backup = { situacao: null, restaurando: null, avisados: new Set() };  // avisados: os motivos de falha já mostrados
const UMA_HORA = 60 * 60 * 1000;

modulos.backup = {
  ligar() {
    $("#bk-dia-mes").replaceChildren(...Array.from({ length: 28 }, (_, i) => new Option(`Dia ${i + 1}`, String(i + 1))));
    aplicarConfig();
  },
  /* A frequência mostra só o campo que vale para ela. */
  aoAplicarConfig(c) {
    $("#bk-quando").hidden = !c.backup_automatico;
    $("#bk-campo-semana").hidden = c.backup_frequencia !== "semana";
    $("#bk-campo-mes").hidden = c.backup_frequencia !== "mes";
  },
  aoIniciar() {
    // Um pouco depois de abrir, para não disputar com a primeira leitura das notas.
    setTimeout(verificarBackup, 4000);
    setInterval(verificarBackup, UMA_HORA);
  },
};

Object.assign(acoes, {
  "bk-pasta": escolherPastaDoBackup,
  "bk-agora": fazerBackupAgora,
  "bk-restaurar": escolherBackupParaRestaurar,
  "bk-cancelar": () => $("#bk-restaurar").close(),
  "bk-confirmar": restaurarBackup,
});

function quandoFoi(iso) {
  const d = new Date(iso);
  return `${d.toLocaleDateString("pt-BR")} às ${d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}`;
}

function desenharSituacaoDoBackup() {
  const s = backup.situacao;
  const el = $("#bk-situacao");
  el.classList.toggle("bk-erro", !!s.erro);
  const detalhe = texto("span", "", "dica");
  if (s.erro) {
    el.textContent = "O último backup falhou";
    detalhe.textContent = s.erro;
  } else if (!s.pasta) el.textContent = "Escolha onde guardar os backups";
  else if (!s.ultimo) el.textContent = "Nenhum backup feito ainda";
  else {
    const quando = s.dias > 0 ? `há ${plural(s.dias, "dia", "dias")}` : "hoje";
    el.textContent = `Backup dos dados feito ${quando}`;
    detalhe.textContent = `Último backup em ${quandoFoi(s.ultimo)}.`;
  }
  if (s.ultimo && s.arquivos_erro) {
    el.classList.add("bk-erro");
    detalhe.append(` A cópia das notas e dos extratos ficou incompleta. ${s.arquivos_erro}.`
      + (s.arquivos_ultimo ? ` A última completa foi em ${quandoFoi(s.arquivos_ultimo)}.` : ""));
  }
  if (detalhe.textContent) el.append(detalhe);
  $("#bk-agora").disabled = !s.pasta;
}

function aplicarBackup(r) {
  if (r.config) {
    estado.cfg = r.config;
    aplicarConfig();
  }
  backup.situacao = r;
  desenharSituacaoDoBackup();
}

async function carregarBackup() {
  const r = await api().backup_situacao();
  // Com a situação, "erro" é o da última tentativa de backup (desenhado na tela), não desta chamada.
  if (r.erro && !("pasta" in r)) return mostrarToast(r.erro, { erro: true });
  aplicarBackup(r);
}

async function escolherPastaDoBackup() {
  const r = await api().backup_escolher_pasta();
  if (!r || r.cancelado) return;
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  aplicarBackup(r);
}

async function fazerBackupAgora() {
  const botao = $("#bk-agora");
  botao.disabled = true;
  const r = await api().backup_agora();
  botao.disabled = false;
  if (r.erro) {
    carregarBackup();
    return mostrarToast(`O backup não deu certo: ${r.erro}`, { erro: true });
  }
  aplicarBackup(r);
  if (r.pasta_mudou) return mostrarToast(PASTA_MUDOU, { erro: true });
  const extra = r.copiados ? ` e ${plural(r.copiados, "arquivo copiado", "arquivos copiados")} das notas e extratos` : "";
  if (r.arquivos_erro) return mostrarToast(`Backup dos dados feito, mas faltou copiar notas ou extratos. ${r.arquivos_erro}`, { erro: true });
  backup.avisados.clear();  // deu certo: se falhar de novo mais tarde, avisa
  toastDeArquivo(`Backup feito${extra}.`, r.arquivo);
}

const PASTA_MUDOU = "Uma das pastas mudou durante o backup. Faça de novo para valer na pasta de agora.";

/* A mesma falha avisa uma vez só até dar certo (o Início e as Configurações continuam mostrando). */
function avisarFalhaDoBackup(motivo, mensagem) {
  if (backup.avisados.has(motivo)) return;
  backup.avisados.add(motivo);
  mostrarToast(mensagem, { erro: true, acoes: [["Abrir Configurações", () => irPara("config", "backup")]] });
}

async function verificarBackup() {
  const r = await api().backup_verificar();
  // Só um erro da chamada para aqui. A resposta de um backup que falhou também traz "erro" (o motivo,
  // para o aviso abaixo): antes da 1.20.2 ela parava aqui e o aviso nunca aparecia.
  if (r.erro && !("feito" in r)) return;
  aplicarBackup(r);
  if (!r.feito && !r.falhou) return;
  if (r.falhou) {
    avisarFalhaDoBackup(r.erro, `O backup automático não deu certo: ${r.erro}`);
  } else if (r.arquivos_erro) {
    const inicio = r.arquivo ? "Backup dos dados feito, mas faltou" : "Ainda falta";
    avisarFalhaDoBackup(r.arquivos_erro, `${inicio} copiar notas ou extratos. ${r.arquivos_erro}`);
  } else if (!r.pasta_mudou) {  // mudou no meio: a próxima conferência faz na pasta nova
    backup.avisados.clear();
    mostrarToast(r.arquivo ? "Backup automático feito." : "Cópia das notas e dos extratos em dia.");
  }
  atualizarInicioSeAberto();
}

/* ---------- Restaurar ---------- */

const NOMES_DOS_ARQUIVOS = {
  "config.json": "Configurações",
  "contatos.json": "Contatos",
  "tratamentos.json": "Tratamentos de orto",
  "atendimentos.json": "Atendimentos (ficha)",
  "lembretes.json": "Contas e lembretes",
  "notas-enviadas.json": "Notas já enviadas",
  "comandos.json": "Textos prontos",
  "modelos.json": "Modelos",
  "regras-extrato.json": "Regras do extrato",
};

async function escolherBackupParaRestaurar() {
  const r = await api().backup_escolher_para_restaurar();
  if (!r || r.cancelado) return;
  if (r.erro) return mostrarToast(r.erro, { erro: true });
  backup.restaurando = r;
  $("#bk-detalhes").open = false;
  $("#bk-restaurar-texto").textContent = `Os dados atuais serão substituídos pelos do backup de ${r.data ? quandoFoi(r.data) : "data desconhecida"} (OMAC ${r.versao || "?"}).`;
  // Os arquivos dos modelos (modelos/…) aparecem numa linha só.
  const dados = r.arquivos.filter((n) => !n.startsWith("modelos/"));
  const qtdModelos = r.arquivos.length - dados.length;
  const linhas = dados.map((n) => texto("li", NOMES_DOS_ARQUIVOS[n] || n));
  if (qtdModelos) linhas.push(texto("li", plural(qtdModelos, "arquivo de modelo", "arquivos de modelos")));
  $("#bk-restaurar-arquivos").replaceChildren(...linhas);
  $("#bk-restaurar-erro").hidden = true;
  $("#bk-restaurar").showModal();
}

async function restaurarBackup() {
  // Um clique só: um segundo clique enquanto troca restauraria de novo por cima.
  const botao = $('#bk-restaurar [data-acao="bk-confirmar"]');
  if (botao.disabled) return;
  botao.disabled = true;
  let r;
  try {
    r = await api().backup_restaurar(backup.restaurando.caminho);
  } finally {
    botao.disabled = false;
  }
  if (r.erro) {
    $("#bk-restaurar-erro").textContent = r.erro;
    $("#bk-restaurar-erro").hidden = false;
    return;
  }
  $("#bk-restaurar").close();
  // Como reabrir o app: a tela inteira volta a ler tudo.
  try { sessionStorage.setItem("omac-restaurado", r.guardados_em); } catch { /* sem armazenamento: só não avisa */ }
  location.reload();
}

/* Depois de recarregar, diz que deu certo e onde ficaram os dados de antes. */
omacQuandoPronto(() => {
  let guardados = null;
  try {
    guardados = sessionStorage.getItem("omac-restaurado");
    sessionStorage.removeItem("omac-restaurado");
  } catch { /* nada */ }
  if (guardados) setTimeout(() => mostrarToast(`Backup restaurado. Os dados de antes ficaram em “${guardados}”.`), 1500);
});

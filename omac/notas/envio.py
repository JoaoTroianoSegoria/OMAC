"""Parte da API que envia as notas ao paciente pelo WhatsApp: uma por vez ("Notas a enviar")
ou várias juntas (as escolhidas no Relatório mensal).

O link do WhatsApp só leva texto: os PDFs vão pela área de transferência, e quem aperta
enviar é sempre a pessoa.
"""

from __future__ import annotations

import hashlib
import threading
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from .. import sistema
from ..contatos import contatos as ct
from ..contatos import cpf as cpfs
from ..dados import esquema
from ..nucleo import ApiBase, seguro
from ..texto import mesma_pessoa, normalizar
from ..whatsapp import mensagens as msg
from ..whatsapp import catalogo as cat
from .leitor import Nota, responsavel


class EnvioNotasApi(ApiBase):
    @contextmanager
    def _enviadas(self):
        with self._armazem.editar(esquema.NOTAS_ENVIADAS) as d:
            if not d["inicio"]:
                d["inicio"] = date.today().isoformat()
            yield d

    @staticmethod
    def _nota(numero: int, todas: list[Nota]) -> Nota:
        achadas = [n for n in todas if n.numero == int(numero)]
        if not achadas:
            raise ValueError(f"Não encontrei a nota nº {numero} na pasta.")
        if len(achadas) > 1:  # mandar o PDF errado é pior que não mandar
            raise ValueError(f"A nota nº {numero} aparece em mais de um arquivo ({', '.join(n.arquivo for n in achadas)}). "
                             "Deixe só o certo na pasta e tente de novo.")
        return achadas[0]

    @seguro
    def notas_a_enviar(self):
        if not self._cfg["pasta_notas"]:
            return {"sem_pasta": True}
        leitura = self._servico_notas.fresca()
        notas = leitura.notas
        with self._enviadas() as d:
            inicio, enviadas = d["inicio"], d["enviadas"]
        pendentes = [n for n in notas if n.emissao.isoformat() >= inicio and str(n.numero) not in enviadas]
        pendentes.sort(key=lambda n: n.numero)
        return {
            "inicio": inicio,
            "sem_acesso": leitura.sem_acesso[0] if leitura.sem_acesso else "",  # pode faltar nota na lista
            "notas": [{
                "numero": n.numero,
                "responsavel": responsavel(n),
                "dependente": n.paciente if n.dependente else "",
                "valor_centavos": int(n.valor * 100),
                "emissao": n.emissao.isoformat(),
                "competencia": n.competencia.isoformat(),
            } for n in pendentes],
        }

    @seguro
    def notas_enviadas(self):
        with self._enviadas() as d:
            return {"numeros": [int(n) for n in d["enviadas"]]}

    @seguro
    def notas_marcar_enviada(self, numero: int, enviada: bool = True):
        return self.notas_marcar_enviadas([numero], enviada)

    # --- Várias notas de uma vez --------------------------------------------------------

    def _lote(self, numeros: list) -> tuple[list[Nota], list[Nota], str]:
        """(as notas escolhidas, todas as da pasta, a conferência dos PDFs), tudo da mesma leitura.
        Se a pasta mudar no meio, lê de novo: a prévia nunca mistura duas leituras (1.21.0)."""
        numeros = sorted({int(n) for n in numeros or []})
        if not numeros:
            raise ValueError("Escolha pelo menos uma nota.")
        for _ in range(3):
            leitura = self._servico_notas.fresca()
            if leitura.sem_acesso:  # pode ser outra nota com o mesmo número: não dá para saber
                continue
            notas = [self._nota(n, leitura.notas) for n in numeros]
            conferencia = self._conferencia(notas)
            if self._servico_notas.vale(leitura):
                return notas, leitura.notas, conferencia
        if leitura.sem_acesso:
            raise ValueError(f"Não consegui abrir “{leitura.sem_acesso[0]}” na pasta das notas, então não dá para "
                             "conferir se está tudo certo. Feche o PDF se ele estiver aberto e tente de novo.")
        raise ValueError("A pasta das notas está mudando agora. Espere terminar e tente de novo.")

    def _conferencia(self, notas: list[Nota]) -> str:
        """A identidade dos PDFs do lote (nome, tamanho, data da última mudança): o envio confere
        que são os mesmos da prévia (1.21.0). Um PDF trocado na pasta pede nova preparação."""
        pasta = Path(self._cfg["pasta_notas"])
        partes = []
        for n in notas:
            try:
                info = (pasta / n.arquivo).stat()
                partes.append(f"{n.numero}|{n.arquivo}|{info.st_size}|{info.st_mtime_ns}")
            except OSError:
                partes.append(f"{n.numero}|{n.arquivo}|-")
        return hashlib.sha256("\n".join(partes).encode("utf-8")).hexdigest()

    @staticmethod
    def _tomador_diferente(nota: Nota) -> bool:
        """O nome do arquivo diz uma pessoa e o PDF, outra: pode ser o PDF errado (1.21.0)."""
        return bool(nota.tomador) and not mesma_pessoa(nota.tomador, responsavel(nota))

    @staticmethod
    def _homonimos(notas: list[Nota], todas: list[Nota], contato: dict | None) -> bool:
        """Pessoas diferentes com o mesmo nome: as notas desse nome (na pasta toda) têm CPFs
        diferentes, ou o CPF delas não é o do contato com esse nome (1.21.0)."""
        nomes = {normalizar(responsavel(n)) for n in notas}
        cpfs_do_nome = {cpfs.digitos(n.cpf_tomador) for n in todas
                        if normalizar(responsavel(n)) in nomes and cpfs.confere(cpfs.digitos(n.cpf_tomador or ""))}
        if len(cpfs_do_nome) > 1:
            return True
        do_contato = cpfs.digitos((contato or {}).get("cpf") or "")
        return bool(do_contato and cpfs_do_nome and do_contato not in cpfs_do_nome)

    def _colar_disponivel(self) -> bool:
        return self._cfg["whatsapp_destino"] == "app" and sistema.colar_sozinho_disponivel()

    @seguro
    def notas_preparar_lote(self, numeros: list, contato_id: str = "", nome: str = ""):
        """As notas escolhidas e para quem mandar: o contato de quem recebe (se for uma pessoa só,
        já sugerido), o escolhido na lista de contatos (com cada responsável) ou um nome novo."""
        notas, todas, conferencia = self._lote(numeros)
        contatos = self._lista_de_contatos()
        nomes = {normalizar(responsavel(n)): responsavel(n) for n in notas}
        uma_pessoa = len(nomes) == 1
        outro_tomador = next((n for n in notas if self._tomador_diferente(n)), None)
        nome_unico = " ".join((nome or "").split()) or (next(iter(nomes.values())) if uma_pessoa else "")
        homonimos = False
        if contato_id:
            contato = ct.buscar(contatos, contato_id)
        else:
            contato = ct.por_nome(contatos, nome_unico) if nome_unico else None
            # Pelo nome da nota, com homônimos à vista ou o PDF no nome de outra pessoa: ninguém é
            # escolhido sozinho (1.21.0).
            if not nome and uma_pessoa:
                homonimos = self._homonimos(notas, todas, contato)
                if homonimos or outro_tomador:
                    contato, nome_unico = None, ""

        if contato:
            destinos = [{**d, "mensagem": cat.nota(self._cfg, d["nome"], d["papel"], notas)}
                        for d in ct.destinos(contatos, contato)]
            escolhido = ct.destino_escolhido(contatos, contato)["contato_id"]
        elif nome_unico:
            # Ainda não é contato: vira contato quando a mensagem for enviada.
            destinos = [{"contato_id": "", "nome": nome_unico, "telefone": "", "papel": "",
                         "mensagem": cat.nota(self._cfg, nome_unico, "", notas)}]
            escolhido = ""
        else:
            destinos, escolhido = [], ""
        return {
            "notas": [{
                "numero": n.numero,
                "paciente": n.paciente,
                "responsavel": responsavel(n),
                "valor_centavos": int(n.valor * 100),
                "competencia": n.competencia.isoformat(),
            } for n in notas],
            "total_centavos": sum(int(n.valor * 100) for n in notas),
            "mesma_pessoa": uma_pessoa,
            "homonimos": homonimos,
            "outro_tomador": {"numero": outro_tomador.numero, "tomador": outro_tomador.tomador,
                              "responsavel": responsavel(outro_tomador)} if outro_tomador else None,
            "conferencia": conferencia,
            "nome": contato["nome"] if contato else nome_unico,
            "contato_id": contato["id"] if contato else "",
            "destinos": destinos,
            "escolhido": escolhido,
            "contatos": sorted(({"id": c["id"], "nome": c["nome"], "telefone": c["telefone"]} for c in contatos),
                               key=lambda c: normalizar(c["nome"])),
            "colar_disponivel": self._colar_disponivel(),
            "colar_sozinho": self._cfg["colar_sozinho"],
        }

    @seguro
    def notas_enviar_lote(self, numeros: list, contato_id: str, destino_id: str, nome: str,
                          telefone: str, mensagem: str, colar: bool = False, conferencia: str = ""):
        """Copia todos os PDFs juntos, abre a conversa e (se pedido) tenta colar sozinho.
        `conferencia`: a da prévia (notas_preparar_lote); PDF diferente na pasta não é enviado."""
        telefone = msg.normalizar_telefone(telefone)
        notas, _, agora = self._lote(numeros)
        if conferencia != agora:
            return {"erro": "Os PDFs mudaram na pasta desde que esta mensagem foi preparada. Feche esta janela e "
                            "prepare de novo, para conferir para quem vai."}
        pasta = Path(self._cfg["pasta_notas"])
        caminhos = [pasta / n.arquivo for n in notas]
        faltando = [n.numero for n, c in zip(notas, caminhos) if not c.is_file()]
        if faltando:
            return {"erro": f"Não encontrei o PDF da nota nº {faltando[0]}. Ele foi movido ou renomeado?"}

        with self._armazem.editar(esquema.CONTATOS) as d:
            contatos = d["contatos"]
            if contato_id:
                principal = ct.buscar(contatos, contato_id)
                destino_id = destino_id or principal["id"]
                if destino_id != principal["id"] and destino_id not in {
                        r["contato_id"] for r in principal["responsaveis"]}:
                    return {"erro": "Escolha para quem vai a mensagem."}
                ct.buscar(contatos, destino_id)["telefone"] = telefone
                principal["envia_para"] = "" if destino_id == principal["id"] else destino_id
            else:
                if not (nome or "").strip():
                    return {"erro": "Escolha para quem vai a mensagem."}
                novo = ct.obter(contatos, nome, validar=False)  # nome do PDF da nota
                novo["telefone"] = telefone
                contato_id = destino_id = novo["id"]

        colar = bool(colar) and self._colar_disponivel()
        if colar != self._cfg["colar_sozinho"] and self._colar_disponivel():
            self._mudar_cfg({"colar_sozinho": colar})

        copiado = sistema.copiar_arquivos(caminhos)
        msg.abrir_conversa(telefone, mensagem, self._cfg["whatsapp_destino"])
        if not copiado:
            sistema.mostrar_na_pasta(caminhos[0])
        colando = colar and copiado
        if colando:
            threading.Thread(target=self._colar_e_avisar, daemon=True).start()
        # contato_id/destino_id: para o histórico de mensagens (1.18.0), também quando o contato acabou de nascer.
        return {"pdf_copiado": copiado, "colando": colando, "qtd": len(notas), "contato_id": contato_id,
                "destino_id": destino_id}

    def _colar_e_avisar(self) -> None:
        colou = sistema.colar_quando_abrir()
        if self._janela is not None:
            self._janela.evaluate_js(f"window.omacColagem && window.omacColagem({str(colou).lower()})")

    @seguro
    def notas_marcar_enviadas(self, numeros: list, enviadas: bool = True, conferencia: str | None = None):
        """`conferencia`: depois de enviar pela janela, a da prévia (marca só se os PDFs são os que
        foram enviados). Sem ela (marcar à mão), basta cada número estar uma vez só na pasta."""
        hoje = date.today().isoformat()
        numeros = {int(x) for x in numeros or []}
        if enviadas and numeros:  # desfazer continua sempre possível
            _, _, agora = self._lote(list(numeros))
            if conferencia is not None and conferencia != agora:
                return {"erro": "Os PDFs mudaram na pasta desde o envio, então não marquei. Confira a pasta e, se "
                                "estiver certo, marque na lista de notas a enviar."}
        with self._enviadas() as d:
            for n in numeros:
                if enviadas:
                    d["enviadas"][str(n)] = hoje
                else:
                    d["enviadas"].pop(str(n), None)
        return {}

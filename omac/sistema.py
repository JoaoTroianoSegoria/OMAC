"""Coisas que dependem do sistema operacional."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

WEBVIEW2_DOWNLOAD = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
_WEBVIEW2_ID = r"{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


def recurso(relativo: str) -> Path:
    """Caminho de um arquivo empacotado (funciona no .exe do PyInstaller)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / relativo


def abrir(caminho: str | Path) -> None:
    """Abre um arquivo ou pasta no programa padrão do sistema."""
    caminho = str(caminho)
    if sys.platform == "win32":
        os.startfile(caminho)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", caminho])
    else:
        subprocess.Popen(["xdg-open", caminho])


def imprimir(caminho: str | Path) -> bool:
    """Manda o arquivo para a impressora padrão pelo programa dele (Word, leitor de PDF…).

    Devolve False quando o sistema não sabe imprimir esse tipo direto: aí o arquivo é aberto
    e a pessoa imprime com Ctrl + P.
    """
    if sys.platform == "win32":
        try:
            os.startfile(str(caminho), "print")  # noqa: S606
            return True
        except OSError:
            pass
    abrir(caminho)
    return False


def mostrar_na_pasta(caminho: str | Path) -> None:
    caminho = Path(caminho)
    if sys.platform == "win32":
        subprocess.Popen(["explorer", "/select,", str(caminho)])
    else:
        abrir(caminho.parent)


def abrir_link(url: str) -> None:
    """Abre um link. Levanta OSError se ninguém no sistema souber abrir o endereço."""
    if url.startswith("whatsapp:"):
        if sys.platform != "win32":
            raise OSError("aplicativo do WhatsApp só no Windows")
        os.startfile(url)  # noqa: S606
        return
    import webbrowser

    if not webbrowser.open(url):
        raise OSError("nenhum navegador disponível")


def copiar_arquivo(caminho: str | Path) -> bool:
    """Põe o arquivo na área de transferência, como o Ctrl+C do Explorador."""
    return copiar_arquivos([caminho])


def copiar_arquivos(caminhos: list[str | Path]) -> bool:
    """Põe vários arquivos juntos na área de transferência: um Ctrl+V cola todos."""
    if sys.platform != "win32" or not caminhos:
        return False
    # Os caminhos vão pelo ambiente, um por linha, para não precisar escapar aspas no comando.
    try:
        resultado = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "Set-Clipboard -LiteralPath ($env:OMAC_ARQUIVOS -split \"`n\")"],
            env={**os.environ, "OMAC_ARQUIVOS": "\n".join(str(c) for c in caminhos)},
            creationflags=subprocess.CREATE_NO_WINDOW,
            capture_output=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return False  # quem chamou mostra o arquivo na pasta
    return resultado.returncode == 0


def colar_quando_abrir(titulo: str = "WhatsApp", limite: float = 15.0, espera: float = 1.5) -> bool:
    """Experimental: espera a janela do WhatsApp do computador ficar na frente e aperta Ctrl+V.

    Só cola se a janela da frente for mesmo o WhatsApp (título igual), para nunca colar em
    outro lugar. O Enter é sempre da pessoa. Devolve se colou.
    """
    if sys.platform != "win32":
        return False
    import ctypes
    import time

    user32 = ctypes.windll.user32

    def janela_da_frente():
        hwnd = user32.GetForegroundWindow()
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        return hwnd, buf.value.strip()

    fim = time.monotonic() + limite
    while time.monotonic() < fim:
        hwnd, nome = janela_da_frente()
        if nome == titulo:
            time.sleep(espera)  # a conversa termina de abrir
            if janela_da_frente()[0] != hwnd:
                return False  # a pessoa mudou de janela: não cola
            ctrl, v, solta = 0x11, 0x56, 0x2
            user32.keybd_event(ctrl, 0, 0, 0)
            user32.keybd_event(v, 0, 0, 0)
            user32.keybd_event(v, 0, solta, 0)
            user32.keybd_event(ctrl, 0, solta, 0)
            return True
        time.sleep(0.25)
    return False


def colar_sozinho_disponivel() -> bool:
    return sys.platform == "win32"


_CHAVE_INICIO = r"Software\Microsoft\Windows\CurrentVersion\Run"


def rodando_como_exe() -> bool:
    """Só o .exe no Windows: rodando pelo Python não há um programa para registrar ou trocar."""
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def inicio_automatico_disponivel() -> bool:
    return rodando_como_exe()


def _comando_de_inicio() -> str:
    return f'"{sys.executable}"'


def inicio_automatico_ligado(nome: str = "OMAC") -> str:
    """O comando registrado para abrir com o Windows, ou "" se não houver."""
    if sys.platform != "win32":
        return ""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CHAVE_INICIO) as k:
            return winreg.QueryValueEx(k, nome)[0]
    except OSError:
        return ""


def definir_inicio_automatico(ligar: bool, nome: str = "OMAC", comando: str | None = None) -> None:
    import winreg

    if ligar:
        # CreateKeyEx porque a chave Run não existe em todo Windows.
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _CHAVE_INICIO, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, nome, 0, winreg.REG_SZ, comando or _comando_de_inicio())
        return
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CHAVE_INICIO, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, nome)
    except FileNotFoundError:
        pass  # sem a chave ou sem o valor: já está desligado


def corrigir_inicio_automatico() -> None:
    """Se o .exe mudou de lugar ou de nome, atualiza o registro para não ficar quebrado."""
    if not inicio_automatico_disponivel():
        return
    registrado = inicio_automatico_ligado()
    if registrado and registrado != _comando_de_inicio():
        definir_inicio_automatico(True)


def memoria_gb() -> float | None:
    if sys.platform == "win32":
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return status.ullTotalPhys / 1024**3
        return None
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024**3
    except (ValueError, OSError, AttributeError):
        return None


def pc_modesto() -> bool:
    """PC com pouca memória ou poucos núcleos: melhor usar o visual otimizado."""
    mem = memoria_gb()
    return (os.cpu_count() or 1) <= 2 or (mem is not None and mem < 6)


def webview2_instalado() -> bool:
    """O OMAC desenha a tela com o WebView2 (o motor do Edge) no Windows."""
    if sys.platform != "win32":
        return True
    import winreg

    locais = [
        (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{_WEBVIEW2_ID}"),
        (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{_WEBVIEW2_ID}"),
        (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\EdgeUpdate\Clients\{_WEBVIEW2_ID}"),
    ]
    for raiz, chave in locais:
        try:
            with winreg.OpenKey(raiz, chave) as k:
                versao, _ = winreg.QueryValueEx(k, "pv")
                if versao and versao != "0.0.0.0":
                    return True
        except OSError:
            continue
    return False


def avisar_sem_webview2() -> None:
    import ctypes
    import webbrowser

    msg = (
        "Para abrir o OMAC é preciso o “Microsoft Edge WebView2 Runtime”, "
        "que é gratuito e da própria Microsoft.\n\n"
        "Clique em OK para abrir a página de download. Depois de instalar, abra o OMAC de novo."
    )
    MB_OKCANCEL, MB_ICONINFORMATION, IDOK = 0x1, 0x40, 1
    if ctypes.windll.user32.MessageBoxW(0, msg, "OMAC", MB_OKCANCEL | MB_ICONINFORMATION) == IDOK:
        webbrowser.open(WEBVIEW2_DOWNLOAD)


# --- Um OMAC aberto por vez (1.20.2) -----------------------------------------------------------

_TRAVA_INSTANCIA = None  # fica aberta enquanto o OMAC roda


def travar_instancia(pasta_dados) -> str:
    """Só um OMAC por pasta de dados: dois abertos poderiam desfazer a gravação um do outro.
    Devolve "" se pode abrir, ou o motivo de não abrir (outro aberto, ou não deu para conferir).
    No Windows, um mutex com nome; fora dele (só para desenvolver), uma trava de arquivo."""
    global _TRAVA_INSTANCIA
    import hashlib

    chave = hashlib.sha256(str(pasta_dados).lower().encode("utf-8")).hexdigest()[:24]
    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
        kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
        alca = kernel32.CreateMutexW(None, False, f"Local\\OMAC-{chave}")
        erro = ctypes.get_last_error()  # logo em seguida: outra chamada poderia trocar o valor
        ERROR_ALREADY_EXISTS = 183
        if not alca:  # sem conferir, não abre (ACCESS_DENIED, por exemplo, é outro OMAC aberto)
            return (f"Não consegui conferir se o OMAC já está aberto (erro {erro} do Windows). Feche as "
                    "janelas do OMAC e abra de novo; se continuar, reinicie o computador.")
        if erro == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(alca)  # o aviso não pode segurar a trava depois que o outro fechar
            return JA_ABERTO
        _TRAVA_INSTANCIA = alca
        return ""
    import fcntl
    from pathlib import Path

    Path(pasta_dados).mkdir(parents=True, exist_ok=True)
    arquivo = open(Path(pasta_dados) / ".omac-aberto", "w")  # noqa: SIM115 — fica aberto de propósito
    try:
        fcntl.flock(arquivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        arquivo.close()
        return JA_ABERTO
    _TRAVA_INSTANCIA = arquivo
    return ""


JA_ABERTO = "O OMAC já está aberto. Procure a janela dele na barra de tarefas."


def avisar_sem_abrir(msg: str) -> None:
    if sys.platform == "win32":
        import ctypes

        MB_ICONINFORMATION = 0x40
        ctypes.windll.user32.MessageBoxW(0, msg, "OMAC", MB_ICONINFORMATION)
    else:
        print(msg, file=sys.stderr)

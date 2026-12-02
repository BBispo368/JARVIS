"""Instalação no Windows do JarvisAgent.exe: instala/atualiza a si mesmo, sem instalador separado.

Fluxo: você baixa o JarvisAgent.exe e abre. Ele pergunta se pode instalar, copia a si mesmo para
%LOCALAPPDATA%\\Programs\\JarvisAgent, liga o início automático, libera o firewall (pede permissão
de administrador uma vez) e abre a cópia instalada, que fica como ícone perto do relógio.
Abrir um .exe mais novo depois atualiza a instalação do mesmo jeito.
"""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import time
import winreg  # noqa: F401  (só existe no Windows; este módulo só é importado lá)
from pathlib import Path

from . import VERSION
from .paths import NO_WINDOW

APP_NAME = "Jarvis Agent"
INSTALL_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Programs" / "JarvisAgent"
INSTALLED_EXE = INSTALL_DIR / "JarvisAgent.exe"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "JarvisAgent"
START_MENU = Path(os.environ.get("APPDATA", Path.home())) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
SHORTCUT = START_MENU / "Jarvis Agent.lnk"

MB_YESNO, MB_ICONQUESTION, MB_ICONINFO, MB_ICONERROR, IDYES = 0x4, 0x20, 0x40, 0x10, 6

FIREWALL_PS = (
    "Remove-NetFirewallRule -DisplayName 'Jarvis Agent HTTP','Jarvis Agent Descoberta' -ErrorAction SilentlyContinue; "
    "New-NetFirewallRule -DisplayName 'Jarvis Agent HTTP' -Direction Inbound -Protocol TCP -LocalPort 8765 "
    "-Action Allow -Profile Any | Out-Null; "
    "New-NetFirewallRule -DisplayName 'Jarvis Agent Descoberta' -Direction Inbound -Protocol UDP -LocalPort 8766 "
    "-Action Allow -Profile Any | Out-Null"
)
FIREWALL_REMOVE_PS = "Remove-NetFirewallRule -DisplayName 'Jarvis Agent HTTP','Jarvis Agent Descoberta' -ErrorAction SilentlyContinue"


def _box(text: str, flags: int) -> int:
    return ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, flags)


def _same(a: Path, b: Path) -> bool:
    return os.path.normcase(str(a.resolve())) == os.path.normcase(str(b.resolve()))


def _run_elevated_powershell(script: str) -> bool:
    """Roda PowerShell como administrador (aparece o aviso do UAC). Espera terminar."""
    import ctypes.wintypes as w  # noqa: PLC0415

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [("cbSize", w.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", w.HWND), ("lpVerb", w.LPCWSTR),
                    ("lpFile", w.LPCWSTR), ("lpParameters", w.LPCWSTR), ("lpDirectory", w.LPCWSTR),
                    ("nShow", ctypes.c_int), ("hInstApp", w.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", w.LPCWSTR), ("hkeyClass", w.HKEY), ("dwHotKey", w.DWORD),
                    ("hIconOrMonitor", w.HANDLE), ("hProcess", w.HANDLE)]

    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x00000040  # SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "runas"
    info.lpFile = "powershell.exe"
    info.lpParameters = f'-NoProfile -NonInteractive -WindowStyle Hidden -Command "{script}"'
    info.nShow = 0
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)):
        return False  # usuário recusou o UAC
    if info.hProcess:
        ctypes.windll.kernel32.WaitForSingleObject(info.hProcess, 60_000)
        ctypes.windll.kernel32.CloseHandle(info.hProcess)
    return True


def autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_VALUE)
            return True
    except OSError:
        return False


def set_autostart(enabled: bool) -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ, f'"{INSTALLED_EXE}"')
        else:
            try:
                winreg.DeleteValue(k, RUN_VALUE)
            except OSError:
                pass


def _kill_other_instances() -> None:
    subprocess.run(["taskkill", "/F", "/IM", "JarvisAgent.exe", "/FI", f"PID ne {os.getpid()}"],
                   capture_output=True, creationflags=NO_WINDOW)
    time.sleep(1.5)


def _create_shortcut() -> None:
    ps = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}'); "
          "$s.TargetPath = '{exe}'; $s.WorkingDirectory = '{dir}'; $s.Description = 'Jarvis Agent'; $s.Save()"
          ).format(lnk=SHORTCUT, exe=INSTALLED_EXE, dir=INSTALL_DIR)
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                   capture_output=True, creationflags=NO_WINDOW)


def _copy_self() -> None:
    INSTALL_DIR.mkdir(parents=True, exist_ok=True)
    for attempt in range(5):
        try:
            shutil.copy2(sys.executable, INSTALLED_EXE)
            return
        except PermissionError:
            time.sleep(1)  # a versão antiga ainda está fechando
    shutil.copy2(sys.executable, INSTALLED_EXE)


def handle_first_run() -> bool:
    """True se este processo instalou/atualizou e já abriu a cópia instalada (então deve sair)."""
    me = Path(sys.executable)
    if INSTALLED_EXE.exists() and _same(me, INSTALLED_EXE):
        return False  # já é a cópia instalada: roda normal

    updating = INSTALLED_EXE.exists()
    if updating:
        question = (f"Atualizar o Jarvis Agent instalado para a versão {VERSION}?\n\n"
                    "Suas configurações e o pareamento com o celular continuam.")
    else:
        question = ("Instalar o Jarvis Agent neste PC?\n\n"
                    "• Ele fica como um ícone perto do relógio e inicia junto com o Windows.\n"
                    "• O Windows vai pedir permissão de administrador uma vez, para liberar o firewall "
                    "e o celular conseguir se conectar.\n\n"
                    "Escolha 'Não' para só rodar agora, sem instalar.")
    if _box(question, MB_YESNO | MB_ICONQUESTION) != IDYES:
        return False  # roda esta cópia sem instalar

    try:
        if updating:
            _kill_other_instances()
        _copy_self()
        set_autostart(True)
        _create_shortcut()
        firewall_ok = True if updating else _run_elevated_powershell(FIREWALL_PS)
        subprocess.Popen([str(INSTALLED_EXE)], cwd=str(INSTALL_DIR), creationflags=0x00000008)  # DETACHED_PROCESS
    except Exception as e:  # noqa: BLE001
        _box(f"Não consegui instalar: {e}", MB_ICONERROR)
        return True

    if updating:
        _box(f"Jarvis Agent atualizado para a versão {VERSION}.", MB_ICONINFO)
    else:
        extra = "" if firewall_ok else ("\n\nO firewall não foi liberado (permissão negada). Se o celular não "
                                        "conectar, abra este instalador de novo e aceite o pedido de administrador.")
        _box("Pronto! O Jarvis Agent está rodando: procure o ícone perto do relógio.\n\n"
             "No celular: Jarvis → Ajustes → Parear com o PC, e digite o código que aparece "
             "ao clicar no ícone." + extra, MB_ICONINFO)
    return True


def uninstall() -> None:
    if _box("Remover o Jarvis Agent deste PC? (suas configurações em %APPDATA%\\Jarvis ficam guardadas)",
            MB_YESNO | MB_ICONQUESTION) != IDYES:
        return
    set_autostart(False)
    try:
        SHORTCUT.unlink()
    except OSError:
        pass
    _run_elevated_powershell(FIREWALL_REMOVE_PS)
    _kill_other_instances()
    # O próprio .exe não consegue se apagar enquanto roda: um cmd apaga a pasta logo depois.
    subprocess.Popen(f'cmd /c timeout /t 3 /nobreak >nul & rmdir /s /q "{INSTALL_DIR}"',
                     shell=True, creationflags=NO_WINDOW)
    _box("Jarvis Agent removido.", MB_ICONINFO)

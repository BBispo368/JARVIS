"""Pacote de ferramentas do PC (fase 2): energia, volume, brilho, arquivos, teclado, processos,
lembretes, rotinas, música e mais.

Cada ferramenta é uma função `inp -> str` registrada em `build()`. O foco é o Windows; macOS e
Linux têm o equivalente quando existe um comando padrão.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import agent
from .agent import SYSTEM, Tool, ToolError, _sp_Popen, _sp_run, normalize, obj_schema, run, truncate, which_first
from .paths import DATA_DIR

WIN = SYSTEM == "Windows"
MAC = SYSTEM == "Darwin"


def _ps(script: str, timeout: int = 20) -> str:
    """Roda PowerShell com saída em UTF-8 (acentos corretos)."""
    return run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + script], timeout=timeout)


def _open_path(path: Path) -> None:
    if WIN:
        os.startfile(str(path))  # noqa: S606 - caminho já validado
    elif MAC:
        _sp_Popen(["open", str(path)])
    else:
        _sp_Popen(["xdg-open", str(path)])


# ==========================================================================
# Energia
# ==========================================================================

POWER_ACTIONS = ["shutdown", "restart", "sleep", "hibernate", "monitor_off", "cancel"]
NEEDS_CONFIRM = {"shutdown", "restart", "hibernate"}
_timers: List[threading.Timer] = []


def _power_now(action: str) -> None:
    if WIN:
        if action == "sleep":
            _ps("Add-Type -AssemblyName System.Windows.Forms; "
                "[System.Windows.Forms.Application]::SetSuspendState('Suspend', $false, $false) | Out-Null")
        elif action == "hibernate":
            run(["shutdown", "/h"])
        elif action == "monitor_off":
            import ctypes  # noqa: PLC0415
            # HWND_BROADCAST, WM_SYSCOMMAND, SC_MONITORPOWER, 2 = desligar
            ctypes.windll.user32.PostMessageW(0xFFFF, 0x0112, 0xF170, 2)
    elif MAC:
        cmd = {"sleep": ["pmset", "sleepnow"], "monitor_off": ["pmset", "displaysleepnow"],
               "hibernate": ["pmset", "sleepnow"]}[action]
        run(cmd)
    else:
        cmd = {"sleep": ["systemctl", "suspend"], "hibernate": ["systemctl", "hibernate"],
               "monitor_off": ["xset", "dpms", "force", "off"]}[action]
        run(cmd)


def make_power(runtime: Any) -> Callable[[Dict[str, Any]], str]:
    def handler(inp: Dict[str, Any]) -> str:
        action = str(inp.get("action", ""))
        if action not in POWER_ACTIONS:
            raise ToolError(f"ação inválida: {action}")
        minutes = max(0, int(inp.get("delay_minutes") or 0))
        if action in NEEDS_CONFIRM and not inp.get("confirmed"):
            raise ToolError("ação irreversível: pergunte ao Breno se ele tem certeza e chame de novo com confirmed=true")

        if action == "cancel":
            for t in _timers:
                t.cancel()
            n = len(_timers)
            _timers.clear()
            if WIN:
                _sp_run(["shutdown", "/a"], capture_output=True)  # sem erro se não havia nada agendado
            elif not MAC:
                _sp_run(["shutdown", "-c"], capture_output=True)
            return f"Cancelado. ({n} ação(ões) agendada(s) removida(s); desligamento do sistema abortado se havia.)"

        if action in ("shutdown", "restart"):
            seconds = max(30, minutes * 60)  # sempre uma janela para "cancela o desligamento"
            verb = "desligar" if action == "shutdown" else "reiniciar"
            if WIN:
                flag = "/s" if action == "shutdown" else "/r"
                run(["shutdown", flag, "/t", str(seconds), "/c",
                     f"O Jarvis vai {verb} o PC. Diga 'cancela o desligamento' para cancelar."])
            elif MAC:
                script = "shut down" if action == "shutdown" else "restart"
                t = threading.Timer(seconds, lambda: run(["osascript", "-e", f'tell app "System Events" to {script}']))
                t.daemon = True
                t.start()
                _timers.append(t)
            else:
                run(["shutdown", "-h" if action == "shutdown" else "-r", f"+{max(1, seconds // 60)}"])
            runtime.notify("Jarvis", f"O PC vai {verb} em {_fmt_secs(seconds)}. Diga 'cancela o desligamento' para cancelar.")
            return f"O PC vai {verb} em {_fmt_secs(seconds)}."

        if minutes > 0:
            t = threading.Timer(minutes * 60, _power_now, args=(action,))
            t.daemon = True
            t.start()
            _timers.append(t)
            return f"Agendado: {action} em {minutes} min."
        _power_now(action)
        return {"sleep": "Suspendendo o PC.", "hibernate": "Hibernando o PC.", "monitor_off": "Monitor desligado."}[action]

    return handler


def _fmt_secs(s: int) -> str:
    if s < 120:
        return f"{s} segundos"
    if s < 7200:
        return f"{s // 60} minutos"
    return f"{s // 3600} h {s % 3600 // 60} min"


# ==========================================================================
# Volume e brilho
# ==========================================================================

def _win_keys(*vks: int, repeat: int = 1) -> None:
    import ctypes  # noqa: PLC0415
    kb = ctypes.windll.user32.keybd_event
    for _ in range(repeat):
        for vk in vks:
            kb(vk, 0, 0, 0)
        for vk in reversed(vks):
            kb(vk, 0, 2, 0)  # KEYEVENTF_KEYUP


def tool_volume(inp: Dict[str, Any]) -> str:
    level = inp.get("level")
    if level is None:
        raise ToolError("informe o nível de 0 a 100")
    level = max(0, min(100, int(level)))
    if WIN:
        # Sem bibliotecas: zera com a tecla de volume (2% por toque) e sobe até o nível.
        _win_keys(0xAE, repeat=50)
        _win_keys(0xAF, repeat=round(level / 2))
    elif MAC:
        run(["osascript", "-e", f"set volume output volume {level}"])
    else:
        if not which_first("pactl"):
            raise ToolError("preciso do 'pactl' para mexer no volume")
        run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{level}%"])
    return f"Volume em {level}%."


def tool_brightness(inp: Dict[str, Any]) -> str:
    level = max(0, min(100, int(inp.get("level") or 0)))
    if WIN:
        try:
            _ps(f"(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods)"
                f".WmiSetBrightness(1, {level})")
        except ToolError:
            raise ToolError("este monitor não aceita mudar o brilho pelo Windows (costuma funcionar só em notebooks)")
    elif MAC:
        raise ToolError("mudar o brilho no macOS precisa de um app extra (ex.: 'brightness' do Homebrew)")
    else:
        if not which_first("brightnessctl"):
            raise ToolError("preciso do 'brightnessctl' para mudar o brilho")
        run(["brightnessctl", "set", f"{level}%"])
    return f"Brilho em {level}%."


def tool_dark_mode(inp: Dict[str, Any]) -> str:
    on = bool(inp.get("on"))
    if not WIN:
        raise ToolError("por enquanto só sei trocar o tema no Windows")
    value = 0 if on else 1
    key = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
        run(["reg", "add", key, "/v", name, "/t", "REG_DWORD", "/d", str(value), "/f"])
    return "Modo escuro ligado." if on else "Modo claro ligado."


# ==========================================================================
# Pastas e arquivos
# ==========================================================================

FOLDERS = ["downloads", "documentos", "area_de_trabalho", "imagens", "musicas", "videos", "pasta_pessoal"]
_SHELL_FOLDERS = {
    "documentos": "Personal", "area_de_trabalho": "Desktop", "imagens": "My Pictures",
    "musicas": "My Music", "videos": "My Video", "downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
}
_DEFAULT_NAMES = {
    "documentos": ["Documents", "Documentos"], "area_de_trabalho": ["Desktop", "Área de Trabalho"],
    "imagens": ["Pictures", "Imagens"], "musicas": ["Music", "Músicas"], "videos": ["Videos", "Vídeos"],
    "downloads": ["Downloads"],
}


def known_folder(name: str) -> Path:
    """Caminho real de uma pasta do usuário (respeita OneDrive/pastas movidas no Windows)."""
    home = Path.home()
    if name == "pasta_pessoal":
        return home
    if WIN:
        try:
            import winreg  # noqa: PLC0415
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                raw, _ = winreg.QueryValueEx(k, _SHELL_FOLDERS[name])
                p = Path(os.path.expandvars(raw))
                if p.exists():
                    return p
        except OSError:
            pass
    for candidate in _DEFAULT_NAMES.get(name, []):
        p = home / candidate
        if p.exists():
            return p
    raise ToolError(f"não encontrei a pasta {name}")


def tool_open_folder(inp: Dict[str, Any]) -> str:
    name = str(inp.get("folder", ""))
    if name not in FOLDERS:
        raise ToolError(f"pasta inválida: {name}")
    path = known_folder(name)
    _open_path(path)
    return f"Abri {path}."


def _search_roots() -> List[Path]:
    roots = []
    for f in ("area_de_trabalho", "documentos", "downloads", "imagens", "videos", "musicas"):
        try:
            roots.append(known_folder(f))
        except ToolError:
            pass
    return list(dict.fromkeys(roots))


def find_files(query: str, roots: List[Path], limit: int = 10, max_seconds: float = 5.0,
               max_depth: int = 6) -> List[Path]:
    q = normalize(query)
    if not q:
        return []
    tokens = q.split()
    deadline = time.time() + max_seconds
    hits: List[Path] = []
    for root in roots:
        base_depth = len(root.parts)
        for dirpath, dirnames, filenames in os.walk(root):
            if time.time() > deadline:
                break
            # Pula pastas ocultas, de sistema e de dependências pesadas.
            dirnames[:] = [d for d in dirnames if not d.startswith((".", "$")) and d not in
                           ("node_modules", "AppData", "__pycache__", "venv", ".git")]
            if len(Path(dirpath).parts) - base_depth >= max_depth:
                dirnames[:] = []
            for fn in filenames:
                n = normalize(fn)
                if q in n or all(t in n for t in tokens):
                    hits.append(Path(dirpath) / fn)
    hits.sort(key=lambda p: (not normalize(p.stem).startswith(q), -_mtime(p)))
    return hits[:limit]


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def _describe(p: Path) -> str:
    when = datetime.fromtimestamp(_mtime(p)).strftime("%d/%m %H:%M")
    return f"{p}  (modificado {when})"


def tool_find_files(inp: Dict[str, Any]) -> str:
    query = str(inp.get("query", "")).strip()
    hits = find_files(query, _search_roots())
    if not hits:
        return f"Nenhum arquivo com '{query}' no nome na Área de Trabalho, Documentos, Downloads, Imagens, Vídeos ou Músicas."
    return "Arquivos encontrados (use pc_open_file com o caminho para abrir):\n" + "\n".join(_describe(p) for p in hits)


def tool_recent_files(inp: Dict[str, Any]) -> str:
    folder = str(inp.get("folder") or "downloads")
    count = max(1, min(15, int(inp.get("count") or 5)))
    path = known_folder(folder if folder in FOLDERS else "downloads")
    files = [p for p in path.iterdir() if p.is_file() and not p.name.startswith((".", "~$"))]
    files.sort(key=_mtime, reverse=True)
    if not files:
        return f"A pasta {path} está vazia."
    return f"Mais recentes em {path}:\n" + "\n".join(_describe(p) for p in files[:count])


def tool_open_file(inp: Dict[str, Any]) -> str:
    raw = str(inp.get("path", "")).strip().strip('"')
    if not raw:
        raise ToolError("informe o caminho do arquivo (use pc_find_files para achar)")
    path = Path(raw).expanduser()
    if not path.is_absolute():
        hits = find_files(raw, _search_roots(), limit=1)
        if not hits:
            raise ToolError(f"não achei '{raw}'")
        path = hits[0]
    try:
        path = path.resolve(strict=True)
    except OSError:
        raise ToolError(f"o arquivo não existe: {path}")
    # Só abre coisas dentro da pasta do usuário (nada de executáveis do sistema).
    home = Path.home().resolve()
    if home not in path.parents and path != home:
        raise ToolError("por segurança só abro arquivos dentro da sua pasta de usuário")
    if path.suffix.lower() in (".exe", ".bat", ".cmd", ".ps1", ".vbs", ".msi", ".scr", ".com", ".js", ".jse", ".wsf"):
        raise ToolError("por segurança não executo programas ou scripts; use pc_open_app para programas instalados")
    _open_path(path)
    return f"Abri {path.name}."


# ==========================================================================
# Teclado e área de transferência
# ==========================================================================

# Atalho falado -> teclas (códigos virtuais do Windows).
HOTKEYS: Dict[str, List[int]] = {
    "copiar": [0x11, ord("C")], "colar": [0x11, ord("V")], "recortar": [0x11, ord("X")],
    "desfazer": [0x11, ord("Z")], "refazer": [0x11, ord("Y")], "selecionar_tudo": [0x11, ord("A")],
    "salvar": [0x11, ord("S")], "nova_aba": [0x11, ord("T")], "fechar_aba": [0x11, ord("W")],
    "reabrir_aba": [0x11, 0x10, ord("T")], "proxima_aba": [0x11, 0x09], "buscar": [0x11, ord("F")],
    "alternar_janela": [0x12, 0x09], "fechar_janela": [0x12, 0x73], "mostrar_area_de_trabalho": [0x5B, ord("D")],
    "print_de_area": [0x5B, 0x10, ord("S")], "gerenciador_de_tarefas": [0x11, 0x10, 0x1B],
    "atualizar": [0x74], "tela_cheia": [0x7A], "enter": [0x0D], "esc": [0x1B], "espaco": [0x20],
    "explorador_de_arquivos": [0x5B, ord("E")], "configuracoes": [0x5B, ord("I")],
}
_MAC_HOTKEYS = {"copiar": ("c", "command"), "colar": ("v", "command"), "recortar": ("x", "command"),
                "desfazer": ("z", "command"), "selecionar_tudo": ("a", "command"), "salvar": ("s", "command"),
                "nova_aba": ("t", "command"), "fechar_aba": ("w", "command"), "buscar": ("f", "command")}
_XDOTOOL = {"copiar": "ctrl+c", "colar": "ctrl+v", "recortar": "ctrl+x", "desfazer": "ctrl+z", "refazer": "ctrl+y",
            "selecionar_tudo": "ctrl+a", "salvar": "ctrl+s", "nova_aba": "ctrl+t", "fechar_aba": "ctrl+w",
            "reabrir_aba": "ctrl+shift+t", "proxima_aba": "ctrl+Tab", "buscar": "ctrl+f", "alternar_janela": "alt+Tab",
            "fechar_janela": "alt+F4", "mostrar_area_de_trabalho": "super+d", "atualizar": "F5", "tela_cheia": "F11",
            "enter": "Return", "esc": "Escape", "espaco": "space"}


def tool_hotkey(inp: Dict[str, Any]) -> str:
    name = str(inp.get("shortcut", ""))
    if name not in HOTKEYS:
        raise ToolError(f"atalho desconhecido: {name}")
    times = max(1, min(10, int(inp.get("times") or 1)))
    for _ in range(times):
        if WIN:
            _win_keys(*HOTKEYS[name])
        elif MAC:
            if name not in _MAC_HOTKEYS:
                raise ToolError(f"o atalho {name} ainda não existe no macOS")
            key, mod = _MAC_HOTKEYS[name]
            run(["osascript", "-e", f'tell application "System Events" to keystroke "{key}" using {mod} down'])
        else:
            if not which_first("xdotool") or name not in _XDOTOOL:
                raise ToolError("preciso do 'xdotool' para usar atalhos neste Linux")
            run(["xdotool", "key", _XDOTOOL[name]])
        time.sleep(0.15)
    return f"Atalho {name.replace('_', ' ')} enviado."


def _win_type(text: str) -> None:
    import ctypes  # noqa: PLC0415
    from ctypes import wintypes as w  # noqa: PLC0415

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD), ("time", w.DWORD),
                    ("dwExtraInfo", ctypes.c_size_t)]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD), ("dwFlags", w.DWORD),
                    ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", w.DWORD), ("u", _U)]

    send = ctypes.windll.user32.SendInput
    send.argtypes = [w.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    KEYEVENTF_UNICODE, KEYEVENTF_KEYUP = 0x0004, 0x0002
    for ch in text:
        if ch == "\n":
            _win_keys(0x0D)
            continue
        for unit in _utf16_units(ch):  # emojis viram 2 unidades UTF-16
            down = INPUT(type=1, u=_U(ki=KEYBDINPUT(0, unit, KEYEVENTF_UNICODE, 0, 0)))
            up = INPUT(type=1, u=_U(ki=KEYBDINPUT(0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0)))
            arr = (INPUT * 2)(down, up)
            send(2, arr, ctypes.sizeof(INPUT))
        time.sleep(0.005)


def _utf16_units(ch: str) -> List[int]:
    data = ch.encode("utf-16-le")
    return [int.from_bytes(data[i:i + 2], "little") for i in range(0, len(data), 2)]


def tool_type_text(inp: Dict[str, Any]) -> str:
    text = str(inp.get("text", ""))
    if not text:
        raise ToolError("nada para digitar")
    if len(text) > 4000:
        raise ToolError("texto grande demais para digitar (máx. 4000 caracteres); use pc_clipboard e cole")
    time.sleep(0.3)
    if WIN:
        _win_type(text)
    elif MAC:
        run(["osascript", "-e", f'tell application "System Events" to keystroke {json.dumps(text)}'])
    else:
        if not which_first("xdotool"):
            raise ToolError("preciso do 'xdotool' para digitar neste Linux")
        run(["xdotool", "type", "--delay", "8", text])
    return f"Digitei {len(text)} caracteres na janela ativa."


def tool_clipboard_get(_: Dict[str, Any]) -> str:
    if WIN:
        text = _ps("Get-Clipboard -Raw")
    elif MAC:
        text = run(["pbpaste"])
    else:
        tool = which_first("wl-paste", "xclip", "xsel")
        if tool is None:
            raise ToolError("instale wl-paste, xclip ou xsel")
        args = {"wl-paste": ["wl-paste", "-n"], "xclip": ["xclip", "-selection", "clipboard", "-o"],
                "xsel": ["xsel", "--clipboard", "--output"]}[tool]
        text = run(args)
    return truncate(text, 3000) if text.strip() else "A área de transferência está vazia (ou não tem texto)."


# ==========================================================================
# Processos
# ==========================================================================

_PROTECTED = {"system", "csrss", "wininit", "winlogon", "lsass", "services", "smss", "svchost", "dwm",
              "registry", "fontdrvhost", "audiodg", "jarvisagent", "python", "pythonw", "explorer", "init", "systemd"}


def tool_processes(inp: Dict[str, Any]) -> str:
    by = "memória" if str(inp.get("sort", "memory")) != "cpu" else "CPU"
    if WIN:
        sort_field = "WorkingSet64" if by == "memória" else "CPU"
        out = _ps("Get-Process | Group-Object ProcessName | ForEach-Object { [pscustomobject]@{ "
                  "Name=$_.Name; Count=$_.Count; MB=[math]::Round(($_.Group | Measure-Object WorkingSet64 -Sum).Sum/1MB); "
                  "CPU=[math]::Round(($_.Group | Measure-Object CPU -Sum).Sum) } } | "
                  f"Sort-Object {'MB' if sort_field == 'WorkingSet64' else 'CPU'} -Descending | "
                  "Select-Object -First 8 | ConvertTo-Json -Compress")
        rows = json.loads(out) if out else []
        rows = rows if isinstance(rows, list) else [rows]
        lines = [f"- {r['Name']}: {r['MB']} MB de memória, {r['CPU']} s de CPU" +
                 (f" ({r['Count']} processos)" if r.get("Count", 1) > 1 else "") for r in rows]
    else:
        key = "-%mem" if by == "memória" else "-%cpu"
        out = run(["ps", "-eo", "comm,%cpu,%mem", f"--sort={key}"]) if not MAC else \
            run(["ps", "-Aco", "comm,%cpu,%mem", "-r" if by == "CPU" else "-m"])
        lines = ["- " + " ".join(l.split()) for l in out.splitlines()[1:9]]
    return f"Programas que mais usam {by}:\n" + "\n".join(lines)


def tool_kill_process(inp: Dict[str, Any]) -> str:
    name = str(inp.get("name", "")).strip()
    base = normalize(Path(name).stem).replace(" ", "")
    if not base:
        raise ToolError("informe o nome do programa")
    if base in _PROTECTED:
        raise ToolError(f"por segurança não encerro '{name}' (processo do sistema ou do próprio Jarvis)")
    if not inp.get("confirmed"):
        raise ToolError("encerrar à força pode perder trabalho não salvo: confirme com o Breno e chame de novo "
                        "com confirmed=true (para fechar normalmente, use pc_window com action=close)")
    if WIN:
        exe = name if name.lower().endswith(".exe") else f"{name}.exe"
        out = _sp_run(["taskkill", "/F", "/T", "/IM", exe], capture_output=True)
        if out.returncode != 0:
            msg = (agent.decode_output(out.stderr) or agent.decode_output(out.stdout)).strip()[:200]
            raise ToolError(f"não consegui encerrar {exe}: {msg}")
    else:
        out = _sp_run(["pkill", "-f", name], capture_output=True)
        if out.returncode != 0:
            raise ToolError(f"nenhum processo '{name}' encontrado")
    return f"Encerrei {name}."


def tool_empty_recycle_bin(inp: Dict[str, Any]) -> str:
    if not inp.get("confirmed"):
        raise ToolError("isso apaga de vez os arquivos da lixeira: confirme com o Breno e chame de novo com confirmed=true")
    if WIN:
        _ps("Clear-RecycleBin -Force -ErrorAction SilentlyContinue")
    elif MAC:
        run(["osascript", "-e", 'tell application "Finder" to empty trash'])
    else:
        trash = Path.home() / ".local/share/Trash"
        for sub in ("files", "info"):
            for p in (trash / sub).glob("*"):
                _sp_run(["rm", "-rf", str(p)])
    return "Lixeira esvaziada."


# ==========================================================================
# Lembretes e notificações
# ==========================================================================

class Reminders:
    """Lembretes guardados em reminders.json; um thread dispara a notificação na hora."""

    def __init__(self, runtime: Any, path: Path = DATA_DIR / "reminders.json"):
        self.runtime = runtime
        self.path = path
        self.lock = threading.Lock()
        self.items: List[Dict[str, Any]] = self._load()
        self._thread: Optional[threading.Thread] = None

    def _load(self) -> List[Dict[str, Any]]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def _save(self) -> None:
        try:
            self.path.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="jarvis-reminders", daemon=True)
            self._thread.start()

    def add(self, text: str, when: datetime) -> Dict[str, Any]:
        item = {"id": uuid.uuid4().hex[:6], "text": text, "at": when.isoformat(timespec="seconds")}
        with self.lock:
            self.items.append(item)
            self.items.sort(key=lambda i: i["at"])
            self._save()
        return item

    def cancel(self, ident: str) -> int:
        with self.lock:
            before = len(self.items)
            if ident in ("todos", "all", "*"):
                self.items = []
            else:
                q = normalize(ident)
                self.items = [i for i in self.items if i["id"] != ident and q not in normalize(i["text"])]
            self._save()
            return before - len(self.items)

    def due(self, now: datetime) -> List[Dict[str, Any]]:
        with self.lock:
            fired = [i for i in self.items if datetime.fromisoformat(i["at"]) <= now]
            if fired:
                self.items = [i for i in self.items if i not in fired]
                self._save()
            return fired

    def _loop(self) -> None:
        while True:
            for item in self.due(datetime.now()):
                self.runtime.notify("Lembrete do Jarvis", item["text"])
                if WIN:
                    try:
                        import winsound  # noqa: PLC0415
                        winsound.MessageBeep(0x40)
                    except Exception:  # noqa: BLE001
                        pass
            time.sleep(10)


def parse_when(inp: Dict[str, Any], now: Optional[datetime] = None) -> datetime:
    now = now or datetime.now()
    if inp.get("minutes"):
        return now + timedelta(minutes=float(inp["minutes"]))
    at = str(inp.get("at") or "").strip()
    m = re.fullmatch(r"(\d{1,2})[:h](\d{2})?", at)
    if not m:
        raise ToolError("diga quando: minutes (ex.: 30) ou at no formato HH:MM (ex.: 15:00)")
    hour, minute = int(m.group(1)), int(m.group(2) or 0)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ToolError(f"horário inválido: {at}")
    when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return when if when > now else when + timedelta(days=1)


def make_reminder_tools(runtime: Any) -> List[Tool]:
    reminders = Reminders(runtime)
    runtime.on_start(reminders.start)
    runtime.reminders = reminders

    def add(inp: Dict[str, Any]) -> str:
        text = str(inp.get("text", "")).strip()
        if not text:
            raise ToolError("qual é o lembrete?")
        when = parse_when(inp)
        reminders.add(text, when)
        return f"Lembrete marcado para {when.strftime('%d/%m às %H:%M')}: {text}"

    def manage(inp: Dict[str, Any]) -> str:
        action = str(inp.get("action", "list"))
        if action == "cancel":
            n = reminders.cancel(str(inp.get("id_or_text", "")))
            return f"{n} lembrete(s) cancelado(s)."
        if not reminders.items:
            return "Nenhum lembrete marcado no PC."
        return "Lembretes:\n" + "\n".join(
            f"- [{i['id']}] {datetime.fromisoformat(i['at']).strftime('%d/%m %H:%M')}: {i['text']}" for i in reminders.items)

    def notify(inp: Dict[str, Any]) -> str:
        runtime.notify(str(inp.get("title") or "Jarvis"), str(inp.get("text", "")))
        return "Notificação mostrada no PC."

    return [
        Tool("pc_reminder", "Marcando lembrete no PC",
             "Marca um lembrete que aparece como notificação no computador. Use minutes (daqui a N minutos) "
             "ou at (horário HH:MM de hoje/amanhã). Passe 0/\"\" no que não usar.",
             obj_schema({"text": {"type": "string", "description": "O que lembrar"},
                         "minutes": {"type": "number", "description": "Daqui a quantos minutos (0 se usar at)"},
                         "at": {"type": "string", "description": "Horário HH:MM (\"\" se usar minutes)"}}),
             add),
        Tool("pc_reminders", "Vendo lembretes do PC",
             "Lista ou cancela lembretes do computador. action=list ou cancel; para cancelar, passe o id, parte do "
             "texto ou 'todos'.",
             obj_schema({"action": {"type": "string", "enum": ["list", "cancel"]},
                         "id_or_text": {"type": "string", "description": "Id, parte do texto ou 'todos' (\"\" em list)"}}),
             manage),
        Tool("pc_notify", "Notificando no PC", "Mostra uma notificação na tela do computador agora.",
             obj_schema({"title": {"type": "string"}, "text": {"type": "string"}}), notify),
    ]


# ==========================================================================
# Música e vídeo
# ==========================================================================

def youtube_first_video(query: str, timeout: float = 8) -> Optional[str]:
    """Id do primeiro vídeo da busca do YouTube (lê a página de resultados; sem chave de API)."""
    url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(query)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "pt-BR"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            html = r.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    m = re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', html)
    return m.group(1) if m else None


def tool_play_music(inp: Dict[str, Any]) -> str:
    query = str(inp.get("query", "")).strip()
    service = str(inp.get("service") or "youtube")
    if not query:
        raise ToolError("o que tocar?")
    if service == "spotify":
        uri = "spotify:search:" + urllib.parse.quote(query)
        try:
            if WIN:
                os.startfile(uri)  # noqa: S606
            else:
                _sp_Popen(["open" if MAC else "xdg-open", uri])
            return f"Abri a busca '{query}' no Spotify (toque em play no primeiro resultado)."
        except OSError:
            service = "youtube"  # Spotify não instalado: cai pro YouTube
    vid = youtube_first_video(query)
    url = f"https://www.youtube.com/watch?v={vid}" if vid else \
        "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(query)
    import webbrowser  # noqa: PLC0415
    webbrowser.open(url)
    return f"Tocando '{query}' no YouTube." if vid else f"Abri a busca '{query}' no YouTube."


# ==========================================================================
# Rotinas
# ==========================================================================

def make_routine_tool(cfg: Dict[str, Any], runtime: Any) -> Optional[Tool]:
    routines: Dict[str, Dict[str, Any]] = cfg.get("routines") or {}
    if not routines:
        return None

    def handler(inp: Dict[str, Any]) -> str:
        name = str(inp.get("name", ""))
        routine = routines.get(name)
        if routine is None:
            raise ToolError(f"rotina '{name}' não existe no config.json")
        done = []
        for step in routine.get("steps", []):
            tool = runtime.tools.get(step.get("tool", "")) if runtime else None
            if tool is None or tool.name == "pc_run_routine":
                done.append(f"{step.get('tool')}: ferramenta inexistente")
                continue
            try:
                done.append(f"{tool.name}: {tool.handler(step.get('input') or {})}")
            except ToolError as e:
                done.append(f"{tool.name}: falhou ({e})")
            time.sleep(float(step.get("wait", 0.5)))
        return f"Rotina {name} executada:\n" + "\n".join(f"- {d}" for d in done)

    listing = "; ".join(f"{n}: {r.get('description', '')}" for n, r in sorted(routines.items()))
    return Tool("pc_run_routine", "Executando rotina no PC",
                "Executa uma rotina (sequência de ações) definida pelo Breno no config.json. Rotinas -> " + listing,
                obj_schema({"name": {"type": "string", "enum": sorted(routines)}}), handler)


# ==========================================================================
# Registro
# ==========================================================================

def build(cfg: Dict[str, Any], runtime: Any) -> List[Tool]:
    tools = [
        Tool("pc_power", "Mexendo na energia do PC",
             "Desliga, reinicia, suspende, hiberna ou desliga o monitor do computador; ou cancela um desligamento "
             "agendado. Desligar/reiniciar/hibernar são irreversíveis: SEMPRE pergunte antes se ele tem certeza e só "
             "então chame com confirmed=true. Desligar e reiniciar sempre esperam pelo menos 30 s (dá para cancelar). "
             "delay_minutes agenda para daqui a N minutos (0 = agora).",
             obj_schema({"action": {"type": "string", "enum": POWER_ACTIONS},
                         "delay_minutes": {"type": "integer", "description": "Minutos de espera (0 = agora)"},
                         "confirmed": {"type": "boolean", "description": "true só depois que o Breno confirmou"}}),
             make_power(runtime)),
        Tool("pc_volume", "Ajustando o volume do PC",
             "Coloca o volume do computador num nível exato de 0 a 100 (para aumentar/baixar um pouco, use pc_media).",
             obj_schema({"level": {"type": "integer", "description": "0 a 100"}}), tool_volume),
        Tool("pc_brightness", "Ajustando o brilho do PC", "Muda o brilho da tela (0 a 100). Funciona em notebooks.",
             obj_schema({"level": {"type": "integer", "description": "0 a 100"}}), tool_brightness),
        Tool("pc_dark_mode", "Trocando o tema do PC", "Liga (on=true) ou desliga o modo escuro do Windows.",
             obj_schema({"on": {"type": "boolean"}}), tool_dark_mode),
        Tool("pc_open_folder", "Abrindo pasta no PC",
             "Abre uma pasta do usuário no explorador de arquivos.",
             obj_schema({"folder": {"type": "string", "enum": FOLDERS}}), tool_open_folder),
        Tool("pc_find_files", "Procurando arquivos no PC",
             "Procura arquivos pelo nome (aproximado) na Área de Trabalho, Documentos, Downloads, Imagens, Vídeos e "
             "Músicas. Devolve caminhos para usar em pc_open_file.",
             obj_schema({"query": {"type": "string", "description": "Parte do nome do arquivo"}}), tool_find_files),
        Tool("pc_recent_files", "Vendo arquivos recentes no PC",
             "Lista os arquivos mais recentes de uma pasta (padrão: Downloads), ex.: 'qual foi o último arquivo que baixei'.",
             obj_schema({"folder": {"type": "string", "enum": FOLDERS}, "count": {"type": "integer"}}), tool_recent_files),
        Tool("pc_open_file", "Abrindo arquivo no PC",
             "Abre um arquivo com o programa padrão. Passe o caminho completo (de pc_find_files/pc_recent_files) ou um "
             "nome para abrir o melhor resultado. Não executa programas.",
             obj_schema({"path": {"type": "string"}}), tool_open_file),
        Tool("pc_hotkey", "Usando atalho de teclado no PC",
             "Envia um atalho de teclado para a janela ativa (copiar, colar, salvar, fechar aba, alternar janela etc.).",
             obj_schema({"shortcut": {"type": "string", "enum": sorted(HOTKEYS)},
                         "times": {"type": "integer", "description": "Quantas vezes (1 normalmente)"}}), tool_hotkey),
        Tool("pc_type_text", "Digitando no PC",
             "Digita um texto na janela/campo ativo do computador, como se fosse o teclado.",
             obj_schema({"text": {"type": "string"}}), tool_type_text),
        Tool("pc_clipboard_get", "Lendo a área de transferência do PC",
             "Lê o texto que está copiado (Ctrl+C) no computador.", obj_schema({}), tool_clipboard_get),
        Tool("pc_processes", "Vendo o que pesa no PC",
             "Lista os programas que mais usam memória ou CPU agora.",
             obj_schema({"sort": {"type": "string", "enum": ["memory", "cpu"]}}), tool_processes),
        Tool("pc_kill_process", "Encerrando programa no PC",
             "Encerra À FORÇA um programa travado (pode perder trabalho não salvo). Para fechar normalmente use "
             "pc_window. Exige confirmação do Breno (confirmed=true).",
             obj_schema({"name": {"type": "string", "description": "Nome do processo, ex.: chrome"},
                         "confirmed": {"type": "boolean"}}), tool_kill_process),
        Tool("pc_empty_recycle_bin", "Esvaziando a lixeira do PC",
             "Esvazia a lixeira (apaga de vez). Exige confirmação do Breno (confirmed=true).",
             obj_schema({"confirmed": {"type": "boolean"}}), tool_empty_recycle_bin),
        Tool("pc_play_music", "Tocando no PC",
             "Toca uma música/vídeo no computador: YouTube (abre e toca o primeiro resultado) ou Spotify (abre a busca).",
             obj_schema({"query": {"type": "string", "description": "Música, artista ou vídeo"},
                         "service": {"type": "string", "enum": ["youtube", "spotify"]}}), tool_play_music),
    ]
    from .screen import tool_screenshot  # noqa: PLC0415
    tools.append(Tool("pc_screenshot", "Olhando a tela do PC",
                      "Tira um print da tela (uso interno do celular para descrever a tela).",
                      obj_schema({}), tool_screenshot))
    if runtime is not None:
        tools += make_reminder_tools(runtime)
        routine = make_routine_tool(cfg, runtime)
        if routine:
            tools.append(routine)
    return tools

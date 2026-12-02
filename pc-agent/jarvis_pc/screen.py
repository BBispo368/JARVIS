"""Print da tela para o Jarvis descrever ("o que tem na minha tela?").

A ferramenta pc_screenshot devolve a imagem em base64; o celular a manda para a IA com a pergunta
e só a descrição em texto entra na conversa (por isso ela não aparece na lista para a IA).
"""
from __future__ import annotations

import base64
import io
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, Tuple

from .agent import SYSTEM, ToolError, run, which_first

MAX_SIDE = 1600


def _with_pillow() -> Tuple[bytes, Tuple[int, int]]:
    from PIL import ImageGrab  # noqa: PLC0415  (incluído no JarvisAgent.exe)
    img = ImageGrab.grab(all_screens=True).convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=70)
    return buf.getvalue(), img.size


def _with_system() -> bytes:
    out = Path(tempfile.gettempdir()) / "jarvis_screen.jpg"
    if SYSTEM == "Windows":
        ps = (
            "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
            "$b = [System.Windows.Forms.SystemInformation]::VirtualScreen; "
            "$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height; "
            "$g = [System.Drawing.Graphics]::FromImage($bmp); $g.CopyFromScreen($b.Left, $b.Top, 0, 0, $bmp.Size); "
            f"$s = [Math]::Min(1.0, {MAX_SIDE} / [Math]::Max($b.Width, $b.Height)); "
            "$w = [int]($b.Width * $s); $h = [int]($b.Height * $s); "
            "$small = New-Object System.Drawing.Bitmap $bmp, $w, $h; "
            f"$small.Save('{out}', [System.Drawing.Imaging.ImageFormat]::Jpeg)"
        )
        run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=30)
    elif SYSTEM == "Darwin":
        run(["screencapture", "-x", "-t", "jpg", str(out)])
    else:
        tool = which_first("grim", "gnome-screenshot", "import", "scrot")
        if tool is None:
            raise ToolError("instale grim, gnome-screenshot, imagemagick ou scrot para tirar print")
        args = {"grim": ["grim", str(out)], "gnome-screenshot": ["gnome-screenshot", "-f", str(out)],
                "import": ["import", "-window", "root", str(out)], "scrot": ["scrot", "-o", str(out)]}[tool]
        run(args, timeout=30)
    try:
        return out.read_bytes()
    finally:
        try:
            os.remove(out)
        except OSError:
            pass


def tool_screenshot(_: Dict[str, Any]) -> Dict[str, Any]:
    try:
        data, size = _with_pillow()
        note = f"Print da tela capturado ({size[0]}x{size[1]})."
    except ImportError:
        data = _with_system()
        note = "Print da tela capturado."
    if not data:
        raise ToolError("não consegui capturar a tela")
    return {"result": note, "image": base64.b64encode(data).decode("ascii"), "mime": "image/jpeg"}

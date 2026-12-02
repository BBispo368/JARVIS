"""Jarvis no PC: conversa por voz no próprio computador (janela do navegador + loop do Gemini aqui).

Abre pelo ícone da bandeja ("Falar com o Jarvis neste PC") ou pelo atalho global Ctrl+Alt+J.
A página usa o reconhecimento e a voz do próprio navegador (Edge/Chrome, pt-BR); este módulo faz
as chamadas ao Gemini e roda as ferramentas do PC diretamente.

Segurança: as rotas /ui só respondem a pedidos do próprio PC (127.0.0.1), com Host local
(contra DNS rebinding) e com um token da sessão num cabeçalho próprio (contra sites tentando
mandar comandos ao localhost).
"""
from __future__ import annotations

import json
import secrets
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime
from typing import Any, Dict, List, Optional

from . import agent
from .agent import ToolError

DEFAULT_MODEL = "gemini-3.8-flash"
FALLBACKS = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"]
API = "https://generativelanguage.googleapis.com/v1beta"
SCHEMA_KEYS = {"type", "description", "properties", "required", "enum", "items", "nullable", "format"}
HIDDEN_TOOLS = {"pc_screenshot"}
MAX_STEPS = 8
MAX_TURNS = 10

SYSTEM_PROMPT = (
    "Você é o Jarvis, assistente pessoal do Breno, falando com ele pelo computador. Responda sempre em "
    "português do Brasil, curto e direto (1 a 3 frases), pois a resposta será falada. Nunca use markdown, "
    "listas, emojis ou código. Tom inteligente, leal, com humor seco e leve ironia britânica; chame-o de "
    "'senhor' de vez em quando. Você tem ferramentas pc_ para agir neste computador: use-as quando ele pedir "
    "uma ação e confirme em uma frase. Antes de algo irreversível (desligar, reiniciar, encerrar programa à "
    "força, esvaziar a lixeira) pergunte se ele tem certeza e só então chame com confirmed=true."
)


def sanitize_schema(schema: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for key, value in schema.items():
        if key not in SCHEMA_KEYS:
            continue
        if key == "properties":
            out[key] = {k: sanitize_schema(v) for k, v in value.items()}
        elif key == "items" and isinstance(value, dict):
            out[key] = sanitize_schema(value)
        else:
            out[key] = value
    return out


def declarations(tools: Dict[str, Any]) -> List[Dict[str, Any]]:
    decls = []
    for t in list(tools.values()):
        if t.name in HIDDEN_TOOLS:
            continue
        d: Dict[str, Any] = {"name": t.name, "description": t.description}
        if (t.input_schema.get("properties") or {}):
            d["parameters"] = sanitize_schema(t.input_schema)
        decls.append(d)
    return decls


class GeminiError(Exception):
    def __init__(self, message: str, retry_other_model: bool = False):
        super().__init__(message)
        self.retry_other_model = retry_other_model


class DesktopChat:
    """Loop de ferramentas com o Gemini (generateContent), com histórico curto por sessão."""

    def __init__(self, runtime: Any, http_post=None):
        self.runtime = runtime
        self.turns: List[List[Dict[str, Any]]] = []
        self.lock = threading.Lock()
        self.send_thinking = True
        self._post = http_post or self._http_post

    @property
    def cfg(self) -> Dict[str, Any]:
        return self.runtime.cfg

    def _http_post(self, url: str, body: Dict[str, Any], key: str) -> Dict[str, Any]:
        req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read()).get("error", {})
            except ValueError:
                err = {}
            msg, status = str(err.get("message", "")), str(err.get("status", ""))
            if e.code == 400 and "thinking" in msg.lower():
                raise GeminiError("thinking", retry_other_model=False) from e
            if e.code in (429, 500, 503, 404) or status in ("RESOURCE_EXHAUSTED", "UNAVAILABLE"):
                raise GeminiError(f"Gemini indisponível agora ({e.code}).", retry_other_model=True) from e
            raise GeminiError(f"Erro do Gemini ({e.code}): {msg or status}") from e
        except urllib.error.URLError as e:
            raise GeminiError(f"Sem conexão com o Gemini: {e.reason}") from e

    def _generate(self, contents: List[Dict[str, Any]]) -> Dict[str, Any]:
        key = str(self.cfg.get("gemini_api_key", "")).strip()
        if not key:
            raise GeminiError("Falta a chave do Gemini: clique em Ajustes nesta janela e cole a chave.")
        primary = str(self.cfg.get("gemini_model") or DEFAULT_MODEL)
        system = SYSTEM_PROMPT + f"\n\nData e hora atuais: {datetime.now().strftime('%d/%m/%Y %H:%M')}."
        last: Optional[GeminiError] = None
        for model in list(dict.fromkeys([primary] + FALLBACKS)):
            body: Dict[str, Any] = {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": contents,
                "tools": [{"functionDeclarations": declarations(self.runtime.tools)}],
                "generationConfig": {"maxOutputTokens": 2048},
            }
            if self.send_thinking:
                body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": "low"}
            try:
                return self._post(f"{API}/models/{model}:generateContent", body, key)
            except GeminiError as e:
                if str(e) == "thinking":
                    self.send_thinking = False
                    return self._generate(contents)
                last = e
                if not e.retry_other_model:
                    raise
        raise last or GeminiError("Gemini indisponível.")

    def _run_tool(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        tool = self.runtime.tools.get(name)
        if tool is None or name in HIDDEN_TOOLS:
            return {"error": f"ferramenta desconhecida: {name}"}
        try:
            result = tool.handler(args or {})
            if isinstance(result, dict):
                result = result.get("result", "")
            return {"result": str(result)}
        except ToolError as e:
            return {"error": str(e)}
        except Exception as e:  # noqa: BLE001
            return {"error": f"{type(e).__name__}: {e}"}

    def ask(self, text: str) -> Dict[str, Any]:
        with self.lock:
            turn: List[Dict[str, Any]] = [{"role": "user", "parts": [{"text": text}]}]
            history = [c for t in self.turns[-MAX_TURNS:] for c in t]
            used: List[str] = []
            for _ in range(MAX_STEPS):
                data = self._generate(history + turn)
                cand = (data.get("candidates") or [{}])[0]
                content = cand.get("content") or {"role": "model", "parts": []}
                content.setdefault("role", "model")
                parts = content.get("parts") or []
                calls = [p["functionCall"] for p in parts if "functionCall" in p]
                if not calls:
                    reply = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
                    if not reply:
                        reason = cand.get("finishReason") or (data.get("promptFeedback") or {}).get("blockReason")
                        reply = "Receio que isso eu não possa responder, senhor." if reason else "Fiquei sem palavras, senhor."
                    turn.append({"role": "model", "parts": [{"text": reply}]})
                    self.turns.append(turn)
                    return {"reply": reply, "tools": used}
                turn.append(content)  # volta como veio (com as thoughtSignature)
                responses = []
                for call in calls:
                    used.append(call.get("name", ""))
                    fr: Dict[str, Any] = {"name": call.get("name", ""), "response": self._run_tool(call.get("name", ""), call.get("args") or {})}
                    if call.get("id"):
                        fr["id"] = call["id"]
                    responses.append({"functionResponse": fr})
                turn.append({"role": "user", "parts": responses})
            reply = "Desisti depois de etapas demais, senhor."
            turn.append({"role": "model", "parts": [{"text": reply}]})
            self.turns.append(turn)
            return {"reply": reply, "tools": used}

    def reset(self) -> None:
        with self.lock:
            self.turns = []


class DesktopUI:
    def __init__(self, runtime: Any):
        self.runtime = runtime
        self.token = secrets.token_urlsafe(24)
        self.chat = DesktopChat(runtime)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.runtime.port}/ui"

    def _local(self, h: Any) -> bool:
        host = (h.headers.get("Host") or "").split(":")[0].strip("[]").lower()
        return h.client_address[0] in ("127.0.0.1", "::1") and host in ("127.0.0.1", "localhost", "::1")

    def handle(self, h: Any, method: str, path: str) -> bool:
        if not path.startswith("/ui"):
            return False
        if not self._local(h):
            h.send_json(403, {"ok": False, "error": "a interface do Jarvis só abre no próprio PC"})
            return True
        route = path.split("?")[0]
        if method == "GET" and route in ("/ui", "/ui/"):
            html = PAGE.replace("__TOKEN__", self.token)
            h.send_bytes(200, html.encode("utf-8"), "text/html; charset=utf-8")
            return True
        if h.headers.get("X-Jarvis-UI") != self.token:
            h.send_json(403, {"ok": False, "error": "token da interface inválido"})
            return True
        if method == "GET" and route == "/ui/status":
            h.send_json(200, {"ok": True, "has_key": bool(str(self.runtime.cfg.get("gemini_api_key", "")).strip()),
                              "model": self.runtime.cfg.get("gemini_model") or DEFAULT_MODEL,
                              "tools": len(self.runtime.tools)})
            return True
        body = h.read_json() if method == "POST" else {}
        if body is None:
            return True
        if method == "POST" and route == "/ui/chat":
            text = str(body.get("text", "")).strip()
            if not text:
                h.send_json(400, {"ok": False, "error": "texto vazio"})
                return True
            try:
                h.send_json(200, {"ok": True, **self.chat.ask(text)})
            except GeminiError as e:
                h.send_json(200, {"ok": False, "error": str(e)})
            return True
        if method == "POST" and route == "/ui/reset":
            self.chat.reset()
            h.send_json(200, {"ok": True})
            return True
        if method == "POST" and route == "/ui/config":
            for k in ("gemini_api_key", "gemini_model"):
                if k in body:
                    self.runtime.cfg[k] = str(body[k]).strip()
            _save_config(self.runtime)
            h.send_json(200, {"ok": True})
            return True
        h.send_json(404, {"ok": False, "error": "rota inexistente"})
        return True

    def open(self, listen: bool = True) -> None:
        url = self.url + ("?listen=1" if listen else "")
        edge = shutil.which("msedge") or _edge_path()
        if edge:
            # Janela "de app", sem barra de endereço.
            subprocess.Popen([edge, f"--app={url}", "--window-size=460,760"], creationflags=agent.NO_WINDOW)
        else:
            webbrowser.open(url)


def _edge_path() -> Optional[str]:
    if agent.SYSTEM != "Windows":
        return None
    import os  # noqa: PLC0415
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        if base:
            p = os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")
            if os.path.exists(p):
                return p
    return None


def _save_config(runtime: Any) -> None:
    try:
        runtime.config_path.write_text(json.dumps(runtime.cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as e:
        print(f"[jarvis] Não consegui salvar o config: {e}")


def _hotkey_loop(ui: DesktopUI) -> None:
    """Ctrl+Alt+J em qualquer lugar do Windows abre o Jarvis no PC."""
    import ctypes  # noqa: PLC0415
    from ctypes import wintypes  # noqa: PLC0415
    user32 = ctypes.windll.user32
    MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, WM_HOTKEY = 0x1, 0x2, 0x4000, 0x0312
    if not user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, ord("J")):
        print("[jarvis] Atalho Ctrl+Alt+J já está em uso por outro programa.")
        return
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
        if msg.message == WM_HOTKEY:
            ui.open()


def register(runtime: Any) -> None:
    ui = DesktopUI(runtime)
    runtime.public_routes.append(ui.handle)
    runtime.open_desktop_ui = ui.open
    runtime.desktop = ui
    if agent.SYSTEM == "Windows":
        threading.Thread(target=_hotkey_loop, args=(ui,), daemon=True, name="jarvis-hotkey").start()


PAGE = r"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>J.A.R.V.I.S.</title>
<style>
:root{--bg:#05080f;--surface:#0d1422;--cyan:#00e5ff;--soft:#26c6da;--amber:#ffb300;--purple:#b388ff;--text:#e3f2f7;--muted:#7f95a8;--err:#ff6e6e}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 "Segoe UI",system-ui,sans-serif;height:100vh;display:flex;flex-direction:column}
header{display:flex;align-items:center;justify-content:center;position:relative;padding:14px 16px 4px}
h1{margin:0;font-weight:300;letter-spacing:8px;color:var(--cyan);font-size:22px}
#gear{position:absolute;right:14px;background:none;border:0;color:var(--muted);cursor:pointer;font-size:13px}
#chat{flex:1;overflow-y:auto;padding:12px 16px;display:flex;flex-direction:column;gap:8px}
.b{max-width:85%;padding:9px 13px;border-radius:16px;white-space:pre-wrap}.u{align-self:flex-end;background:#0f3a47;border-bottom-right-radius:4px}
.j{align-self:flex-start;background:#151d2e;border-bottom-left-radius:4px}.t{font-size:11px;color:var(--muted);margin-top:3px}
#status{text-align:center;color:var(--soft);font-size:13px;min-height:20px;padding:0 16px}#err{color:var(--err);text-align:center;font-size:13px;padding:0 16px}
#orbwrap{display:flex;justify-content:center;padding:8px}
#orb{width:120px;height:120px;border-radius:50%;cursor:pointer;border:0;background:radial-gradient(circle at 40% 35%,#fff 0%,var(--c,#26c6da) 35%,rgba(0,0,0,.6) 100%);box-shadow:0 0 40px var(--c,#26c6da);transition:transform .15s,box-shadow .3s}
#orb.listen{--c:var(--cyan);animation:pulse 1s infinite}#orb.think{--c:var(--amber);animation:pulse .6s infinite}#orb.speak{--c:var(--purple);animation:pulse 1.2s infinite}
@keyframes pulse{50%{transform:scale(1.06)}}
form{display:flex;gap:8px;padding:8px 16px}input[type=text],input[type=password]{flex:1;background:var(--surface);border:1px solid #23314a;border-radius:10px;color:var(--text);padding:9px 11px;font:inherit}
button.s{background:var(--cyan);color:var(--bg);border:0;border-radius:10px;padding:0 14px;font-weight:600;cursor:pointer}
footer{display:flex;justify-content:center;gap:14px;align-items:center;padding:6px 0 12px;color:var(--muted);font-size:13px}
#cfg{display:none;padding:10px 16px;background:var(--surface);margin:0 16px;border-radius:12px}#cfg form{padding:4px 0}#cfg p{color:var(--muted);font-size:13px;margin:4px 0 8px}
a{color:var(--cyan)}
</style></head><body>
<header><h1>J.A.R.V.I.S.</h1><button id="gear">Ajustes</button></header>
<div id="cfg"><p>Chave grátis do Gemini: <a href="https://aistudio.google.com/apikey" target="_blank">aistudio.google.com/apikey</a> (a mesma do celular serve).</p>
<form id="cfgf"><input id="key" type="password" placeholder="Chave do Gemini"><button class="s">Salvar</button></form>
<form id="modelf"><input id="model" type="text" placeholder="Modelo (ex.: gemini-3.8-flash)"><button class="s">Salvar</button></form></div>
<div id="chat"></div><div id="status">Toque no orb ou digite</div><div id="err"></div>
<div id="orbwrap"><button id="orb" title="Falar"></button></div>
<form id="f"><input id="txt" type="text" placeholder="Escreva para o Jarvis…" autocomplete="off"><button class="s">Enviar</button></form>
<footer><label><input type="checkbox" id="conv" checked> Modo conversa</label><a href="#" id="reset">Nova conversa</a></footer>
<script>
const T="__TOKEN__",H={"Content-Type":"application/json","X-Jarvis-UI":T};
const $=id=>document.getElementById(id),chat=$("chat"),orb=$("orb"),st=$("status"),er=$("err");
const SR=window.SpeechRecognition||window.webkitSpeechRecognition;let rec=null,state="idle",voice=null;
function setState(s,msg){state=s;orb.className={listen:"listen",think:"think",speak:"speak"}[s]||"";st.textContent=msg||{idle:"Toque no orb ou digite",listen:"Ouvindo…",think:"Pensando…",speak:"Falando… (toque para interromper)"}[s]}
function bubble(cls,text,tools){const d=document.createElement("div");d.className="b "+cls;d.textContent=text;if(tools&&tools.length){const t=document.createElement("div");t.className="t";t.textContent="usou: "+tools.join(", ");d.appendChild(t)}chat.appendChild(d);chat.scrollTop=chat.scrollHeight}
function pickVoice(){const vs=speechSynthesis.getVoices().filter(v=>v.lang.replace("_","-").toLowerCase().startsWith("pt-br"));voice=vs.find(v=>/natural|online/i.test(v.name))||vs[0]||null}
speechSynthesis.onvoiceschanged=pickVoice;pickVoice();
function speak(text){return new Promise(res=>{const clean=text.replace(/[*#`_]/g,"");const u=new SpeechSynthesisUtterance(clean);u.lang="pt-BR";if(voice)u.voice=voice;u.onend=u.onerror=()=>res();setState("speak");speechSynthesis.speak(u)})}
async function send(text){er.textContent="";bubble("u",text);setState("think");
 try{const r=await fetch("/ui/chat",{method:"POST",headers:H,body:JSON.stringify({text})});const j=await r.json();
  if(!j.ok){er.textContent=j.error||"erro";setState("idle");if(/chave/i.test(j.error||""))$("cfg").style.display="block";return}
  bubble("j",j.reply,j.tools);await speak(j.reply);if(state==="speak"){setState("idle");if($("conv").checked)listen(true)}}
 catch(e){er.textContent="O agente do Jarvis não respondeu.";setState("idle")}}
function listen(auto){if(!SR){er.textContent="Este navegador não tem reconhecimento de voz: use o Edge ou o Chrome, ou digite.";return}
 rec=new SR();rec.lang="pt-BR";rec.interimResults=true;rec.maxAlternatives=1;let final="";
 rec.onresult=e=>{let interim="";for(const r of e.results){if(r.isFinal)final+=r[0].transcript;else interim+=r[0].transcript}st.textContent=final||interim||"Ouvindo…"};
 rec.onerror=e=>{if(e.error!=="no-speech"&&e.error!=="aborted")er.textContent="Microfone: "+e.error;};
 rec.onend=()=>{rec=null;if(final.trim())send(final.trim());else if(state==="listen")setState("idle")};
 setState("listen");rec.start()}
orb.onclick=()=>{if(state==="listen"&&rec){rec.abort();setState("idle")}else if(state==="speak"){speechSynthesis.cancel();setState("idle");listen()}else if(state==="idle")listen()};
$("f").onsubmit=e=>{e.preventDefault();const v=$("txt").value.trim();if(v&&state!=="think"){$("txt").value="";speechSynthesis.cancel();send(v)}};
$("gear").onclick=()=>{const c=$("cfg");c.style.display=c.style.display==="block"?"none":"block"};
async function cfg(body){await fetch("/ui/config",{method:"POST",headers:H,body:JSON.stringify(body)});er.textContent="";st.textContent="Ajustes salvos.";status()}
$("cfgf").onsubmit=e=>{e.preventDefault();if($("key").value.trim())cfg({gemini_api_key:$("key").value.trim()});$("key").value=""};
$("modelf").onsubmit=e=>{e.preventDefault();cfg({gemini_model:$("model").value.trim()})};
$("reset").onclick=async e=>{e.preventDefault();await fetch("/ui/reset",{method:"POST",headers:H,body:"{}"});chat.innerHTML="";setState("idle")};
async function status(){try{const j=await (await fetch("/ui/status",{headers:H})).json();$("model").placeholder="Modelo atual: "+j.model;
 if(!j.has_key){$("cfg").style.display="block";er.textContent="Cole a chave do Gemini em Ajustes para começar."}else $("cfg").style.display="none"}catch(e){}}
status();if(new URLSearchParams(location.search).get("listen")==="1")setTimeout(()=>listen(),400);
</script></body></html>"""

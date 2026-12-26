#!/usr/bin/env python3
"""The assistant's brain service: one Claude Code session, reached over a private unix socket.

Client lines (JSON): {"op":"ask","text":..,"source":"typed|heard|self","desktop":..}  {"op":"onay","id":..,"kabul":bool}
{"op":"cevap","id":..,"metin":..}  {"op":"dur"}  {"op":"yeni"}  {"op":"durum"}
Service lines: {"t":"ilerleme"|"onay"|"soru"|"son", ...}. One request runs at a time.
"""
import json
import os
import queue
import re
import select
import signal
import socket
import subprocess
import sys
import threading
import time
import uuid
from contextlib import suppress
from pathlib import Path
import hatirlatici
import hizli
from ortak import keyboard_timeout, now, store, write_line

HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("ASISTAN_EV") or HERE / "ev")
RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
SOCKET = RUNTIME / "corridor-asistan.sock"
STATE = HOME / ".oturum.json"
ENGINE = os.environ.get("ASISTAN_MOTOR", "yerel")      # "yerel": Qwen on ev-sunucu; "claude": only for development and comparison
MODEL = os.environ.get("ASISTAN_MODEL", "sonnet") if ENGINE == "claude" else "Qwen4-35B"
TURNS, AGE = 60, 8 * 3600            # then a fresh session starts; lasting facts live in hafiza.md
SILENCE, WRITE_TIMEOUT = 150, 3
SECRETS = re.compile(r"\.ssh/|\.credentials|auth\.json|\.gnupg|backup\.pass|assistant\.token|\.key\b|Login Data|Cookies\b|keyrings|/etc/shadow", re.I)
NAMES = {"Bash": "İş yapılıyor", "Read": "Dosya okunuyor", "Write": "Dosya yazılıyor", "Edit": "Dosya düzenleniyor", "Glob": "Dosya aranıyor",
         "Grep": "Metin aranıyor", "WebSearch": "Webde aranıyor", "WebFetch": "Sayfa okunuyor", "durum": "Masaüstüne bakılıyor", "ekran": "Ekrana bakılıyor",
         "fare": "Fare kullanılıyor", "klavye": "Yazılıyor", "pencere": "Pencere düzenleniyor", "masaustu": "Masaüstü değiştiriliyor", "ac": "Açılıyor",
         "sayfa": "Tarayıcı kullanılıyor", "arayuz": "Uygulama kullanılıyor", "kamera": "Kameraya bakılıyor", "kapi": "Kapı işlemi", "pano": "Pano kullanılıyor",
         "zorin": "Zorin'de çalışılıyor", "windows": "Windows'ta çalışılıyor", "kisayol": "Kısayol", "bekle": "Değişiklik bekleniyor", "sunucu": "Sunucuya bakılıyor", "duzen": "Pencere düzeni", "hatirlat": "Hatırlatma"}


def printable(text, limit):
    text = "".join(c if c.isprintable() or c == "\n" else " " for c in str(text)).strip()
    return text if len(text) <= limit else text[:limit - 1] + "…"


def spoken(text):
    """Models like markdown; the panel and the voice do not."""
    text = re.sub(r"```\w*\n?|```", "", text)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", text)
    text = re.sub(r"\*\*|__|`", "", text)
    text = re.sub(r"(?m)^\s*(?:#{1,6}\s+|[-*•]\s+)", "", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)
    return re.sub(r"\n{2,}", "\n", re.sub(r"[ \t]+", " ", text)).strip()


def describe(tool, data, code=False):
    """One short line for the panel. code: also the command itself, only for telling where work broke off."""
    name = tool.rsplit("__", 1)[-1]
    if name in ("sayfa", "tikla", "goster", "arayuz"):
        kind, what = data.get("eylem") or name, str(data.get("oge") or data.get("alan") or data.get("ad") or "")
        what = " ".join(re.sub(r"[\u2190-\u2bff\ufe0f\U0001F000-\U0001FAFF]", " ", what).split()) or what          # signs on buttons are mostly not in the panel's font
        if kind == "yaz" or name == "arayuz" and data.get("metin"):
            return printable(f"Yaz: {what} = “{data.get('yazi') or data.get('metin') or ''}”", 140).replace("\n", " ")
        if what:
            return printable(f"{'Göster' if name == 'goster' else 'Bas'}: {what}", 140).replace("\n", " ")
    if name == "Bash" or data.get("eylem") == "komut" or name == "sunucu":      # what it is for, never the code
        return printable(data.get("description") or code and (data.get("command") or data.get("komut")) or NAMES.get(name, name), 140).replace("\n", " ")
    detail = data.get("file_path") or data.get("query") or data.get("url") or (data.get("ne") if name not in ("zorin", "windows") else None) \
        or " ".join(str(data[k]) for k in ("eylem", "ne", "ad", "metin", "numara", "komut", "oge", "yazi") if k in data)
    return printable(NAMES.get(name, name) + (f" · {detail}" if detail else ""), 140).replace("\n", " ")


def step_words(tool, data):
    """While it works the card says in plain words where it is, not which command it gave."""
    name = tool.rsplit("__", 1)[-1]
    if name == "ac" and data.get("ne"):
        return printable(f"Açılıyor · {data['ne']}", 60).replace("\n", " ")
    return NAMES.get(name, "İş yapılıyor")


def spoken_question(tool, data):
    """What is asked aloud when the user spoke: one short question, not the command and not the rule behind it."""
    name, op, why = tool.rsplit("__", 1)[-1], data.get("eylem"), str(data.get("neden") or "")
    if name == "kapi" and op == "kapat":
        return {"windows": "Windows'u kapatayım mı?", "zorin": "Zorin'i kapatayım mı?"}.get(data.get("ad"), "Kapatayım mı?")
    if name == "pencere":
        return "Bütün pencereleri kapatayım mı?" if op == "hepsini_kapat" else "Bu pencereyi de kapatayım mı?" if "ikinci" in why else "Bu pencereyi kapatayım mı?"
    if name in ("tikla", "sayfa", "arayuz") and (what := data.get("oge") or (data.get("ad") if op == "bas" else "")):
        return f"“{printable(what, 50)}” düğmesine basayım mı?"
    if name in ("windows", "zorin") and op == "kapat" and data.get("pencere"):
        return f"{printable(data['pencere'], 40)} kapansın mı?"
    if op == "komut" or name == "sunucu":                   # code is for the eyes: the card shows it
        return {"zorin": "Zorin'de bir komut çalıştırayım mı?", "windows": "Windows'ta bir komut çalıştırayım mı?"}.get(name, "Sunucuda bir komut çalıştırayım mı?")
    if data.get("enter"):
        return "Yazdım. Göndereyim mi?"
    if name == "Bash" and (lost := re.search(r"SİLİNECEK (\d+) dosya", why)):
        return f"{lost[1]} dosya silinecek. Sileyim mi?"
    if name == "Bash":
        return f"{printable(data.get('description') or 'Bir komut', 80)}: bunu çalıştırayım mı?"
    return f"{describe(tool, data)}. Yapayım mı?"


def forbidden(tool, data):
    return bool(tool == "Bash" and SECRETS.search(str(data.get("command", ""))))


class Session:
    """A running `claude -p` process that keeps its conversation; restarted and resumed when it dies."""

    def __init__(self, command=None):
        self.command = command
        self.proc = self.group = None
        self.lines = queue.Queue()
        self.writing = threading.Lock()
        self.number = 0
        self.state = {}
        self.started = now()
        try:
            with STATE.open("rb") as f:
                state = json.loads(f.read(4096))
            if (isinstance(state, dict) and isinstance(state.get("id"), str)
                    and type(state.get("turns")) is int and 0 <= state["turns"] < TURNS
                    and type(state.get("start")) in (float, int) and 0 <= (age := time.time() - state["start"]) < AGE):
                self.state = state
                self.started -= age
        except (OSError, ValueError, RecursionError, OverflowError):
            pass

    def argv(self):
        if ENGINE != "claude":
            return [sys.executable, "-B", str(HERE / "yerel_beyin.py")] + (["--devam"] if self.state.get("id") else [])
        servers = {"mcpServers": {"masaustu": {"command": "/usr/bin/python3", "args": ["-B", str(HERE / "masaustu_mcp.py")]}}}
        argv = ["claude", "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                "--permission-prompt-tool", "stdio", "--setting-sources", "", "--settings", str(HERE / "ayar.json"),
                "--strict-mcp-config", "--mcp-config", json.dumps(servers), "--model", MODEL, "--effort", "medium",
                "--tools", "Bash,Read,Write,Edit,Glob,Grep,WebSearch,WebFetch,AskUserQuestion,TodoWrite",
                "--append-system-prompt-file", str(HERE / "sistem.md")]
        return argv + (["--resume", self.state["id"]] if self.state.get("id") else [])

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self):
        if self.state.get("turns", 0) >= TURNS or now() - self.started >= AGE:
            self.stop()
            self.state = {}
            self.started = now()
        if self.alive():
            return
        self.stop()
        keep = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE_CODE") and k not in ("CLAUDECODE", "LD_PRELOAD")}
        keep["CLAUDE_CONFIG_DIR"] = str(Path.home() / ".claude")
        try:
            log = open(HOME / ".claude-hata.log", "wb")
        except OSError:
            log = open(os.devnull, "wb")
        with log:
            self.proc = subprocess.Popen(self.command or self.argv(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
                                         cwd=HOME, env=keep, start_new_session=True)
            self.group = self.proc.pid
        self.lines = queue.Queue(128)
        threading.Thread(target=self.read, args=(self.proc, self.lines), daemon=True).start()
        self.control("initialize")

    @staticmethod
    def read(proc, lines):
        data = bytearray()
        last = None
        try:
            # Never hold the buffered reader's lock waiting for a newline. stop() must be able to close it.
            while not proc.stdout.closed:
                if not select.select([proc.stdout], [], [], .25)[0]:
                    continue
                chunk = proc.stdout.read1(65536)
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > 2_000_000:
                    last = dict(type="overflow")
                    break
                if b"\n" not in chunk:
                    continue
                while (i := data.find(b"\n")) >= 0:
                    line = data[:i]
                    del data[:i + 1]
                    try:
                        event = json.loads(line)
                    except (ValueError, RecursionError):
                        continue
                    if isinstance(event, dict):
                        lines.put(event, timeout=.5)
        except queue.Full:
            last = dict(type="overflow")
        except (ValueError, OSError):
            pass
        finally:
            if lines.full():
                with suppress(queue.Empty):
                    lines.get_nowait()
            lines.put_nowait(last)

    def send(self, value, proc=None):
        with self.writing:
            write_line((proc or self.proc).stdin, json.dumps(value, ensure_ascii=False).encode() + b"\n", now() + WRITE_TIMEOUT)

    def control(self, subtype):
        self.number += 1
        self.send({"type": "control_request", "request_id": f"a{self.number}", "request": {"subtype": subtype}})

    def answer(self, request, response, proc):
        self.send({"type": "control_response", "response": {"subtype": "success", "request_id": request, "response": response}}, proc)

    def stop(self):
        proc, self.proc = self.proc, None
        group, self.group = self.group, None
        if proc is None:
            return
        # A dead parent can leave the tool server holding a pipe open.
        if group:
            with suppress(ProcessLookupError):
                os.killpg(group, signal.SIGTERM)
            with suppress(subprocess.TimeoutExpired):
                proc.wait(1)
            with suppress(ProcessLookupError):
                os.killpg(group, signal.SIGKILL)
            with suppress(subprocess.TimeoutExpired):
                proc.wait(1)
        with suppress(OSError):
            proc.stdin.close()
        proc.stdout.close()

    def forget(self):
        self.stop()
        self.state = {}
        self.started = now()
        STATE.unlink(missing_ok=True)
        (STATE.parent / "konusma.json").unlink(missing_ok=True)     # "forget" also means: not left on disk

    def remember(self, session):
        self.state = {"id": session, "start": self.state.get("start") or time.time(), "turns": self.state.get("turns", 0) + 1}
        store(STATE, json.dumps(self.state))


class Request:
    """One question from one client."""

    def __init__(self, session, client):
        self.session, self.client = session, client
        self.title = "başka bir istek"
        self.cancelled = threading.Event()
        self.replies = {}
        self.pending = set()
        self.wake = threading.Condition()

    def tell(self, kind, **fields):
        self.client(dict(t=kind, **fields))

    def wait(self, kind, key, fields, seconds):
        """Send a question to the client and wait for its answer; None when cancelled or too late."""
        end = now() + seconds
        with self.wake:
            self.pending.add(key)
            try:
                self.tell(kind, id=key, **fields)
                while key not in self.replies:
                    if self.cancelled.is_set() or now() >= end:
                        return None
                    self.wake.wait(.2)
                return self.replies.pop(key)
            finally:
                self.pending.discard(key)

    def reply(self, key, value):
        with self.wake:
            if key not in self.pending:
                return
            self.replies[key] = value
            self.wake.notify_all()

    def permission(self, request, tool, data):
        """Runs beside the reader, because a person may take a minute to answer."""
        if tool == "AskUserQuestion":
            answers = {}
            for item in data.get("questions", []):
                options = [o.get("label", "") for o in item.get("options", [])]
                text = printable(item.get("question", ""), 400) + (" (" + " / ".join(options) + ")" if options else "")
                answer = self.wait("soru", f"{request}-{len(answers)}", {"metin": text}, 90)
                if answer is None:
                    return {"behavior": "deny", "message": "Kullanıcı cevap vermedi. Geri alınamayan adımı yapma; durumu kısaca söyle ve bitir."}
                answers[item["question"]] = str(answer)
            return {"behavior": "allow", "updatedInput": dict(data, answers=answers)}
        if forbidden(tool, data):
            return {"behavior": "deny", "message": "Parola ve anahtar dosyalarına erişim kapalı."}
        detail = {"islem": describe(tool, data), "ayrinti": printable((data.get("neden", "") + "\n\n" if data.get("neden") else "") + (data.get("command") or json.dumps({k: v for k, v in data.items() if k != "neden"}, ensure_ascii=False)), 1500)}
        detail["soru"] = spoken_question(tool, data)
        if self.wait("onay", request, detail, 90) is True:
            return {"behavior": "allow", "updatedInput": data}
        return {"behavior": "deny", "message": "Kullanıcı onaylamadı. Bunu başka yoldan yapmaya çalışma; onaysız ne yapılabildiğini söyle."}

    def run(self, text, source, desktop, seconds=1500):
        session, self.steps = self.session, []
        for attempt in (1, 2):
            fresh = not session.alive()
            try:
                session.start()
                if getattr(self, "undo_proc", session.proc) is not session.proc:
                    return dict(durum="error", mesaj="Oturum değişti. Bu işlemi geri almadım.", sonuc=None)
                hint = {"heard": "sesle söylendi, yanlış duyulmuş olabilir", "heard_loud": "sesle söylendi, yanlış duyulmuş olabilir, arkada başka ses var", "self": "kendi gözlemin, kullanıcı bir şey istemedi"}.get(source, "yazıldı")
                session.send({"type": "user", "message": {"role": "user", "content": [{"type": "text", "text":
                    f"[{time.strftime('%d.%m.%Y %A %H:%M')} · {hint} · görünen: {desktop}]\n{text}"}]}})
            except (OSError, FileNotFoundError):
                session.stop()
                continue
            result = self.follow(seconds)
            if result is not None:
                return result
            if self.steps:                                # it had begun to act: doing all of it again could do a thing twice
                session.stop()
                done = "; ".join(self.steps[-6:])
                return dict(durum="error", mesaj=printable(f"Beynim iş ortasında kapandı, baştan yapmadım. Başladığım adımlar: {done}. Devam etmemi istersen önce bunların sonucuna bakarım.", 600), sonuc=None)
            if not fresh or session.state.get("id"):      # a dead or unknown old session: once more from a clean start
                session.stop()
                session.state = {}
                session.started = now()
                continue
            break
        return dict(durum="error", mesaj="Asistanın beyni başlamadı.", sonuc=None)

    def follow(self, seconds):
        session, end, asked = self.session, now() + seconds, False
        deadline = now() + SILENCE
        stage, since, told = "Asistanın beyni başlıyor", time.monotonic(), time.monotonic()
        while True:
            if self.cancelled.is_set() and not asked:
                asked = True
                try:
                    session.control("interrupt")
                except OSError:
                    session.stop()
                    return dict(durum="cancelled", mesaj="Durduruldu.", sonuc=None)
                end = now() + 8
            elif asked and now() >= end:
                session.stop()
                return dict(durum="cancelled", mesaj="Durduruldu.", sonuc=None)
            elif not asked and (now() >= end or now() >= deadline and not self.pending):
                session.stop()
                detail = " Sonucu bilinmiyor, işlemi tekrarlamadım." if self.steps else ""
                return dict(durum="error", mesaj=f"{stage} aşamasında süre doldu.{detail}", sonuc=None)
            try:
                event = session.lines.get(timeout=.15)
            except queue.Empty:
                if time.monotonic() - told > 10:            # silence always says where it is waiting
                    told = time.monotonic()
                    self.tell("ilerleme", metin=f"{stage} · {told - since:.0f} sn")
                continue
            if event is None:
                session.stop()
                return dict(durum="cancelled", mesaj="Durduruldu.", sonuc=None) if asked else None
            kind = event.get("type")
            if kind == "overflow":
                session.stop()
                return dict(durum="error", mesaj="Asistandan çok fazla veri geldi. İşin sonucu bilinmiyor.", sonuc=None)
            if kind in ("asama", "assistant", "control_request", "adim_sonu"):
                told = since = time.monotonic()
                # The command's own time starts after the person answers.
                deadline = max(deadline, now() + SILENCE) + 90 if kind == "control_request" else now() + SILENCE
            if kind == "asama":
                stage = event["ne"]
            if kind == "adim_sonu":                         # the panel ticks a step off only when it is known how it went
                self.tell("ilerleme", metin="", tur="son", oldu=event.get("oldu") is True)
                stage = "Düşünüyor…"
            if kind == "control_request" and event["request"].get("subtype") == "can_use_tool":
                request, body = event["request_id"], event["request"]
                threading.Thread(target=self.settle, args=(request, body, session.proc), daemon=True).start()
            elif kind == "assistant" and not event.get("parent_tool_use_id"):
                for block in event["message"].get("content", []):
                    if block.get("type") == "tool_use" and block["name"] not in ("TodoWrite", "AskUserQuestion"):
                        name = block["name"].rsplit("__", 1)[-1]
                        if name in ("zorin", "windows", "kapi", "sunucu", "bekle"):
                            deadline = max(deadline, now() + 420)
                        elif name == "klavye":
                            deadline = max(deadline, now() + keyboard_timeout(block.get("input") or {}) + 15)
                        elif name == "Bash" and type(block.get("sure")) is int:
                            deadline = max(deadline, now() + min(600, block["sure"]) + 15)
                        self.steps.append(describe(block["name"], block.get("input") or {}, True))
                        del self.steps[:-6]
                        stage = step_words(block["name"], block.get("input") or {})
                        self.tell("ilerleme", metin=stage, tur="adim")
                    elif block.get("type") == "text" and block["text"].strip():
                        self.tell("ilerleme", metin=printable(block["text"], 140).replace("\n", " "))
            elif kind == "result":
                warning = ""
                if event.get("session_id"):
                    try:
                        session.remember(event["session_id"])
                    except OSError:
                        warning = " Oturum kaydedilemedi."
                if asked:
                    return dict(durum="cancelled", mesaj="Durduruldu.", sonuc=None)
                if event.get("restart") is True:
                    session.stop()
                extra = dict(fis=printable(event.get("fis") or "", 900), geri=event.get("geri") is True) if "fis" in event else {}
                if event.get("veda") is True:
                    extra["veda"] = True
                if event.get("neden"):
                    extra["neden"] = printable(event["neden"], 2500)
                if event.get("is_error"):
                    if "No conversation found" in json.dumps(event):
                        return None
                    return dict(durum="error", mesaj=printable(event.get("result") or event.get("subtype"), 500), sonuc=None, **extra)
                if warning:
                    extra["fis"] = (warning.strip() + "\n" + extra.get("fis", "")).strip()
                answer = event.get("result")
                if not isinstance(answer, str) or not answer.strip() or event.get("subtype") == "interrupted":
                    return dict(durum="error", mesaj="Asistandan tamamlanmış bir yanıt gelmedi. İşin sonucu bilinmiyor.", sonuc=None, **extra)
                return dict(durum="done", mesaj="Tamam" + warning, sonuc=printable(answer if "\n1. Ne anladım" in answer else spoken(answer) or answer, 4000), **extra)

    def settle(self, request, body, proc):
        try:
            response = self.permission(request, body.get("tool_name", ""), body.get("input") or {})
            if proc is not self.session.proc or self.cancelled.is_set():
                return
            self.session.answer(request, response, proc)
        except (OSError, AttributeError, ValueError):
            pass


class Service:
    def __init__(self, session):
        self.session = session
        self.busy = threading.Lock()
        self.undo_id = self.undo_proc = None
        self.current = None

    def serve(self, conn):
        write = threading.Lock()

        def client(value):
            with write:
                conn.sendall(json.dumps(value, ensure_ascii=False).encode() + b"\n")

        mine = None
        asked = False

        def orders():
            data = bytearray()
            while len(data) < 65536:
                try:
                    chunk = conn.recv(min(4096, 65536 - len(data)))
                except TimeoutError:
                    if not data and mine and mine is self.current:
                        continue
                    return
                if not chunk:
                    return
                data.extend(chunk)
                while (end := data.find(b"\n")) >= 0:
                    yield data[:end]
                    del data[:end + 1]

        try:
            with conn:
                conn.settimeout(5)
                for line in orders():
                    try:
                        order = json.loads(line)
                        op = order.get("op")
                    except (ValueError, AttributeError, RecursionError):
                        break
                    if op == "ask" and isinstance(order.get("text"), str) and order["text"].strip():
                        asked = True
                        if self.current or not self.busy.acquire(blocking=False):
                            title = getattr(self.current, "title", "başka bir istek")
                            steps = hizli.read(order["text"]) if "geri_id" not in order else None
                            if steps and steps[0][0] in ("saat", "pil"):
                                answer = time.strftime("Saat %H:%M.") if steps[0][0] == "saat" else hizli.battery()
                                client(dict(t="son", durum="done", mesaj="Tamam", sonuc=answer))
                            else:
                                client(dict(t="son", durum="error", mesaj=f"Şu an “{title}” ile ilgileniyorum. Bitince tekrar söyle.", sonuc=None))
                            continue
                        mine = Request(self.session, client)
                        mine.title = printable(" ".join(order["text"].split()), 54)
                        self.current = mine
                        threading.Thread(target=self.work, args=(mine, order), daemon=True).start()
                    elif op == "onay" and mine:
                        mine.reply(str(order.get("id")), order.get("kabul") is True)
                    elif op == "cevap" and mine:
                        mine.reply(str(order.get("id")), printable(order.get("metin") or "", 1000))
                    elif op == "not" and isinstance(order.get("text"), str) and order["text"].strip():
                        taken = bool(self.current and not self.current.cancelled.is_set() and self.session.alive())
                        if taken:
                            try:
                                self.session.send({"type": "note", "text": order["text"].strip()[:4000]})
                            except (OSError, AttributeError):
                                taken = False
                        client(dict(t="tamam" if taken else "bos"))
                    elif op == "dur":
                        target = mine if asked else self.current
                        if target:
                            target.cancelled.set()
                    elif op == "yeni":
                        if self.busy.acquire(blocking=False):
                            try:
                                self.session.forget()
                            finally:
                                self.busy.release()
                            client(dict(t="tamam"))
                        else:
                            client(dict(t="mesgul"))
                    elif op == "durum":
                        try:
                            health = json.loads((HOME / "saglik.json").read_text())
                            if not isinstance(health, dict):
                                health = {}
                        except (OSError, ValueError, RecursionError):
                            health = {}
                        client(dict(t="durum", mesgul=self.busy.locked(), acik=self.session.alive(), model=MODEL, tur=self.session.state.get("turns", 0), asamalar=dict(
                            servis="çalışıyor", beyin="çalışıyor" if self.session.alive() else "kapalı, ilk istekte başlar", model=health.get("model", "henüz denenmedi"),
                            masaustu=f"{health['masaustu']} araç bağlı" if health.get("masaustu") else "bağlı değil", olcum=health.get("zaman"))))
        except OSError:
            pass
        finally:
            if mine:
                mine.cancelled.set()        # nobody is there to approve or to stop it

    def work(self, request, order):
        try:
            source = order.get("source") if order.get("source") in ("typed", "heard", "heard_loud", "self") else "typed"
            # Under the busy lock, bind the button to the process holding this exact undo list.
            if "geri_id" in order and (not self.undo_id or order["geri_id"] != self.undo_id or order["text"] != "Geri al"):
                result = dict(durum="error", mesaj="Bu fiş artık geçerli değil. Geri almadım.", sonuc=None)
            else:
                if "geri_id" in order:
                    request.undo_proc = self.undo_proc
                self.undo_id = self.undo_proc = None
                result = request.run(order["text"].strip()[:8000], source, printable(order.get("desktop") or "?", 20))
                if result.get("geri") and self.session.alive():
                    self.undo_proc = self.session.proc
                    result["geri_id"] = self.undo_id = uuid.uuid4().hex
        except Exception as error:                # the service must outlive any single request
            print("istek:", type(error).__name__, error, file=sys.stderr, flush=True)
            self.session.stop()
            result = dict(durum="error", mesaj="Beklenmeyen bir hata oldu.", sonuc=None)
        finally:
            request.cancelled.set()
            self.current = None
            self.busy.release()
        try:
            request.tell("son", **result)
        except OSError:
            pass


def reminders():
    while True:
        try:
            if not hatirlatici.fire(HOME):
                time.sleep(1)
        except (OSError, ValueError, KeyError, TypeError, RecursionError, OverflowError, subprocess.SubprocessError) as error:
            with suppress(OSError):
                print("hatırlatma:", type(error).__name__, file=sys.stderr, flush=True)
            time.sleep(10)


def main():
    HOME.mkdir(exist_ok=True)
    with suppress(OSError):
        (HOME / "hafiza.md").touch()
    SOCKET.unlink(missing_ok=True)
    os.umask(0o177)
    server = socket.socket(socket.AF_UNIX)
    server.bind(str(SOCKET))
    os.umask(0o077)
    server.listen(8)
    session = Session()
    service = Service(session)
    threading.Thread(target=reminders, daemon=True).start()
    display, parent = os.environ.get("SWAYSOCK"), os.getppid()

    def lost():
        """Started by a test: end with it, or with its desktop."""
        while True:
            time.sleep(2)
            if os.getppid() != parent or display and not os.path.exists(display):
                session.stop()
                os._exit(0)
    if os.environ.get("ASISTAN_EV"):
        threading.Thread(target=lost, daemon=True).start()
    signal.signal(signal.SIGTERM, lambda *_: (session.stop(), os._exit(0)))
    with suppress(OSError):
        session.start()                           # warm: the first question should not wait for a start
    print("hazır", MODEL, flush=True)
    while True:
        conn, _ = server.accept()
        threading.Thread(target=service.serve, args=(conn,), daemon=True).start()


if __name__ == "__main__":
    main()

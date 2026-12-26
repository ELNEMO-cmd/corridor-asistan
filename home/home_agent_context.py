"""Pure Sway policy for the assistant's workspace-independent surface."""
import re
import json
import os
from pathlib import Path
import subprocess
from contextlib import suppress

DESKTOPS = ("ultra", "windows", "zorin")
# Only these operations deliberately affect the host while a guest is focused.
HOST_TOOLS = frozenset({"ses_durum", "parlaklik_durum", "ses_degistir", "ses_seviyesi_ayarla", "ses_kapat_ac",
    "parlaklik_ayarla", "kapi_baslat", "kapi_gec", "kapi_durum", "kapi_durdur",
    "kapi_yeniden_baslat", "calisma_alani_gec", "calisma_alani_degistir",
    "saat_tarih", "sistem_ozet", "cpu_ram_bilgi", "disk_bilgi", "acik_kalma_suresi",
    "pil_bilgi", "sicaklik_bilgi", "ag_durum", "ip_bilgi", "wifi_listele"})


def active_desktop(tree, workspace=None, foreground=None):
    """Focused Looking Glass identity wins; Sway beats stale display status."""
    def walk(node, current=None):
        if node.get("type") == "workspace":
            current = node.get("name")
        if node.get("focused"):
            props = node.get("window_properties") or {}
            identity = " ".join(str(v or "") for v in
                (node.get("app_id"), props.get("class"), props.get("instance")))
            match = re.search(r"corridor-(windows|zorin)(?![\w-])", identity, re.I)
            return match[1].lower() if match else current or workspace or "ultra"
        for group in ("nodes", "floating_nodes"):
            for child in node.get(group, ()):
                found = walk(child, current)
                if found is not None:
                    return found
        return None
    focused = walk(tree) or workspace
    if focused is not None:
        return focused if focused in DESKTOPS else "ultra"
    return foreground if foreground in DESKTOPS else "ultra"


def focused_window():
    """The window that has the keyboard: {"id", "ad"}, or None on an empty desktop."""
    try:
        tree = json.loads(subprocess.run(["swaymsg", "-r", "-t", "get_tree"], capture_output=True, timeout=2, check=True).stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    todo = [tree]
    while todo:
        node = todo.pop()
        if node.get("focused") and node.get("pid"):
            app = node.get("app_id") or "pencere"
            guest = {"corridor-windows": "Windows", "corridor-zorin": "Zorin"}.get(app)
            program = {"brave-browser": "Brave", "chatgpt": "ChatGPT"}.get(app, app.rpartition(".")[2].capitalize())
            title = " ".join((node.get("name") or "").removesuffix(" - Brave").split())
            return {"id": node["id"], "ad": guest or (f"{program} › {title[:22]}" if title and title.lower() != program.lower() else program)}
        todo += node.get("nodes", []) + node.get("floating_nodes", [])
    return None


TYPE = """import json, sys
sys.path.insert(0, sys.argv[1])
import masaustu_mcp as m
order = json.load(sys.stdin)
m.session()
n = m.focused()
if n["id"] != order["id"]:
    sys.exit(3)
if "corridor-windows" in m.identities(n):
    m.check_focus(order["id"])
    m.guest(dict(windows=dict(eylem="klavye", metin=order["metin"])))
else:
    m.wtype(order["id"], value=order["metin"])      # looks at the focus again before every piece
"""


def type_into(window, text):
    """Types only while the same window still has the keyboard. False: nothing was typed, or it is not certain."""
    env = {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}
    folder = Path.home() / ".local/share/corridor-local/asistan"
    try:
        return subprocess.run(["/usr/bin/python3", "-B", "-c", TYPE, str(folder)], input=json.dumps({"id": window["id"], "metin": text}).encode(),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=25, env=env, cwd=folder).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


PRESS = """import sys, time
sys.path.insert(0, sys.argv[1])
import isaretci
isaretci.press(int(sys.argv[2]), *(int(v) for v in sys.argv[3:]))
"""


def press_again(button, x, y, width, height):
    """Hands a click on to the very place that was clicked, also when the pointer has moved on since."""
    env = {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}
    with suppress(OSError):
        subprocess.Popen(["/usr/bin/python3", "-B", "-c", PRESS, str(Path.home() / ".local/share/corridor-local/asistan/canli"), *(str(round(v)) for v in (button, x, y, width, height))],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)


def current_desktop():
    """Read on the request worker, so typing and voice sample the final focus."""
    try:
        result = subprocess.run(["swaymsg", "-r", "-t", "get_tree"], capture_output=True,
                                timeout=1, check=True)
        return active_desktop(json.loads(result.stdout))
    except (OSError, ValueError, subprocess.SubprocessError):
        try:
            status = json.loads(Path("/run/corridor-display/status.json").read_text())
            import time
            if status.get("ok") is True and 0 <= time.time() - status["timestamp"] < 5:
                return active_desktop({}, foreground=status.get("foreground"))
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return "ultra"

_BROWSER = re.compile(r"(?:^|[. _-])(?:brave(?:-browser)?|chromium(?:-browser)?|firefox(?:-esr)?)(?:$|[. _-])", re.I)
# Windows/Zorin kapıları tam ekran Looking Glass penceresidir; oyun değil, asistan burada da görünmeli.
_DOOR = re.compile(r"corridor-(?:windows|zorin)|looking[ -]?glass", re.I)


def agent_context(tree, workspace):
    """Use the focused window and its fullscreen ancestors, including containers."""
    def walk(node, current=None, fullscreen=False, identity=""):
        if node.get("type") == "workspace":
            current = node.get("name")
        fullscreen = fullscreen or (node.get("type") != "workspace" and bool(node.get("fullscreen_mode")))
        props = node.get("window_properties") or {}
        identity = " ".join(filter(None, (node.get("app_id"), props.get("class"), props.get("instance")))) or identity
        if node.get("focused") and (node.get("app_id") or node.get("window") or identity):
            return current, fullscreen and not bool(_BROWSER.search(identity) or _DOOR.search(identity)), True
        for group in ("nodes", "floating_nodes"):
            for child in node.get(group, ()):
                found = walk(child, current, fullscreen, identity)
                if found is not None:
                    return found
        return None
    focused, hidden, has_window = walk(tree) or (workspace, False, False)
    return focused == "ultra" and not has_window, hidden

#!/usr/bin/env python3
"""
Claude Phone Agent — ADB + Claude CLI phone control
"""

import os, sys, json, subprocess, tempfile, time, re, threading, signal, datetime
from pathlib import Path
from PIL import Image
import io

CONV_LOG = Path(__file__).parent / "conversations.jsonl"
_ADB_HOST_FILE = Path(__file__).parent / ".adb_host"

def _save_conversation(task, history, outcome):
    entry = {
        "ts": datetime.datetime.now().isoformat(timespec="seconds"),
        "task": task,
        "steps": history,
        "outcome": outcome,
    }
    with open(CONV_LOG, "a") as f:
        f.write(json.dumps(entry) + "\n")

# ─── ADB ──────────────────────────────────────────────────────────────────────

def _connected_device():
    r = subprocess.run(["adb", "devices"], capture_output=True, text=True)
    for line in r.stdout.splitlines()[1:]:
        if "\tdevice" in line:
            return line.split("\t")[0]
    return None

def _own_wifi_ip():
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return None

def _save_adb_host(addr):
    _ADB_HOST_FILE.write_text(addr)

def _load_adb_host():
    if _ADB_HOST_FILE.exists():
        return _ADB_HOST_FILE.read_text().strip()
    return None

def _scan_for_adb_port(ip, lo=30000, hi=50000):
    """Parallel TCP port scan (threads), then try `adb connect` on each open port.
    Only runs when explicitly requested (python3 agent.py --scan)."""
    import socket
    from concurrent.futures import ThreadPoolExecutor
    print(f"  🔍 Scanning {ip}:{lo}-{hi} for wireless debugging port (~40s)...")

    def _open(p):
        s = socket.socket()
        s.settimeout(0.3)
        try:
            s.connect((ip, p))
            return p
        except Exception:
            return None
        finally:
            s.close()

    with ThreadPoolExecutor(400) as ex:
        open_ports = [p for p in ex.map(_open, range(lo, hi)) if p]
    print(f"  Open ports: {open_ports or 'none'}")

    for port in open_ports:
        subprocess.run(["adb", "connect", f"{ip}:{port}"], capture_output=True)
        time.sleep(1.5)
        dev = _connected_device()
        if dev:
            print(f"  ✅ Found on port {port}")
            return dev
    return None

def _reconnect():
    """Reconnect to the saved address only — never scans automatically."""
    saved = _load_adb_host()
    if not saved:
        return False
    subprocess.run(["adb", "connect", saved], capture_output=True)
    time.sleep(2)
    return _connected_device() is not None

def scan_and_connect():
    """Manual: scan own IP for the wireless debugging port and save it."""
    subprocess.run(["adb", "start-server"], capture_output=True)
    ip = _own_wifi_ip()
    if not ip:
        print("❌ No WiFi IP found")
        return False
    dev = _scan_for_adb_port(ip)
    if dev:
        _save_adb_host(dev)
        print(f"✅ Connected and saved: {dev}")
        return True
    print("❌ No ADB port found. Is Wireless Debugging ON? If it shows 'offline', re-pair (./pair.sh).")
    return False

def adb(*args, check=False):
    dev = _connected_device()
    if not dev:
        if not _reconnect():
            return subprocess.CompletedProcess(args, 1, b"", b"no device")
        dev = _connected_device()
    return subprocess.run(["adb", "-s", dev] + list(args), capture_output=True)

# ─── Keepalive ────────────────────────────────────────────────────────────────

_keepalive_running = False

def start_keepalive():
    global _keepalive_running
    _keepalive_running = True
    def _loop():
        while _keepalive_running:
            time.sleep(15)
            if not _connected_device():
                _reconnect()
    threading.Thread(target=_loop, daemon=True).start()

# ─── Screenshot ───────────────────────────────────────────────────────────────

def screenshot(path):
    result = adb("exec-out", "screencap", "-p")
    if not result.stdout:
        return False
    try:
        img = Image.open(io.BytesIO(result.stdout)).convert("RGB")
        w, h = img.size
        img = img.resize((540, int(h * 540 / w)), Image.LANCZOS)
        img.save(path, "JPEG", quality=65)
        return True
    except Exception:
        return False

# ─── Actions ──────────────────────────────────────────────────────────────────

APPS = {
    "com.google.android.gm":      "com.google.android.gm/.ConversationListActivityGmail",
    "com.android.chrome":         "com.android.chrome/com.google.android.apps.chrome.Main",
    "com.whatsapp":               "com.whatsapp/.HomeActivity",
    "com.android.settings":       "com.android.settings/.Settings",
    "com.google.android.youtube": "com.google.android.youtube/.HomeActivity",
    "com.instagram.android":      "com.instagram.android/.activity.MainTabActivity",
    "com.facebook.katana":        "com.facebook.katana/.LoginActivity",
    "com.telegram.messenger":     "com.telegram.messenger/.DefaultIcon",
    "com.twitter.android":        "com.twitter.android/.StartActivity",
    "com.spotify.music":          "com.spotify.music/.MainActivity",
}

def whatsapp_send(contact_name, message):
    """Send a WhatsApp message to any contact or group by searching their name."""
    safe_msg = message.replace("'", "\\'").replace(" ", "%s")
    dev = _connected_device()
    if not dev:
        _reconnect()
        dev = _connected_device()
    # Search by first word of name for speed, tap first result, send, return to Termux
    search_term = contact_name.split()[0]
    cmd = (
        f"am start -n com.whatsapp/.HomeActivity; sleep 3; "
        f"input tap 540 340; sleep 1; "
        f"input text '{search_term}'; sleep 2; "
        f"input tap 540 530; sleep 2; "
        f"input tap 540 2200; sleep 1; "
        f"input text '{safe_msg}'; sleep 1; "
        f"input tap 1010 2270; sleep 1; "
        f"monkey -p com.termux -c android.intent.category.LAUNCHER 1"
    )
    subprocess.run(["adb", "-s", dev, "shell", cmd], capture_output=True)
    print(f"  ✅ WhatsApp sent to '{contact_name}': {message}")

def tap(x, y):        adb("shell", "input", "tap", str(x), str(y))
def key(code):        adb("shell", "input", "keyevent", str(code))
def back():           key(4)
def home():           key(3)
def enter():          key(66)
def swipe(x1, y1, x2, y2, ms=300):
    adb("shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), str(ms))

def type_text(text):
    safe = text.replace("\\", "\\\\").replace(" ", "%s") \
               .replace("'", "\\'").replace("\"", "\\\"") \
               .replace("&", "\\&").replace("<", "\\<").replace(">", "\\>") \
               .replace(";", "\\;").replace("|", "\\|")
    adb("shell", "input", "text", safe)

_active_app = None

def launch(package):
    global _active_app
    if _active_app and _active_app != package:
        adb("shell", "am", "force-stop", _active_app)
    _active_app = package
    if package in APPS:
        adb("shell", "am", "start", "-n", APPS[package])
    else:
        adb("shell", "am", "start", "-a", "android.intent.action.MAIN",
            "-c", "android.intent.category.LAUNCHER", "--package", package)
    time.sleep(2.5)

# Messaging and email apps are deliberately not listed, so they keep running.
MANAGED_APPS = [
    "com.facebook.katana",
    "com.instagram.android",
    "com.twitter.android",
    "com.shopee.my",
    "com.microsoft.skydrive",
    "com.google.android.youtube",
    "com.google.android.googlequicksearchbox",
    "org.zwanoo.android.speedtest",
    "com.samsung.android.networkdiagnostic",
    "com.android.chrome",
    "com.spotify.music",
]

LOW_RAM_PERCENT = 15

def _ram_mb():
    """(available, total) in MB from /proc/meminfo. Needs no ADB."""
    info = {}
    with open("/proc/meminfo") as f:
        for line in f:
            name, value = line.split(":", 1)
            info[name] = int(value.split()[0]) // 1024
    return info["MemAvailable"], info["MemTotal"]

def free_ram():
    """Kill listed background apps if RAM is low. Never connects ADB itself."""
    avail, total = _ram_mb()
    if avail * 100 >= total * LOW_RAM_PERCENT:
        return
    dev = _connected_device()
    if not dev:
        return
    failed = 0
    for pkg in MANAGED_APPS:
        # `am kill` only kills background processes; unlike force-stop it leaves
        # the app on screen alone and does not block notifications.
        r = subprocess.run(["adb", "-s", dev, "shell", "am", "kill", pkg],
                           capture_output=True, timeout=15)
        failed += r.returncode != 0
    time.sleep(2)
    after, _ = _ram_mb()
    note = f", {failed} commands failed" if failed else ""
    print(f"🧹 RAM was low: {avail} -> {after} MB available of {total} MB{note}")

def start_ram_manager():
    def _loop():
        while _keepalive_running:
            time.sleep(30)
            try:
                free_ram()
            except Exception as e:
                print(f"⚠️  RAM check failed: {e}")
    threading.Thread(target=_loop, daemon=True).start()

def wake_screen():
    r = adb("shell", "dumpsys", "power")
    if b"mWakefulness=Awake" not in r.stdout:
        key(26)
        time.sleep(0.5)
        swipe(540, 1600, 540, 800, 300)
        time.sleep(0.5)

# ─── Vision ───────────────────────────────────────────────────────────────────

PROMPT = """You control an Android phone (1080x2400 screen). Task: {task}

Previous actions: {history}

Look at the screenshot. Reply with ONE JSON action only — no explanation, no markdown:
{{"action":"tap","x":X,"y":Y,"reason":"..."}}
{{"action":"swipe","x1":X1,"y1":Y1,"x2":X2,"y2":Y2,"duration":300}}
{{"action":"type","text":"..."}}
{{"action":"launch","package":"com.package.name"}}
{{"action":"back"}}  {{"action":"home"}}  {{"action":"enter"}}
{{"action":"ask_user","prompt":"what to ask"}}
{{"action":"done","message":"what was done"}}

Known packages: Gmail=com.google.android.gm WhatsApp=com.whatsapp Chrome=com.android.chrome Settings=com.android.settings YouTube=com.google.android.youtube Instagram=com.instagram.android Telegram=com.telegram.messenger Twitter=com.twitter.android Spotify=com.spotify.music"""

def _has_internet():
    r = subprocess.run(["ping", "-c", "1", "-W", "3", "8.8.8.8"], capture_output=True)
    return r.returncode == 0

def think(img_path, task, history):
    prompt = PROMPT.format(task=task, history=", ".join(history[-5:]) if history else "none")

    retries = 0
    while not _has_internet():
        retries += 1
        if retries == 1:
            print("  📡 Waiting for internet (WiFi or mobile data)...")
        time.sleep(5)
        if retries > 24:
            print("  ❌ No internet — cannot think")
            return None

    r = subprocess.run(
        ["claude", "-p", f"{prompt}\n\n@{img_path}"],
        capture_output=True, text=True, timeout=90
    )
    text = (r.stdout or r.stderr).strip()
    m = re.search(r'\{[^{}]*\}', text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group())
        except:
            pass
    return None

# ─── Agent ────────────────────────────────────────────────────────────────────

def run_task(task):
    print(f"\n🤖 {task}")
    wake_screen()

    img_path = str(Path("/sdcard/Download/.agent_screen.jpg"))
    history = []
    last_actions = []
    step = 0

    while step < 25:
        step += 1

        if not screenshot(img_path):
            print("  📸 retrying...")
            time.sleep(2)
            continue

        action = think(img_path, task, history)
        if not action:
            time.sleep(2)
            continue

        a = action.get("action", "")
        reason = action.get("reason", action.get("message", ""))
        print(f"  ▶ {a}" + (f" — {reason}" if reason else ""))

        sig = json.dumps(action, sort_keys=True)
        last_actions.append(sig)
        if len(last_actions) > 4 and len(set(last_actions[-4:])) == 1:
            print("  ⚠️  Stuck in loop — trying home")
            home(); time.sleep(1)
            last_actions.clear()
            continue

        history.append(f"{a}({reason})")

        if a == "done":
            msg = action.get("message", "Done")
            print(f"  ✅ {msg}\n")
            _save_conversation(task, history, msg)
            return True

        elif a == "ask_user":
            prompt = action.get("prompt", "Input needed:")
            print(f"\n  🔐 {prompt}")
            user_input = input("  > ").strip()
            type_text(user_input)
            time.sleep(0.3)
            enter()

        elif a == "tap":    tap(action["x"], action["y"]); time.sleep(1.2)
        elif a == "swipe":  swipe(action["x1"], action["y1"], action["x2"], action["y2"], action.get("duration", 300)); time.sleep(1)
        elif a == "type":   type_text(action["text"]); time.sleep(0.5)
        elif a == "launch": launch(action["package"])
        elif a == "back":   back(); time.sleep(1)
        elif a == "home":   home(); time.sleep(1)
        elif a == "enter":  enter(); time.sleep(1)

    print("  ⚠️  Max steps reached\n")
    _save_conversation(task, history, "max steps reached")
    return False

# ─── Main ─────────────────────────────────────────────────────────────────────

def _prompt_pair_and_connect():
    """Interactive pairing flow shown on startup if ADB is not connected."""
    print("\n📡 Wireless Debugging not connected.")
    print("   On the phone: Settings → Developer Options → Wireless Debugging → ON")
    print("   Then tap 'Pair device with pairing code'\n")

    pair_addr = input("   Pairing IP:port (e.g. 192.168.0.121:12345): ").strip().replace(" ", "")
    pair_code = input("   6-digit code: ").strip()

    subprocess.run(["adb", "pair", pair_addr, pair_code], capture_output=True)
    time.sleep(1)

    main_addr = input("   Main IP:port shown at top of Wireless Debugging screen: ").strip().replace(" ", "")
    subprocess.run(["adb", "connect", main_addr], capture_output=True)

    dev = _connected_device()
    if dev:
        _save_adb_host(dev)
        print("✅ Connected!")
        return True

    print("❌ Could not connect. Check the port and try again.")
    return False

def _wait_for_adb():
    """Poll until a wireless debugging connection appears."""
    subprocess.run(["adb", "start-server"], capture_output=True)
    if _connected_device():
        return
    print("⏳ Waiting for wireless debugging connection...")
    while True:
        if _reconnect():
            break
        time.sleep(5)
    print("✅ ADB connected!")

def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--scan":
        scan_and_connect()
        return

    start_keepalive()
    if _connected_device() or _reconnect():
        free_ram()
    else:
        print("⚠️  ADB not connected. Run: python3 agent.py --scan  (or ./pair.sh)")
    start_ram_manager()

    if len(sys.argv) > 1:
        run_task(" ".join(sys.argv[1:]))
        return

    print("📱 Launching Claude...\n")
    subprocess.run(["claude"], cwd=Path(__file__).parent)

if __name__ == "__main__":
    signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
    main()

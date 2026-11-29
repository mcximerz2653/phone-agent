#!/usr/bin/env python3
"""Headless JADX MCP server — decompiles APKs via jadx CLI for Claude."""
import sys, json, subprocess, tempfile, os
from pathlib import Path

DECOMPILED = Path.home() / ".jadx_work"
DECOMPILED.mkdir(exist_ok=True)

def respond(result):
    print(json.dumps({"jsonrpc": "2.0", "id": req.get("id"), "result": result}))

def error(msg, code=-32000):
    print(json.dumps({"jsonrpc": "2.0", "id": req.get("id"), "error": {"code": code, "message": msg}}))

TOOLS = [
    {
        "name": "decompile_apk",
        "description": "Decompile an APK file to Java source code using jadx",
        "inputSchema": {
            "type": "object",
            "properties": {
                "apk_path": {"type": "string", "description": "Full path to the APK file"}
            },
            "required": ["apk_path"]
        }
    },
    {
        "name": "list_classes",
        "description": "List all decompiled Java classes from the last decompiled APK",
        "inputSchema": {"type": "object", "properties": {"filter": {"type": "string", "description": "Optional keyword filter"}}}
    },
    {
        "name": "read_class",
        "description": "Read the source code of a decompiled Java class",
        "inputSchema": {
            "type": "object",
            "properties": {
                "class_path": {"type": "string", "description": "Relative path to the .java file (from list_classes)"}
            },
            "required": ["class_path"]
        }
    },
    {
        "name": "read_manifest",
        "description": "Read the AndroidManifest.xml from the decompiled APK",
        "inputSchema": {"type": "object", "properties": {}}
    },
    {
        "name": "search_code",
        "description": "Search for a keyword across all decompiled Java source files",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "Keyword or regex to search for"}
            },
            "required": ["keyword"]
        }
    },
    {
        "name": "list_apks",
        "description": "List APK files available on the device",
        "inputSchema": {"type": "object", "properties": {}}
    }
]

def handle(method, params):
    name = params.get("name") if method == "tools/call" else None
    args = params.get("arguments", {}) if method == "tools/call" else {}
    work = DECOMPILED / "current"

    if method == "initialize":
        return {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "jadx-mcp", "version": "1.0"}
        }

    if method == "tools/list":
        return {"tools": TOOLS}

    if method == "tools/call":
        if name == "decompile_apk":
            apk = args.get("apk_path", "")
            if not Path(apk).exists():
                return {"content": [{"type": "text", "text": f"APK not found: {apk}"}]}
            if work.exists():
                subprocess.run(["rm", "-rf", str(work)], capture_output=True)
            work.mkdir(parents=True)
            result = subprocess.run(
                ["jadx", "-d", str(work), apk],
                capture_output=True, text=True, timeout=120
            )
            classes = list(work.rglob("*.java"))
            return {"content": [{"type": "text", "text": f"Decompiled {len(classes)} classes to {work}\n{result.stderr[-500:] if result.returncode != 0 else 'Success'}"}]}

        if name == "list_classes":
            if not work.exists():
                return {"content": [{"type": "text", "text": "No APK decompiled yet. Run decompile_apk first."}]}
            kw = args.get("filter", "").lower()
            files = [str(p.relative_to(work)) for p in work.rglob("*.java")]
            if kw:
                files = [f for f in files if kw in f.lower()]
            return {"content": [{"type": "text", "text": "\n".join(files[:200])}]}

        if name == "read_class":
            cp = args.get("class_path", "")
            full = work / cp
            if not full.exists():
                return {"content": [{"type": "text", "text": f"File not found: {cp}"}]}
            return {"content": [{"type": "text", "text": full.read_text(errors="replace")[:8000]}]}

        if name == "read_manifest":
            manifest = work / "resources" / "AndroidManifest.xml"
            if not manifest.exists():
                candidates = list(work.rglob("AndroidManifest.xml"))
                if candidates:
                    manifest = candidates[0]
                else:
                    return {"content": [{"type": "text", "text": "Manifest not found. Decompile an APK first."}]}
            return {"content": [{"type": "text", "text": manifest.read_text(errors="replace")[:8000]}]}

        if name == "search_code":
            kw = args.get("keyword", "")
            if not work.exists():
                return {"content": [{"type": "text", "text": "No APK decompiled yet."}]}
            result = subprocess.run(
                ["grep", "-r", "-n", "--include=*.java", "-m", "5", kw, str(work)],
                capture_output=True, text=True
            )
            out = result.stdout[:5000] or "No matches found."
            return {"content": [{"type": "text", "text": out}]}

        if name == "list_apks":
            paths = ["/sdcard", "/sdcard/Download", str(Path.home())]
            apks = []
            for p in paths:
                try:
                    apks += [str(f) for f in Path(p).rglob("*.apk")]
                except Exception:
                    pass
            return {"content": [{"type": "text", "text": "\n".join(apks) or "No APKs found in common locations."}]}

    return {"content": [{"type": "text", "text": f"Unknown: {method}"}]}

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    try:
        req = json.loads(line)
        method = req.get("method", "")
        params = req.get("params", {})
        if method == "notifications/initialized":
            continue
        result = handle(method, params)
        print(json.dumps({"jsonrpc": "2.0", "id": req.get("id"), "result": result}), flush=True)
    except Exception as e:
        print(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32000, "message": str(e)}}), flush=True)

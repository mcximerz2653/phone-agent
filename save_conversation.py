#!/usr/bin/env python3
"""Stop hook: append the latest exchange to conversations.jsonl."""
import sys, json, datetime
from pathlib import Path

CONV_LOG = Path(__file__).parent / "conversations.jsonl"

def extract_text(message):
    content = message.get("content", "")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block["text"])
        return " ".join(parts).strip()
    return ""

def main():
    try:
        hook_data = json.loads(sys.stdin.read())
    except Exception:
        hook_data = {}

    session_id = hook_data.get("session_id", "")

    base = Path.home() / ".claude" / "projects"
    transcript = None
    if session_id:
        matches = list(base.rglob(f"{session_id}.jsonl"))
        if matches:
            transcript = matches[0]
    if not transcript:
        all_files = sorted(base.rglob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
        if all_files:
            transcript = all_files[0]

    if not transcript or not transcript.exists():
        return

    messages = []
    try:
        for line in transcript.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                t = obj.get("type", "")
                if t in ("user", "assistant"):
                    text = extract_text(obj.get("message", {}))
                    if text:
                        messages.append({"role": t, "text": text})
            except Exception:
                pass
    except Exception:
        return

    if not messages:
        return

    last_assistant = None
    last_user = None
    for m in reversed(messages):
        if last_assistant is None and m["role"] == "assistant":
            last_assistant = m["text"]
        elif last_assistant is not None and m["role"] == "user":
            last_user = m["text"]
            break

    if not last_assistant:
        return

    entry = {
        "ts": datetime.datetime.now().isoformat(timespec="seconds"),
        "session_id": session_id,
        "user": last_user or "",
        "assistant": last_assistant,
    }

    with open(CONV_LOG, "a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")

if __name__ == "__main__":
    main()

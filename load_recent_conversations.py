#!/usr/bin/env python3
"""SessionStart hook: inject last 10 conversations into Claude context."""
import sys, json
from pathlib import Path

CONV_LOG = Path(__file__).parent / "conversations.jsonl"

def main():
    if not CONV_LOG.exists():
        return

    lines = [l.strip() for l in CONV_LOG.read_text().splitlines() if l.strip()]
    last10 = lines[-10:]

    if not last10:
        return

    entries = []
    for line in last10:
        try:
            e = json.loads(line)
            entries.append(e)
        except Exception:
            pass

    if not entries:
        return

    text = "[RECENT CONVERSATION HISTORY — last {} exchanges]\n\n".format(len(entries))
    for e in entries:
        ts = e.get("ts", "")
        user = e.get("user", "").strip()
        assistant = e.get("assistant", "").strip()
        if user:
            text += f"[{ts}] User: {user}\n"
        if assistant:
            # Truncate very long responses to save context space
            if len(assistant) > 500:
                assistant = assistant[:500] + "...(truncated)"
            text += f"[{ts}] Claude: {assistant}\n"
        text += "\n"

    result = {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": text.strip()
        }
    }
    print(json.dumps(result))

if __name__ == "__main__":
    main()

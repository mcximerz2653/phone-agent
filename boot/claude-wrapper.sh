#!/data/data/com.termux/files/usr/bin/bash
# Launch the Claude Code installed inside the Ubuntu proot (persists across reboots)
exec proot-distro login ubuntu --work-dir "$PWD" -- /root/.local/bin/claude "$@"

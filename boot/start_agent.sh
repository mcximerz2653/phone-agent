#!/data/data/com.termux/files/usr/bin/bash
# Auto-runs on phone boot via Termux:Boot

# No automatic ADB connect, reconnect, or scan. Connect manually when needed:
#   python3 ~/phone_agent/agent.py --scan   (or ./pair.sh)

cd /data/data/com.termux/files/home/phone_agent
bash run.sh &

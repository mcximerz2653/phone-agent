#!/data/data/com.termux/files/usr/bin/bash
# Auto-runs on phone boot via Termux:Boot
# No auto port scan. To scan manually: python3 ~/phone_agent/agent.py --scan

sleep 15
termux-wake-lock 2>/dev/null
adb start-server
sleep 2

HOST_FILE=~/phone_agent/.adb_host
adb_connect_saved() {
    [ -f "$HOST_FILE" ] && adb connect "$(cat "$HOST_FILE")" >/dev/null 2>&1
}

adb_connect_saved

# Watchdog: retry saved address only (cheap) when ADB drops
(while true; do
    sleep 60
    adb devices | grep -q "device$" || adb_connect_saved
done) &

cd /data/data/com.termux/files/home/phone_agent
bash run.sh &

#!/data/data/com.termux/files/usr/bin/bash
# Usage: ./pair.sh [port] [code]
# Or run interactively

IP="10.160.201.62"

if [ -n "$1" ] && [ -n "$2" ]; then
    PORT="$1"
    CODE="$2"
else
    echo "Get a fresh pairing code from: Settings → Developer options → Wireless debugging → Pair device with pairing code"
    echo ""
    read -p "Enter pairing PORT: " PORT
    read -p "Enter pairing CODE: " CODE
fi

echo "Pairing to $IP:$PORT with code $CODE ..."
adb kill-server 2>/dev/null
sleep 0.5
adb pair "$IP:$PORT" "$CODE"

echo ""
echo "Connecting to main port..."
# Try to find the connection port
read -p "Enter CONNECTION port (from wireless debugging main screen): " CONN_PORT
adb connect "$IP:$CONN_PORT"
sleep 2
adb devices

if adb devices | grep -q "device$"; then
    echo "$IP:$CONN_PORT" > "$(dirname "$0")/.adb_host"
    echo "✅ Saved! Agent will auto-reconnect next time."
else
    echo "❌ Still not connected."
fi

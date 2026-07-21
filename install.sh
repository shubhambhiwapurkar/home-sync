#!/bin/bash
set -e

echo "================================================="
echo "   Home-Sync Termux Installation & Setup Script  "
echo "================================================="
echo ""

echo "[1/4] Updating package list..."
pkg update -y

echo "[2/4] Installing dependencies (Python, NumPy, PulseAudio, Git)..."
pkg install -y python python-numpy pulseaudio git jq

echo "[3/4] Installing Python requirements..."
pip install voluptuous

echo "[4/4] Setting up audio..."
# Start pulseaudio in the background if it is not running
pulseaudio --start --exit-idle-time=-1
if ! pactl list short modules | grep -q "module-sles-source"; then
    pactl load-module module-sles-source || echo "Warning: Could not load module-sles-source."
fi

echo ""
echo "================================================="
echo "   Setup Complete! Starting Home-Sync Hub...     "
echo "================================================="

IP_ADDR=$(ifconfig wlan0 | grep -oE "inet [0-9.]+" | awk "{print `$2}")
if [ -z "$IP_ADDR" ]; then
    IP_ADDR=$(ip -4 addr show wlan0 | grep -oE "inet [0-9.]+" | awk "{print `$2}")
fi

echo ""
echo "?? Dashboard will be available at: http://${IP_ADDR:-localhost}:8800"
echo "?? Keep this app in the foreground to capture audio on Android 11+!"
echo ""

python main.py


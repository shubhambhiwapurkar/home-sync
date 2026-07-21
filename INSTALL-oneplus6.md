# Running the hub on the OnePlus 6 (24/7)

The OnePlus 6 (SD845, 6–8 GB) is a great little always-on server — faster than a
Pi 4, and its battery is a built-in UPS. Two ways to run it. Start with Termux;
move to postmarketOS later if you want it rock-solid.

---

## Path A — Termux (try tonight, no wipe, reversible)  ← recommended first

Native Termux already has a proper aarch64 Python. Our only dep (`websockets`)
is pure-Python, so **no proot is needed**.

### 1. Install Termux
Install **Termux** and **Termux:Boot** from **F-Droid** (NOT the Play Store —
that version is old and broken). https://f-droid.org

### 2. Base packages
```bash
pkg update && pkg upgrade -y
pkg install -y python git
pip install websockets
```

### 3. Get the project onto the phone
Easiest, over USB from the PC (see `deploy-to-phone.ps1` on the PC), or on the
phone directly if you push it to a git repo:
```bash
# in Termux
termux-setup-storage           # grant storage permission
# then copy the home-sync folder into ~/home-sync (via the shared storage
# folder the PC pushed to, or git clone your repo)
cp -r /sdcard/home-sync ~/home-sync   # if the PC pushed it to /sdcard/home-sync
cd ~/home-sync
```

### 4. First run
```bash
python main.py --list          # sanity check
python main.py --test-scene lights_up   # should visibly change the lights
python main.py                 # run the hub; Ctrl+C to stop
```

### 5. Keep it alive (the important part)
Phones aggressively kill background apps. Do all three:

**a) Hold a wake-lock** so the CPU keeps running with the screen off:
```bash
termux-wake-lock
```
(or long-press the Termux notification → "Acquire wakelock")

**b) Disable battery optimization for Termux**
Android Settings → Apps → Termux → Battery → **Unrestricted**.

**c) Autostart on boot** with Termux:Boot. Create the boot script:
```bash
mkdir -p ~/.termux/boot
cat > ~/.termux/boot/start-home-sync.sh <<'EOF'
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
cd ~/home-sync
python main.py >> ~/home-sync/hub.log 2>&1
EOF
chmod +x ~/.termux/boot/start-home-sync.sh
```
Open the **Termux:Boot** app once so Android lets it run on boot. Reboot to test;
check `~/home-sync/hub.log`.

### Battery longevity (you're rooted — use it)
A phone pinned at 100% swells over time. Install the **ACC (Advanced Charging
Controller)** Magisk module and cap charging at ~80 %:
```bash
# via the ACC app or:  acc --set capacity 60 75 80
```
This alone makes 24/7 operation safe long-term.

---

## Path B — postmarketOS (rock-solid, requires unlock + wipe)

The OnePlus 6 (`oneplus-enchilada`) is one of pmOS's best mainline targets.
This gives you a real Linux box: systemd-style services, no Android app-killing,
native charge-limit control.

High level:
1. Unlock bootloader (`fastboot oem unlock`) — **wipes the phone**.
2. Build/flash a pmOS image with `pmbootstrap` (device `oneplus-enchilada`),
   choose console or Phosh.
3. `apk add python3 py3-pip`, `pip install websockets`, copy `home-sync`.
4. Run under an OpenRC service so it starts on boot and restarts on crash.
5. Charge limit: write to the kernel sysfs charge-control node (pmOS exposes it).

Do this once you've proven the setup on Termux and want it permanent. Ask me and
I'll write the exact pmbootstrap steps + the OpenRC service file for your image.

---

## After it's on the phone

- The phone must be on the **same Wi-Fi** as the lights (2.4 GHz reaches the
  bulbs; the WiZ behind the extender is why bulb B is at .100).
- Enable sources in `config.json`:
  - `pc_agent` — keep enabled; make sure `pc-agent` runs on the PC.
  - `lgtv` — set `enabled: true`, run once, **accept the prompt on the TV** to
    pair (key is saved forever). Watch `hub.log` to see if playState arrives.
  - `ps5` — find the PS5 IP (turn it on; it'll appear on the router), set `host`.
- Tune scenes with `--test-scene` until the room feels right.

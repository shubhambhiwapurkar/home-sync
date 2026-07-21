# Home-Sync (Termux Edition)

This repository contains the ported `home-sync` hub and LedFx engine optimized for the OnePlus 6 running Termux!

## Automated Installation

To get everything running on your phone automatically, follow these steps:

1. Open Termux .
2. Clone this repository (or copy it over).
pkg update -y && pkg install git -y && git clone https://github.com/shubhambhiwapurkar/home-sync.git && cd home-sync && chmod +x install.sh && ./install.sh

3. Navigate to the repository folder: `cd home-sync`
4. Run the automated install script:
```bash
chmod +x install.sh
./install.sh
```

The script will:
- Install Python, NumPy, Git, and `jq`
- Install PulseAudio and configure the Android microphone `module-sles-source`
- Install required Python dependencies (`voluptuous`)
- Start the hub and give you the local IP address for the Web Dashboard!

### Notes on Audio Reactivity
For the music effects to properly capture audio from the internal microphone on Android 11 or newer, Termux **must** remain in the foreground. If you minimize it, Android may block microphone access.


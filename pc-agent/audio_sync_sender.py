"""home-sync audio sync sender (runs on the gaming PC).

Captures whatever the PC is playing (WASAPI loopback of the default output —
Spotify, YouTube, VLC, games...) and streams it to the WLED strip in WLED's
native AudioReactive UDP-sync v2 format. The strip's audio-reactive effects
(GEQ etc.) then dance to the PC's audio as if it had a microphone — but with a
clean digital signal instead of room noise.

Requires:  pip install soundcard numpy
WLED must have AudioReactive sync mode = Receive (the hub sets this up).

Packet format (WLED usermod audioreactive, struct audioSyncPacket v2):
  char[6] "00002"; float sampleRaw; float sampleSmth; u8 samplePeak; u8 rsvd;
  u8 fftResult[16]; float FFT_Magnitude; float FFT_MajorPeak
  NOTE: C struct alignment pads this to 44 bytes (2 bytes after header, 2 after
  fftResult) and WLED checks packetSize == sizeof exactly — 40 bytes gets
  silently dropped. Hence the '2x' pads in the pack format below.
"""
import socket
import struct
import time

import numpy as np
import soundcard as sc

WLED_UNICAST = ("192.168.1.2", 11988)
WLED_MULTICAST = ("239.0.0.1", 11988)

RATE = 48000
BLOCK = 1024                      # ~21 ms per packet, close to WLED's cadence

# 16 GEQ-style bins, log-spaced like WLED's own table (43 Hz .. 10 kHz)
BIN_EDGES = np.geomspace(43, 10000, 17)


def main() -> None:
    spk = sc.default_speaker()
    mic = sc.get_microphone(spk.name, include_loopback=True)
    print(f"loopback capture from: {spk.name}")

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)

    freqs = np.fft.rfftfreq(BLOCK, 1 / RATE)
    bin_masks = [(freqs >= BIN_EDGES[i]) & (freqs < BIN_EDGES[i + 1]) for i in range(16)]
    window = np.hanning(BLOCK)

    agc_peak = 0.01               # rolling normalization so quiet+loud both look good
    energy_avg = 0.0

    with mic.recorder(samplerate=RATE, channels=1, blocksize=BLOCK) as rec:
        while True:
            data = rec.record(numframes=BLOCK)[:, 0]
            rms = float(np.sqrt(np.mean(data ** 2)))

            spec = np.abs(np.fft.rfft(data * window))
            bins = np.array([spec[m].max() if m.any() else 0.0 for m in bin_masks])

            # adaptive gain
            peak_now = max(bins.max(), 1e-6)
            agc_peak = max(peak_now, agc_peak * 0.995)
            fft16 = np.clip(bins / agc_peak * 255, 0, 255).astype(np.uint8)

            # crude beat: low-end energy jumps above its rolling average
            low = float(bins[:4].sum())
            energy_avg = energy_avg * 0.92 + low * 0.08
            sample_peak = 1 if (low > energy_avg * 1.6 and low > 1e-4) else 0

            major_idx = int(np.argmax(spec[1:]) + 1)
            major_peak = float(freqs[major_idx])
            magnitude = float(spec[major_idx])

            vol = min(rms * 4000.0, 255.0)
            # '<6s2xffBB16s2xff' == 44 bytes, matching WLED's padded C struct
            pkt = struct.pack("<6s2xffBB16s2xff", b"00002", vol, vol, sample_peak, 0,
                              fft16.tobytes(), magnitude, major_peak)
            for dst in (WLED_UNICAST, WLED_MULTICAST):
                try:
                    sock.sendto(pkt, dst)
                except OSError:
                    pass


if __name__ == "__main__":
    while True:
        try:
            main()
        except Exception as e:
            print("audio sender error:", e, "- retrying in 5s")
            time.sleep(5)

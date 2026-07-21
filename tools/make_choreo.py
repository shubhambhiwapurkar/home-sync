"""Analyze an audio file and generate a light choreography for the WLED strip.

Maps the sound's energy + brightness-of-spectrum over time to a PS5-style
palette (deep blue -> ice white bloom). Output is a compact JSON the hub's
choreo player streams to the strip via WLED realtime UDP.

Usage:  python tools/make_choreo.py ps5_start.mp3 choreos/ps5_start.json
"""
import json
import subprocess
import sys

import numpy as np

try:
    import imageio_ffmpeg
    FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
except ImportError:
    FFMPEG = "ffmpeg"

RATE = 22050
FPS = 25                      # choreography frame rate


def decode(path: str) -> np.ndarray:
    """Decode any audio file to mono float samples via ffmpeg."""
    p = subprocess.run(
        [FFMPEG, "-i", path, "-f", "s16le", "-acodec", "pcm_s16le",
         "-ac", "1", "-ar", str(RATE), "-"],
        capture_output=True, check=True)
    return np.frombuffer(p.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def main(src: str, dst: str) -> None:
    samples = decode(src)
    dur = len(samples) / RATE
    print(f"{src}: {dur:.2f}s @ {RATE} Hz")

    hop = RATE // FPS
    n_frames = len(samples) // hop
    frames = []

    # per-frame energy + spectral centroid
    energies, centroids = [], []
    for i in range(n_frames):
        chunk = samples[i * hop:(i + 1) * hop]
        e = float(np.sqrt(np.mean(chunk ** 2)))
        spec = np.abs(np.fft.rfft(chunk * np.hanning(len(chunk))))
        freqs = np.fft.rfftfreq(len(chunk), 1 / RATE)
        c = float((spec * freqs).sum() / spec.sum()) if spec.sum() > 1e-9 else 0.0
        energies.append(e)
        centroids.append(c)

    energies = np.array(energies)
    centroids = np.array(centroids)

    # normalize with soft knee; smooth so lights don't flicker
    e_n = energies / max(energies.max(), 1e-9)
    e_n = np.convolve(e_n, np.ones(3) / 3, mode="same") ** 0.7
    c_n = np.clip(centroids / 4000.0, 0, 1)
    c_n = np.convolve(c_n, np.ones(5) / 5, mode="same")

    for i in range(n_frames):
        bri = int(np.clip(e_n[i] * 255, 0, 255))
        # PS5 palette: quiet/low = deep blue, bright/high spectrum = ice white
        w = c_n[i]
        r = int(30 + 225 * w)
        g = int(60 + 195 * w)
        b = 255
        # spread 0..1: how far from center the light blooms
        spread = float(np.clip(e_n[i] * 1.15, 0, 1))
        frames.append([bri, r, g, b, round(spread, 3)])

    out = {"fps": FPS, "duration": round(dur, 2), "frames": frames}
    with open(dst, "w") as f:
        json.dump(out, f)
    print(f"wrote {dst}: {len(frames)} frames @ {FPS} fps")
    peak = int(np.argmax(e_n))
    print(f"peak energy at {peak / FPS:.2f}s  (bloom moment)")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])

"""LedFx-inspired audio-reactive LED effects.

Each effect is a function:
    (fft16, beat, rms, n_leds, state) -> numpy array (n_leds, 3) uint8

    fft16   : 16 float bins (0..1 after AGC)
    beat    : True on a detected beat
    rms     : float 0..1 overall volume level
    n_leds  : int, number of LEDs on the strip
    state   : dict, persisted between frames for this effect

Returns an (n_leds, 3) uint8 RGB array ready for DRGB packing.
All effects are pure numpy — no external deps beyond that.
"""
from __future__ import annotations

import math

import numpy as np

# ---------------------------------------------------------------- palettes
# Pre-built color gradients used by several effects.

def _lerp_color(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))

def _make_gradient(colors, n):
    """Linearly interpolate a list of RGB tuples into n steps."""
    out = np.zeros((n, 3), dtype=np.uint8)
    segs = len(colors) - 1
    for i in range(n):
        t = i / max(n - 1, 1) * segs
        idx = min(int(t), segs - 1)
        frac = t - idx
        out[i] = _lerp_color(colors[idx], colors[idx + 1], frac)
    return out

PALETTE_RAINBOW = _make_gradient([
    (255, 0, 0), (255, 127, 0), (255, 255, 0), (0, 255, 0),
    (0, 0, 255), (75, 0, 130), (148, 0, 211), (255, 0, 0),
], 256)

PALETTE_FIRE = _make_gradient([
    (0, 0, 0), (60, 0, 0), (180, 20, 0), (255, 80, 0),
    (255, 160, 20), (255, 220, 100), (255, 255, 200),
], 256)

PALETTE_OCEAN = _make_gradient([
    (0, 0, 20), (0, 20, 80), (0, 60, 180), (0, 140, 255),
    (60, 200, 255), (160, 230, 255), (220, 245, 255),
], 256)

BEAT_COLORS = np.array([
    (255, 0, 60), (0, 120, 255), (255, 120, 0), (160, 0, 255),
    (0, 255, 120), (255, 0, 200), (255, 200, 0), (0, 220, 255),
], dtype=np.uint8)


# ---------------------------------------------------------------- helpers

def _mirror(arr):
    """Mirror an array around the center: [A B C] -> [C B A B C]."""
    half = arr[:len(arr) // 2]
    return np.concatenate([half[::-1], arr[len(arr) // 2:]])

def _blur(pixels, radius=2):
    """Simple box blur on (n,3) array."""
    if radius < 1:
        return pixels
    kernel = np.ones(radius * 2 + 1) / (radius * 2 + 1)
    out = np.zeros_like(pixels, dtype=np.float32)
    for c in range(3):
        out[:, c] = np.convolve(pixels[:, c].astype(np.float32), kernel, mode='same')
    return np.clip(out, 0, 255).astype(np.uint8)


# ================================================================ EFFECTS
# Each function follows the same signature.

def energy(fft16, beat, rms, n_leds, state):
    """3-band colored bars, mirrored from center. LedFx 'Energy' style."""
    lows = float(np.mean(fft16[:4]))
    mids = float(np.mean(fft16[4:10]))
    highs = float(np.mean(fft16[10:]))

    half = n_leds // 2
    third = half // 3
    out = np.zeros((half, 3), dtype=np.float32)

    # Lows = red, fill from center outward
    low_reach = max(1, int(lows * third))
    out[:low_reach, 0] = 255 * lows

    # Mids = green
    mid_start = third
    mid_reach = max(1, int(mids * third))
    out[mid_start:mid_start + mid_reach, 1] = 255 * mids

    # Highs = blue
    high_start = third * 2
    high_reach = max(1, int(highs * third))
    out[high_start:high_start + high_reach, 2] = 255 * highs

    # Beat flash: boost brightness
    if beat:
        out = np.clip(out * 1.5, 0, 255)

    # Mirror around center
    full = np.zeros((n_leds, 3), dtype=np.uint8)
    half_px = out.astype(np.uint8)
    full[:half] = half_px[::-1]
    full[half:half + len(half_px)] = half_px
    return _blur(full, 3)


def spectrum(fft16, beat, rms, n_leds, state):
    """Full frequency spectrum mapped to rainbow. LedFx 'Spectrum' style."""
    # Interpolate 16 bins to n_leds
    x_old = np.linspace(0, 1, 16)
    x_new = np.linspace(0, 1, n_leds)
    values = np.interp(x_new, x_old, fft16)

    # Smooth with previous frame
    prev = state.get('prev')
    if prev is not None and len(prev) == n_leds:
        values = values * 0.6 + prev * 0.4
    state['prev'] = values.copy()

    # Map value to rainbow palette index
    indices = np.clip((x_new * 255).astype(int), 0, 255)
    colors = PALETTE_RAINBOW[indices].astype(np.float32)

    # Scale brightness by amplitude
    brightness = np.clip(values, 0, 1)[:, np.newaxis]
    out = (colors * brightness).astype(np.uint8)
    return _blur(out, 2)


def scroll(fft16, beat, rms, n_leds, state):
    """New audio-colored pixels push in from center, scroll outward.
    LedFx 'Scroll' style."""
    if 'buf' not in state:
        state['buf'] = np.zeros((n_leds, 3), dtype=np.float32)
        state['color_i'] = 0

    buf = state['buf']
    decay = 0.96

    # Shift outward from center
    half = n_leds // 2
    # Left half: shift left (index 0 = edge)
    buf[:half - 1] = buf[1:half]
    # Right half: shift right
    buf[half + 1:] = buf[half:-1]

    # Decay
    buf *= decay

    # New pixel at center: color based on dominant frequency
    peak_bin = int(np.argmax(fft16))
    hue_idx = int((peak_bin / 15) * 255) % 256
    color = PALETTE_RAINBOW[hue_idx].astype(np.float32) * min(rms * 3, 1.0)

    # Beat = brighter, punchier color
    if beat:
        state['color_i'] = (state['color_i'] + 1) % len(BEAT_COLORS)
        color = BEAT_COLORS[state['color_i']].astype(np.float32)

    buf[half] = color
    if half > 0:
        buf[half - 1] = color

    return np.clip(buf, 0, 255).astype(np.uint8)


def pulse(fft16, beat, rms, n_leds, state):
    """Whole strip pulses brightness + hue on beats. Great for parties."""
    if 'hue' not in state:
        state['hue'] = 0.0
        state['bri'] = 0.0

    # On beat, jump hue and flash brightness
    if beat:
        state['hue'] = (state['hue'] + 0.15) % 1.0
        state['bri'] = 1.0
    else:
        state['bri'] *= 0.92  # smooth decay

    bri = max(state['bri'], rms * 0.4)  # floor at ambient level
    idx = int(state['hue'] * 255) % 256
    base_color = PALETTE_RAINBOW[idx].astype(np.float32)
    pixel = (base_color * bri).astype(np.uint8)

    out = np.tile(pixel, (n_leds, 1))
    return out


def wave(fft16, beat, rms, n_leds, state):
    """Sine wave whose amplitude and speed follow the bass. 'Power' style."""
    if 'phase' not in state:
        state['phase'] = 0.0
        state['hue_offset'] = 0.0

    bass = float(np.mean(fft16[:4]))
    state['phase'] += 0.05 + bass * 0.15
    state['hue_offset'] += 0.002

    x = np.linspace(0, 4 * math.pi, n_leds)
    y = np.sin(x + state['phase']) * 0.5 + 0.5  # 0..1
    amplitude = np.clip(y * (0.3 + bass * 0.7), 0, 1)

    # Color: slowly shifting gradient
    hue_base = state['hue_offset'] % 1.0
    hues = (np.linspace(hue_base, hue_base + 0.5, n_leds) * 255).astype(int) % 256
    colors = PALETTE_OCEAN[hues].astype(np.float32)
    out = (colors * amplitude[:, np.newaxis]).astype(np.uint8)
    return out


def fire(fft16, beat, rms, n_leds, state):
    """Fire palette that reacts to bass — crowd favorite."""
    if 'heat' not in state:
        state['heat'] = np.zeros(n_leds, dtype=np.float32)

    heat = state['heat']
    bass = float(np.mean(fft16[:5]))

    # Cool down
    heat *= 0.88 + rms * 0.08

    # Shift heat upward (toward end of strip)
    heat[2:] = heat[2:] * 0.5 + heat[:-2] * 0.5

    # Spark at bottom proportional to bass
    sparks = max(1, int(bass * 6))
    for _ in range(sparks):
        pos = np.random.randint(0, min(8, n_leds))
        heat[pos] = min(heat[pos] + bass * 180 + np.random.random() * 60, 255)

    # Beat = big flash
    if beat:
        heat[:min(12, n_leds)] += 120

    heat = np.clip(heat, 0, 255)
    state['heat'] = heat

    # Map heat to fire palette
    indices = heat.astype(int) % 256
    return PALETTE_FIRE[indices]


def rain(fft16, beat, rms, n_leds, state):
    """Drops fall along the strip, triggered by transients."""
    if 'drops' not in state:
        state['drops'] = []  # list of (position, velocity, color_idx)
        state['buf'] = np.zeros((n_leds, 3), dtype=np.float32)

    buf = state['buf']
    buf *= 0.85  # fade existing

    # Spawn drops on beat or high transients
    highs = float(np.mean(fft16[10:]))
    if beat or (highs > 0.5 and np.random.random() < 0.4):
        pos = np.random.random() * n_leds * 0.3  # start near top
        vel = 1.5 + np.random.random() * 2.0
        cidx = np.random.randint(0, len(BEAT_COLORS))
        state['drops'].append([pos, vel, cidx])

    # Update drops
    alive = []
    for drop in state['drops']:
        pos, vel, cidx = drop
        pos += vel
        if pos < n_leds:
            idx = int(pos)
            color = BEAT_COLORS[cidx].astype(np.float32)
            buf[idx] = np.maximum(buf[idx], color)
            # Trail
            if idx > 0:
                buf[idx - 1] = np.maximum(buf[idx - 1], color * 0.4)
            alive.append([pos, vel * 1.02, cidx])  # accelerate slightly
    state['drops'] = alive[-30:]  # cap active drops

    return np.clip(buf, 0, 255).astype(np.uint8)


def strobe(fft16, beat, rms, n_leds, state):
    """Beat-synced color strobe with smooth decay."""
    if 'bri' not in state:
        state['bri'] = 0.0
        state['color_i'] = 0

    if beat:
        state['bri'] = 1.0
        state['color_i'] = (state['color_i'] + 1) % len(BEAT_COLORS)
    else:
        state['bri'] *= 0.82  # fast decay for strobe feel

    color = BEAT_COLORS[state['color_i']].astype(np.float32) * state['bri']
    out = np.tile(color.astype(np.uint8), (n_leds, 1))
    return out


# ---------------------------------------------------------------- registry

EFFECTS = {
    "energy": energy,
    "spectrum": spectrum,
    "scroll": scroll,
    "pulse": pulse,
    "wave": wave,
    "fire": fire,
    "rain": rain,
    "strobe": strobe,
}

DEFAULT_EFFECT = "energy"

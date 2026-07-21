import sys
import os
import voluptuous as vol
import numpy as np

sys.path.insert(0, r"d:\New folder (2)\home-sync\hub")

from ledfx.effects.gradient import GradientEffect
from ledfx.effects.audio import AudioData

effect = GradientEffect(60)
# Mock config matching schema defaults
effect.config_updated({"gradient": "linear-gradient(90deg, rgb(255, 0, 0) 0%, rgb(0, 255, 0) 100%)", "gradient_roll": 0})
effect.activate()

fft16 = np.random.rand(16)
data = AudioData(fft16, beat=True, rms=0.8)

# The gradient effect is a TemporalEffect/Effect, not AudioReactive
# But let's test a real AudioReactiveEffect
from ledfx.effects.energy import EnergyAudioEffect
effect2 = EnergyAudioEffect(60)
effect2.update_config({"blur": 4.0, "mirror": True, "color_cycler": False, "color_lows": "#FF0000", "color_mids": "#00FF00", "color_high": "#0000FF"})
effect2.activate()
effect2._render(data)

pixels = effect2.get_pixels()
print("Pixels shape:", pixels.shape)
print("First pixel:", pixels[0])

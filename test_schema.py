import sys
import os
import voluptuous as vol
sys.path.insert(0, r"d:\New folder (2)\home-sync\hub")
from ledfx.effects.energy import EnergyAudioEffect
effect = EnergyAudioEffect(60)
schema = effect.CONFIG_SCHEMA
try:
    print(schema({"blur": 4.0, "mirror": True, "color_cycler": False, "color_lows": "#FF0000", "color_mids": "#00FF00", "color_high": "#0000FF"}))
except Exception as e:
    print("Schema error:", e)

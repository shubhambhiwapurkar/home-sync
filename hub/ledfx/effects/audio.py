import numpy as np
import voluptuous as vol
from ledfx.effects import Effect
from ledfx.effects.math import ExpFilter

class AudioData:
    def __init__(self, fft16, beat, rms):
        self.fft16 = fft16
        self.beat = beat
        self.rms = rms

    def onset(self):
        return self.beat

    def volume_beat_now(self):
        return self.beat
        
    def lows_power(self, filtered=False):
        return [float(np.mean(self.fft16[:4]))]

    def melbank(self):
        return self.fft16

class AudioReactiveEffect(Effect):
    def __init__(self, pixel_count):
        super().__init__(pixel_count)
        self._bass_filter = self.create_filter(alpha_decay=0.1, alpha_rise=0.8)

    def create_filter(self, alpha_decay, alpha_rise):
        return ExpFilter(0.0, alpha_decay=alpha_decay, alpha_rise=alpha_rise)

    def melbank(self, filtered=True, size=None):
        if size is None:
            size = self.pixel_count
        x_old = np.linspace(0, 1, 16)
        x_new = np.linspace(0, 1, size)
        return np.interp(x_new, x_old, self.current_data.fft16)
        
    def melbank_thirds(self, filtered=True):
        return [self.current_data.fft16[:5], self.current_data.fft16[5:10], self.current_data.fft16[10:]]

    def audio_data_updated(self, data):
        self.current_data = data
        
    def render(self):
        pass
        
    def activate(self):
        if hasattr(self, 'on_activate'):
            self.on_activate(self.pixel_count)
            
    def _render(self, data=None):
        if data:
            self.current_data = data
            self.audio_data_updated(data)
        self.render()

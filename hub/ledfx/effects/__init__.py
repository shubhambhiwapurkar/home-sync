import numpy as np
import voluptuous as vol
from ledfx.color import hsv_to_rgb

class Effect:
    def __init__(self, pixel_count):
        self.pixel_count = pixel_count
        self.pixels = np.zeros((pixel_count, 3))
        self._config = {}

    @classmethod
    def no_registration(cls, cls_in):
        return cls_in

    def get_merged_schema(self):
        import voluptuous as vol
        merged_dict = {}
        # Iterate over MRO in reverse so that child schemas overwrite parent schemas
        for cls in reversed(self.__class__.__mro__):
            if hasattr(cls, 'CONFIG_SCHEMA'):
                schema = cls.CONFIG_SCHEMA
                if isinstance(schema, vol.Schema) and isinstance(schema.schema, dict):
                    merged_dict.update(schema.schema)
        return vol.Schema(merged_dict) if merged_dict else None

    def update_config(self, config):
        schema = self.get_merged_schema()
        if schema:
            self._config = schema(config)
        else:
            self._config = config
        self.config_updated(config)

    def config_updated(self, config):
        pass

    def activate(self):
        if hasattr(self, 'on_activate'):
            self.on_activate(self.pixel_count)

    def deactivate(self):
        pass

    def render(self):
        pass

    def get_pixels(self):
        return self.pixels

def blur_pixels(pixels, sigma):
    return pixels

def fast_blur_pixels(pixels, sigma):
    return pixels

def fill_rainbow(pixels, initial_hue, delta_hue):
    hues = np.arange(initial_hue, initial_hue + len(pixels) * delta_hue, delta_hue)
    hues = hues[:len(pixels)]
    return hsv_to_rgb(hues, 1.0, 1.0)

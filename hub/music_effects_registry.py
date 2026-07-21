import sys
import os
import pkgutil
import importlib
import inspect

sys.path.insert(0, os.path.dirname(__file__))
from ledfx.effects import Effect

def get_all_effects():
    effects_dir = os.path.join(os.path.dirname(__file__), 'ledfx', 'effects')
    effects = {}
    
    for _, name, _ in pkgutil.iter_modules([effects_dir]):
        if name in ['audio', 'math', 'temporal', 'modulate', 'melbank', 'pixels', 'hsv_effect', 'hierarchy']:
            continue
        if '2d' in name or 'matrix' in name:
            continue
            
        try:
            module = importlib.import_module(f"ledfx.effects.{name}")
            for attr_name in dir(module):
                attr = getattr(module, attr_name)
                if inspect.isclass(attr) and issubclass(attr, Effect) and attr is not Effect and attr.__name__ not in ['AudioReactiveEffect', 'TemporalEffect', 'ModulateEffect', 'GradientEffect']:
                    if hasattr(attr, 'NAME'):
                        effects[attr.NAME.lower()] = attr
        except Exception as e:
            pass
            
    return effects

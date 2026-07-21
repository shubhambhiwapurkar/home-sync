import inspect
import logging

_LOGGER = logging.getLogger(__name__)

class BaseRegistry:
    @classmethod
    def registry_factory(cls):
        return []

class RegistryLoader:
    def __init__(self, cls):
        self._cls = cls
        
    def register(self, subclass):
        pass

class Teleplot:
    def __init__(self, *args, **kwargs):
        pass
    def send(self, *args, **kwargs):
        pass

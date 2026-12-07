"""Extracted ``bridge.py`` domains (DEV-119).

Modules here receive a :class:`creo_mechdog.bridge_runtime.BridgeRuntime` from
``bridge.runtime()`` instead of importing ``bridge``. The facade re-exports
every public name, so ``patch.object(bridge, name)`` keeps reaching the code.
"""

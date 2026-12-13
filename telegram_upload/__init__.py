# -*- coding: utf-8 -*-

"""Top-level package for telegram-upload."""

import sys

try:
    import cipheron
except ImportError:
    pass
else:
    # Register Cipheron as Telethon's cryptg-compatible backend.
    # Must happen before any Telethon imports.
    sys.modules['cryptg'] = cipheron

__author__ = """Nekmo"""
__email__ = 'contacto@nekmo.com'
__version__ = '0.7.1'

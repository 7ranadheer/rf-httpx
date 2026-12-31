"""Robot Framework entry point: ``Library    RFHTTPX``.

This is a package, not a module, on purpose: a package named ``RFHTTPX`` does not share a file with
an older ``RFHTTPX.py`` module, so upgrading from a version that installed one cannot delete this
entry point.
"""

from rf_httpx import HTTPX as RFHTTPX

__all__ = ["RFHTTPX"]

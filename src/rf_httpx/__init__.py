"""RFHTTPX: a Robot Framework library for HTTP and API testing, built on httpx2."""

from ._version import VERSION
from .httpy import HTTPX

__all__ = ["HTTPX", "VERSION"]

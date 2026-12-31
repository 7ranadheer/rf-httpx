"""Tiny network helper for acceptance suites that hit public test services.

Lets a suite skip cleanly (rather than hard-fail) when the public endpoint is
unreachable — offline CI, rate-limiting, or the service being down.
"""

from __future__ import annotations

import urllib.request

from robot.api.deco import keyword


@keyword
def url_reachable(url: str, timeout: float = 8.0) -> bool:
    """Return True if a GET to *url* returns any HTTP response within *timeout*."""
    try:
        with urllib.request.urlopen(url, timeout=float(timeout)):
            return True
    except Exception:
        return False

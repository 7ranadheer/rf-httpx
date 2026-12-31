"""Base class of the RFHTTPX library: Robot Framework settings and instance lookup."""

from __future__ import annotations

from typing import ClassVar, Self, cast

from robot.api.deco import not_keyword

from ._version import VERSION


class BaseLibrary:
    """Common Robot Framework settings, plus a way to reach the instance a suite imported."""

    ROBOT_LIBRARY_SCOPE: ClassVar[str] = "SUITE"
    ROBOT_LIBRARY_DOC_FORMAT: ClassVar[str] = "MARKDOWN"
    ROBOT_LIBRARY_VERSION: ClassVar[str] = VERSION

    # ``@not_keyword`` keeps this helper out of the keyword list.
    @classmethod
    @not_keyword
    def instance(cls) -> Self:
        """Return this suite's already-imported instance of the library.

        For a Python step module that wants to reuse the same instance the suite created with
        ``Library    RFHTTPX``, so clients and settings are shared::

            from rf_httpx import HTTPX


            def some_step():
                http = HTTPX.instance()
                http.http_get("/status", client="api")

        Assumes the suite imported the library under its default name. If it was aliased
        (``Library    RFHTTPX    AS    Foo``), use ``BuiltIn().get_library_instance("Foo")``.
        """
        from robot.libraries.BuiltIn import BuiltIn

        builtin = BuiltIn()
        names = ["RF" + cls.__name__, cls.__name__]
        for name in names:
            try:
                return cast(Self, builtin.get_library_instance(name))
            except RuntimeError:
                continue
        raise RuntimeError(
            f"No library {names[0]!r} found. Import it with `Library    {names[0]}`."
        )

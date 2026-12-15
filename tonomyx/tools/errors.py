"""The refusal every tool raises when a gate says no."""

from __future__ import annotations


class ToolDenied(PermissionError):
    """The call was refused by a gate."""


class ArgumentError(ToolDenied):
    """The call's arguments are malformed or name nothing that exists (a missing or
    unexpected argument, a value of the wrong kind, an unknown table, column, code or
    vocabulary value, a key that matches no row of the case). Nothing was done, and no
    permission, platform rule or gate said no: the caller may correct the call. A step
    whose actor corrects it and finishes is not refused for it (``tonomyx.engine.run``)."""

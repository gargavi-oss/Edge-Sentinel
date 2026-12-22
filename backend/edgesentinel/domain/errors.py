"""Errors that carry business meaning. The API layer maps them to HTTP codes."""

from __future__ import annotations


class EdgeSentinelError(Exception):
    code = "error"


class NotFoundError(EdgeSentinelError):
    code = "not_found"


class ConflictError(EdgeSentinelError):
    """The request is valid but not in the current state."""

    code = "conflict"


class RuleViolationError(EdgeSentinelError):
    """The request breaks a rule of the ICD or the handbook."""

    code = "rule_violation"


class ModelLoadError(EdgeSentinelError):
    code = "model_load_failed"


class PacketError(EdgeSentinelError):
    code = "bad_packet"


class CrcMismatchError(PacketError):
    code = "crc_mismatch"

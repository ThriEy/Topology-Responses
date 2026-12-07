"""Protocol validation errors."""


class ProtocolError(ValueError):
    """Base error for malformed Topology Responses data."""


class TreeValidationError(ProtocolError):
    """Raised when a tree violates a protocol invariant."""

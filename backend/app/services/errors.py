"""Domain errors raised by services. The API layer turns them into HTTP responses (see app/main.py)."""
from __future__ import annotations


class DomainError(Exception):
    """A rule or lookup failed in a way the caller can fix. `status_code` is the HTTP status it maps to."""
    status_code = 400

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class NotFound(DomainError):
    status_code = 404


class Conflict(DomainError):
    """The request is valid but not allowed in the current state (e.g. the session is already closed)."""
    status_code = 409


class RuleViolation(DomainError):
    """The jump rules forbid the requested change."""
    status_code = 422

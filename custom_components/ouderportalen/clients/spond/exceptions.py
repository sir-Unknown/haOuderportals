"""Exceptions raised by the Spond client."""

from __future__ import annotations


class SpondError(Exception):
    """Base class for all Spond errors."""


class SpondAuthError(SpondError):
    """Sign-in failed or the token was rejected; sign in again."""


class SpondConnectionError(SpondError):
    """Spond could not be reached or returned an unexpected response.

    Retrying later can recover from this error. When it interrupts a write,
    like a response to an invitation, Spond may have carried it out anyway:
    check before trying again.
    """


class SpondApiError(SpondError):
    """Spond refused a request of a signed-in account; retrying does not help.

    For example, data the account may not see (`status` 403), or a response
    Spond does not accept anymore. `status` is the HTTP status.
    """

    def __init__(self, message: str, status: int) -> None:
        """Initialize the error with the HTTP status."""
        super().__init__(message)
        self.status = status

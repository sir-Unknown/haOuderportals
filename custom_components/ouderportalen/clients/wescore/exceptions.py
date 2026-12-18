"""Exceptions raised by the WeScore library."""

from __future__ import annotations


class WeScoreError(Exception):
    """Base class for all WeScore errors."""


class WeScoreAuthError(WeScoreError):
    """Credentials or the access token were rejected; sign in again to recover."""


class WeScoreConnectionError(WeScoreError):
    """WeScore could not be reached or returned an unexpected response.

    Retrying later can recover from this error. When it interrupts a write,
    like sending a message, the API may have carried the write out anyway:
    check before trying again.
    """


class WeScoreApiError(WeScoreError):
    """The API refused a query of a signed-in user.

    For example, the account lacks the permission for the data, like a
    guardian without access to the customer (`access-customer`), or the
    query does not match the API anymore. Signing in again does not help.

    A refused write, like a lesson that can no longer be cancelled, carries
    the explanation of the API: `reason`, and `validation` with the messages
    per input field, like `{"input.reason": ["reason_required"]}`.
    """

    def __init__(
        self,
        message: str,
        category: str | None = None,
        *,
        reason: str | None = None,
        validation: dict[str, list[str]] | None = None,
    ) -> None:
        """Initialize the error with the category of the GraphQL error."""
        super().__init__(message)
        self.category = category
        self.reason = reason
        self.validation = validation or {}

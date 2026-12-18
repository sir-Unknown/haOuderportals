"""Exceptions raised by the Social Schools library."""

from __future__ import annotations


class SocialSchoolsError(Exception):
    """Base class for all Social Schools errors."""


class SocialSchoolsAuthError(SocialSchoolsError):
    """Credentials or tokens were rejected; sign in again to recover."""


class SocialSchoolsConnectionError(SocialSchoolsError):
    """Social Schools could not be reached or returned an unexpected response.

    Retrying later can recover from this error. When it interrupts a write,
    like sending a message, Social Schools may have carried the write out
    anyway: check before trying again.
    """


class SocialSchoolsApiError(SocialSchoolsError):
    """Social Schools refused a request; retrying or signing in again does not help.

    For example, data the role may not see (`status` 403), a time slot that
    another family took (409 or 410), or input it does not accept (400, 422).
    `status` is the HTTP status.
    """

    def __init__(self, message: str, status: int) -> None:
        """Initialize the error with the HTTP status."""
        super().__init__(message)
        self.status = status

"""Exceptions raised by the ouderportaal library."""

from __future__ import annotations

from typing import Any


class OuderportaalError(Exception):
    """Base class for all ouderportaal errors."""


class OuderportaalAuthError(OuderportaalError):
    """Credentials or tokens were rejected; sign in again to recover."""


class OuderportaalVerificationRequiredError(OuderportaalAuthError):
    """The portal asks for a step this library cannot do.

    Raised when the login requires a second factor (a code sent by email), a
    captcha after too many failed attempts, or a password reset. Complete the
    step by signing in on the website, then try again.
    """


class OuderportaalConnectionError(OuderportaalError):
    """The portal could not be reached or returned an unexpected response.

    Retrying later can recover from this error. When it interrupts a write,
    like sending a message, the portal may have carried the write out anyway:
    check before trying again.
    """


class OuderportaalApiError(OuderportaalError):
    """The portal refused a request of a signed-in account.

    For example, a part of the portal the organisation did not enable for the
    account (HTTP 403, like parent meetings), an absence for a day that is too
    close, or an appointment that was taken. Neither retrying nor signing in
    again helps. `message_codes`
    holds the codes of the portal's messages, like `booking.error.too_late`,
    and `validation` the raw validation messages per child and day.
    """

    def __init__(
        self,
        message: str,
        *,
        message_codes: list[str] | None = None,
        validation: list[dict[str, Any]] | None = None,
    ) -> None:
        """Initialize the error with the message codes of the portal."""
        super().__init__(message)
        self.message_codes = message_codes or []
        self.validation = validation or []

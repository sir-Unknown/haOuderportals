"""Errors raised by every client of the portals.

All clients raise these, so code that uses several portals handles them the
same way:

- `PortalAuthError`: credentials or token rejected; ask for them again.
- `PortalVerificationRequiredError`: the portal asks for a code or a step on
  its website; ask for the code, or have the user finish the step.
- `PortalConnectionError`: network error, timeout, server error or an
  unexpected answer; retry later, and after a write check first.
- `PortalApiError`: the portal refused a request of a signed-in account; do
  not retry, skip the data or show the reason.
"""

from __future__ import annotations

from typing import Any


class PortalError(Exception):
    """Base class for all errors of the portal clients."""


class PortalAuthError(PortalError):
    """Credentials or a token were rejected, or the sign-in failed.

    Signing in again with other credentials can recover from this error.
    """


class PortalVerificationRequiredError(PortalAuthError):
    """The portal asks for more than the credentials to sign in.

    For example a code it sent by e-mail (sign in again with the code, where
    the client supports it), a captcha, or a password reset on its website.
    """


class PortalConnectionError(PortalError):
    """The portal could not be reached or returned an unexpected response.

    Retrying later can recover from this error. When it interrupts a write,
    the portal may have carried the write out anyway: check before trying
    again.
    """


class PortalApiError(PortalError):
    """The portal refused a request of a signed-in account.

    For example data the account may not see, or a write the portal does not
    accept, like an absence that is too late. Neither retrying nor signing in
    again helps.

    `status` is the HTTP status, if the portal answered with one. `codes` are
    the machine-readable codes of the portal, like `booking.error.too_late`
    or a GraphQL error category. `details` holds what else the portal said,
    per client, like validation messages per field.
    """

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        codes: list[str] | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the error with what the portal said."""
        super().__init__(message)
        self.status = status
        self.codes = codes or []
        self.details = details or {}

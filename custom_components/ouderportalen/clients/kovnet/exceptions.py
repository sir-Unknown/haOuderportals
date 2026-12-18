"""Exceptions raised by the KOVnet library."""

from __future__ import annotations


class KOVnetError(Exception):
    """Base class for all KOVnet errors."""


class KOVnetAuthError(KOVnetError):
    """Sign-in failed or the token was rejected; sign in again."""


class KOVnetTwoFactorRequiredError(KOVnetAuthError):
    """KOVnet e-mailed a verification code; sign in again with that code."""


class KOVnetConnectionError(KOVnetError):
    """KOVnet could not be reached or returned an unexpected response.

    Retrying later can recover from this error.
    """


class KOVnetApiError(KOVnetError):
    """KOVnet refused a request with an error code other than access denied."""

    def __init__(self, code: int | None, title: str | None) -> None:
        """Store the error code and title of the KOVnet answer."""
        super().__init__(f"KOVnet error {code}: {title}")
        self.code = code
        self.title = title

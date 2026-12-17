"""Exceptions raised by the ouderportaal library."""

from __future__ import annotations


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

    Retrying later can recover from this error.
    """
